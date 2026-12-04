"""Session lifecycle and durable structured diagnostics."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.metadata
import json
import logging
import os
import platform
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import dt as dt_util

from . import storage
from .capture import CaptureAdapter
from .const import DOMAIN
from .diagnostics import DiagnosticLogger, redact
from .video import ffmpeg_executable as _ffmpeg_executable

_LOGGER = logging.getLogger(__name__)
_DIAGNOSTIC_WRITE_LOCK = threading.RLock()


class Manager:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.cfg = dict(entry.data) | dict(entry.options)
        self.root = Path(self.cfg.get("storage", "/media/fermentation_timelapse"))
        self.active = None
        self.task = None
        self.lock = asyncio.Lock()
        self._metadata_lock = asyncio.Lock()
        self.interval_changed = asyncio.Event()
        self.video_lock = asyncio.Lock()
        self.video_process = None
        self.child_processes = set()
        self.video_task = None
        self.video_task_session_id = None
        self.video_tasks = {}
        self.analysis_locks = {}
        self.analysis_tasks = set()
        self.analysis_session_tasks = {}
        self.level = str(self.cfg.get("log_level", "INFO")).upper()
        self.diagnostics = DiagnosticLogger(
            self.root,
            entry.entry_id,
            max_bytes=int(self.cfg.get("log_max_mb", 5)) * 1024 * 1024,
            backups=int(self.cfg.get("log_backups", 4)),
            retention_days=int(self.cfg.get("log_retention_days", 30)),
        )
        self.diagnostics.logger.setLevel(getattr(logging, self.level, logging.INFO))
        self._log_lock = asyncio.Lock()
        self._log_tasks = set()
        self._log_context = ContextVar(
            f"fermentation_timelapse_log_{entry.entry_id}", default=(None, None, None)
        )
        self.capture_adapter = CaptureAdapter(hass, self.cfg)
        self.preview_image_bytes: bytes | None = None
        self.latest_preview_capture: dict | None = None
        self.detected_sensors = {}
        self.camera_platform = ""
        self.skip_reload_update = False

    @property
    def device_info(self):
        """Group the native entities belonging to this fermenter as one HA device."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=self.cfg.get("name", self.entry.title),
            manufacturer="Fermentation Timelapse",
            model="Fermenter",
        )

    async def log_automatic_sensors(self):
        registry = er.async_get(self.hass)
        camera_entry = registry.async_get(self.cfg["camera"])
        self.camera_platform = camera_entry.platform if camera_entry else ""
        if not camera_entry or not camera_entry.device_id:
            return
        mappings = {"temperature": "temperature", "humidity": "humidity", "battery": "battery"}
        candidates = {}
        for entity in er.async_entries_for_device(registry, camera_entry.device_id):
            if entity.domain != "sensor":
                continue
            state = self.hass.states.get(entity.entity_id)
            if not state:
                continue
            device_class = state.attributes.get("device_class")
            name = f"{entity.entity_id} {state.name}".lower()
            key = next((k for k, value in mappings.items() if device_class == value), None)
            if not key and any(x in name for x in ("wifi", "wi-fi", "rssi", "signal strength")):
                key = "wifi"
            if key and not self.cfg.get(key):
                candidates.setdefault(key, entity.entity_id)
        self.detected_sensors = candidates
        self.cfg.update(candidates)
        if candidates:
            self.log("INFO", "Associated camera sensors detected", entities=candidates)

    def log(self, level, message, **extra):
        if sys.exc_info()[0] is not None:
            extra.setdefault("stack_trace", traceback.format_exc())
        active = self.active
        context_session, context_path, context_operation = self._log_context.get()
        session_id = extra.pop("session_id", context_session or (active or {}).get("id"))
        session_path = extra.pop("session_path", context_path)
        operation_id = extra.pop("operation_id", context_operation)
        if session_path is None and active and (not session_id or active.get("id") == session_id):
            session_path = active.get("path")
        task = asyncio.create_task(
            self._persist_log(
                level,
                message,
                session_id=session_id,
                session_path=session_path,
                **({"operation_id": operation_id} if operation_id else {}),
                **extra,
            )
        )
        self._log_tasks.add(task)
        task.add_done_callback(self._log_tasks.discard)

    async def _persist_log(self, level, message, **fields):
        """Serialize filesystem logging and keep file I/O off Home Assistant's loop."""
        async with self._log_lock:
            def emit():
                with _DIAGNOSTIC_WRITE_LOCK:
                    self.diagnostics.emit(level, message, **fields)

            try:
                await self.hass.async_add_executor_job(emit)
            except Exception:
                _LOGGER.exception("Unable to persist Fermentation Timelapse log record")

    async def async_flush_logs(self):
        """Wait for queued diagnostics writes to reach persistent storage."""
        while self._log_tasks:
            await asyncio.gather(*tuple(self._log_tasks), return_exceptions=True)

    async def async_start(self):
        await self.hass.async_add_executor_job(self.root.mkdir, 0o755, True, True)
        await self.log_automatic_sensors()
        await self._restore()

        def runtime_dependencies():
            """Inspect package metadata and FFmpeg without blocking HA's loop."""
            try:
                ha_version = importlib.metadata.version("homeassistant")
            except importlib.metadata.PackageNotFoundError:
                ha_version = "unknown"
            try:
                ffmpeg_package_version = importlib.metadata.version("imageio-ffmpeg")
            except importlib.metadata.PackageNotFoundError:
                ffmpeg_package_version = None
            return ha_version, _ffmpeg_executable(), ffmpeg_package_version

        ha_version, ffmpeg, ffmpeg_package_version = await self.hass.async_add_executor_job(
            runtime_dependencies
        )
        free = await self.hass.async_add_executor_job(shutil.disk_usage, self.root)
        encoders = []
        ffmpeg_version = None
        if ffmpeg:
            try:
                version_code, version_output = await self._run_ffmpeg_probe(
                    ffmpeg,
                    "-hide_banner",
                    "-version",
                )
                if version_code == 0:
                    ffmpeg_version = version_output.decode(errors="replace").splitlines()[0]
                return_code, output = await self._run_ffmpeg_probe(
                    ffmpeg,
                    "-hide_banner",
                    "-encoders",
                )
                if return_code == 0:
                    encoders = [
                        line.split()[1]
                        for line in output.decode(errors="replace").splitlines()
                        if "libx264" in line or "h264" in line
                    ]
            except OSError as err:
                self.log("WARNING", "Unable to inspect FFmpeg encoders", error=repr(err))
        self.log(
            "INFO",
            "Runtime diagnostic summary",
            integration_version="0.2.6",
            home_assistant_version=ha_version,
            python_version=platform.python_version(),
            imageio_ffmpeg_version=ffmpeg_package_version,
            operating_system=platform.platform(),
            architecture=platform.machine(),
            ffmpeg_path=ffmpeg,
            ffmpeg_version=ffmpeg_version,
            video_encoders=encoders,
            dependencies={
                "homeassistant_camera_api": True,
                "imageio_ffmpeg": ffmpeg_package_version is not None,
                "ffmpeg_executable": ffmpeg is not None,
                "h264_encoder": bool(encoders),
            },
            storage_path=str(self.root.resolve()),
            readable=os.access(self.root, os.R_OK),
            writable=os.access(self.root, os.W_OK),
            free_bytes=free.free,
        )
        configured_entities = {
            key: self.cfg.get(key) or self.detected_sensors.get(key)
            for key in ("camera", "temperature", "humidity", "battery", "wifi", "light")
        }
        extra_entities = self.cfg.get("additional_sensors", [])
        if isinstance(extra_entities, str):
            extra_entities = [extra_entities]
        configured_entities["additional_sensors"] = list(extra_entities)
        entity_ids = [
            entity_id
            for entity_id in configured_entities.values()
            if isinstance(entity_id, str) and entity_id
        ] + [entity_id for entity_id in extra_entities if isinstance(entity_id, str)]
        entity_availability = {
            entity_id: (
                self.hass.states.get(entity_id).state
                if entity_id and self.hass.states.get(entity_id)
                else "missing"
            )
            for entity_id in entity_ids
        }
        self.log(
            "INFO",
            "Capture integration and entity selection detected",
            camera_platform=self.camera_platform or "unknown",
            capture_method=self.cfg.get("capture_method", "auto"),
            capture_adapter_selected=(
                self.cfg.get("capture_method", "auto")
                if self.cfg.get("capture_method", "auto") not in ("auto", "generic")
                else self.camera_platform or "generic"
            ),
            configured_entities=configured_entities,
            detected_sensors=dict(self.detected_sensors),
            entity_availability=entity_availability,
        )
        self.log(
            "INFO",
            "Integration entry initialized",
            config={
                k: v
                for k, v in self.cfg.items()
                if not any(
                    x in k.lower() for x in ("token", "password", "secret", "custom_action_data")
                )
            },
        )

    async def _restore(self):
        base = self.root / self.entry.entry_id

        def find():
            return (
                sorted(base.glob("*/metadata.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                if base.exists()
                else []
            )

        pending_video_sessions = []
        pending_analysis_sessions = []
        for meta in await self.hass.async_add_executor_job(find):
            try:
                raw = await self.hass.async_add_executor_job(meta.read_text, encoding="utf-8")
                data = json.loads(raw)
                if getattr(self.capture_adapter, "last_sha256", None) is None:
                    saved_frames = data.get("frames", [])
                    if saved_frames and isinstance(saved_frames[-1].get("sha256"), str):
                        self.capture_adapter.last_sha256 = saved_frames[-1]["sha256"]
                pages = meta.parent / "frame_pages"
                if not pages.is_dir() and data.get("frames"):
                    await self.hass.async_add_executor_job(
                        self._write_all_frame_pages, meta.parent, data["frames"]
                    )
                if data.get("status") in ("running", "paused"):
                    if self.active is not None:
                        self.log(
                            "ERROR",
                            "Multiple unfinished sessions found during recovery",
                            path=str(meta.parent),
                        )
                        continue
                    data["path"] = str(meta.parent.resolve())
                    data["interval"] = int(self.cfg.get("interval", data.get("interval", 300)))
                    was_running = data.get("status") == "running"
                    self.active = data
                    await self._async_meta()
                    self.log(
                        "INFO",
                        "Recovered unfinished session",
                        path=str(meta.parent),
                        resumed=was_running,
                    )
                    if was_running:
                        self.task = asyncio.create_task(self._loop())
                if data.get("measure_growth") is True and data.get("frames"):
                    # Repair the small crash window between the atomic photo save and
                    # scheduling its background analysis. Per-frame idempotency skips
                    # results that were already committed before the restart.
                    pending_analysis_sessions.append(data.get("id"))
                if data.get("status") == "finished" and (
                    not data.get("video") or data.get("video", {}).get("status") == "generating"
                ):
                    pending_video_sessions.append(data.get("id"))
            except (OSError, ValueError, TypeError) as err:
                self.log("ERROR", "Session recovery failed", path=str(meta), error=repr(err))
        for session_id in pending_video_sessions:
            if isinstance(session_id, str) and re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
                self._schedule_video(session_id)
        for session_id in pending_analysis_sessions:
            if isinstance(session_id, str) and re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
                try:
                    await self.process_growth_session(session_id)
                except Exception as err:
                    self.log(
                        "ERROR",
                        "Unable to resume pending growth analysis after startup",
                        component="growth_analysis",
                        session_id=session_id,
                        error=repr(err),
                        exc_info=True,
                    )

    async def async_stop(self):
        async with self.lock:
            if self.task:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
                self.task = None
        tasks = tuple(task for task in self.video_tasks.values() if not task.done())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        analysis_tasks = tuple(task for task in self.analysis_tasks if not task.done())
        for task in analysis_tasks:
            task.cancel()
        if analysis_tasks:
            await asyncio.gather(*analysis_tasks, return_exceptions=True)
        self.analysis_tasks.clear()
        self.analysis_session_tasks.clear()
        self.video_tasks.clear()
        self.video_task = None
        self.video_task_session_id = None
        if self.video_process and self.video_process.returncode is None:
            self.video_process.terminate()
            try:
                await asyncio.wait_for(self.video_process.wait(), timeout=5)
            except TimeoutError:
                self.video_process.kill()
                await self.video_process.wait()
            self.log("WARNING", "Stopped FFmpeg during integration unload")
        for process in tuple(self.child_processes):
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=3)
                except TimeoutError:
                    process.kill()
                    await process.wait()
        await self.async_flush_logs()

    def as_dict(self):
        session = None
        if self.active:
            frames = self.active.get("frames", [])
            errors = self.active.get("capture_errors", [])
            session = {
                key: value
                for key, value in self.active.items()
                if key not in ("frames", "capture_errors", "path")
            }
            session["frame_count"] = len(frames)
            session["last_frame"] = frames[-1] if frames else None
            session["capture_error_count"] = len(errors)
            session["last_capture_error"] = errors[-1].get("error") if errors else None
        camera_state = self.hass.states.get(self.cfg["camera"])
        camera_features = (camera_state.attributes if camera_state else {}).get(
            "supported_features", 0
        )
        try:
            from homeassistant.components.camera import CameraEntityFeature

            supports_stream = bool(int(camera_features) & CameraEntityFeature.STREAM)
        except (ImportError, TypeError, ValueError):
            supports_stream = False
        return {
            "id": self.entry.entry_id,
            "name": self.cfg["name"],
            "camera": self.cfg["camera"],
            "camera_platform": self.camera_platform,
            "live_supported": self.camera_platform == "blink_plus" or supports_stream,
            "interval": int(self.cfg.get("interval", 300)),
            "fps": int(self.cfg.get("fps", 10)),
            "log_level": self.level,
            "latest_preview_capture": self.latest_preview_capture,
            "video_defaults": {
                "resolution": self.cfg.get("video_resolution", "original"),
                "quality": int(self.cfg.get("video_quality", 23)),
                "overlay_date": bool(self.cfg.get("overlay_date", False)),
                "overlay_elapsed": bool(self.cfg.get("overlay_elapsed", False)),
                "overlay_temperature": bool(self.cfg.get("overlay_temperature", False)),
                "overlay_humidity": bool(self.cfg.get("overlay_humidity", False)),
                "overlay_position": self.cfg.get("overlay_position", "bottom_left"),
                "overlay_size": int(self.cfg.get("overlay_size", 24)),
                "overlay_color": self.cfg.get("overlay_color", "#ffffff"),
                "rotation_degrees": int(self.cfg.get("rotation_degrees", 0)),
            },
            "active": bool(self.active and self.active.get("status") in ("running", "paused")),
            "session": session,
        }

    async def async_summary(self):
        summary = self.as_dict()
        if self.root.exists():
            usage = await self.hass.async_add_executor_job(shutil.disk_usage, self.root)
            summary["free_space_bytes"] = usage.free
        else:
            summary["free_space_bytes"] = None
        return summary

    async def start(self, name="", measure_growth=True):
        await self._apply_retention()
        async with self.lock:
            if self.active and self.active.get("status") != "finished":
                raise ValueError("Session already active")
            now = dt_util.now()
            sid = uuid.uuid4().hex
            folder = (
                self.root / self.entry.entry_id / f"{now.strftime('%Y-%m-%d_%H-%M-%S')}_{sid[:8]}"
            )
            await self.hass.async_add_executor_job(folder.mkdir, 0o755, True, False)
            await self.hass.async_add_executor_job((folder / "captures").mkdir)
            self.active = {
                "id": sid,
                "name": name,
                "started": now.isoformat(),
                "path": str(folder),
                "frames": [],
                "capture_errors": [],
                "capture_bytes_total": 0,
                "capture_timing_statistics": {
                    "count": 0,
                    "sum_ms": 0,
                    "average_ms": None,
                    "maximum_ms": 0,
                },
                "status": "running",
                "interval": int(self.cfg.get("interval", 300)),
                "measure_growth": bool(measure_growth),
                "rotation_degrees": int(self.cfg.get("rotation_degrees", 0)),
            }
            await self._async_meta()
            self.log("INFO", "Session started", path=str(folder))
            self.hass.bus.async_fire(
                f"{DOMAIN}_session_started", {"entry_id": self.entry.entry_id, "session_id": sid}
            )
        try:
            await self.capture()
        except Exception:
            self.log("WARNING", "Initial capture failed; scheduled session remains active")
        self.task = asyncio.create_task(self._loop())

    async def _apply_retention(self):
        """Prune completed sessions only, honoring the configured age and size bounds."""
        base = self.root / self.entry.entry_id
        retention_days = max(0, int(self.cfg.get("retention_days", 0)))
        max_bytes = max(0, int(self.cfg.get("max_storage_mb", 0))) * 1024 * 1024
        protected_paths = set()
        if self.active:
            protected_paths.add(Path(self.active["path"]).resolve())
        for session_id, task in self.video_tasks.items():
            if not task.done():
                folder = await self.find_session(session_id)
                if folder is not None:
                    protected_paths.add(folder.resolve())

        def prune():
            if not base.exists():
                return []
            folders = sorted(
                (p for p in base.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime
            )
            sizes = {p: sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) for p in folders}
            total = sum(sizes.values())
            removed = []
            for folder in folders:
                try:
                    if folder.resolve() in protected_paths:
                        continue
                    age_expired = (
                        retention_days
                        and time.time() - folder.stat().st_mtime > retention_days * 86400
                    )
                    size_expired = max_bytes and total > max_bytes
                    if age_expired or size_expired:
                        size = sizes[folder]
                        shutil.rmtree(folder)
                        total -= size
                        removed.append((str(folder), size))
                except OSError as err:
                    self.log("ERROR", "Retention cleanup failed", path=str(folder), error=repr(err))
            return removed

        removed = await self.hass.async_add_executor_job(prune)
        for path, size in removed:
            self.log("INFO", "Expired completed session removed", path=path, bytes=size)

    async def _async_meta(self, session=None, folder=None, *, frames_changed=False):
        async with self._metadata_lock:
            record = session or self.active
            if not record:
                return
            target_folder = Path(folder) if folder else Path(record["path"])
            path = target_folder / "metadata.json"
            payload = json.dumps(record, indent=2)
            frames = record.get("frames", [])
            summary = {
                key: record.get(key)
                for key in (
                    "id",
                    "name",
                    "notes",
                    "status",
                    "started",
                    "ended",
                    "interval",
                    "measure_growth",
                    "rotation_degrees",
                    "fps",
                    "video",
                    "preview_video",
                    "capture_bytes_total",
                    "capture_timing_statistics",
                )
            }
            summary.update(
                {
                    "frame_count": len(frames),
                    "last_frame": frames[-1] if frames else None,
                    "capture_error_count": len(record.get("capture_errors", [])),
                    "last_capture_error": (
                        record.get("capture_errors", [])[-1].get("error")
                        if record.get("capture_errors")
                        else None
                    ),
                    "temperature_statistics": record.get("temperature_statistics"),
                    "capture_bytes_total": record.get("capture_bytes_total", 0),
                    "capture_timing_statistics": record.get("capture_timing_statistics"),
                }
            )
            summary_payload = json.dumps(summary, indent=2)
            await self.hass.async_add_executor_job(self._write_metadata, path, payload)
            if frames_changed:
                frame_page = max(0, (len(frames) - 1) // 100)
                start = frame_page * 100
                page_payload = json.dumps(
                    {"offset": start, "total": len(frames), "frames": frames[start : start + 100]},
                    indent=2,
                )
                await self.hass.async_add_executor_job(
                    self._write_metadata,
                    target_folder / "frame_pages" / f"{frame_page:06d}.json",
                    page_payload,
                )
            await self.hass.async_add_executor_job(
                self._write_metadata, target_folder / "summary.json", summary_payload
            )

    @staticmethod
    def _write_metadata(path, payload):
        storage.write_metadata(path, payload)

    @staticmethod
    def _write_original_frame(path, content):
        """Commit an unchanged camera JPEG atomically so reboot cannot expose a partial frame."""
        storage.write_original_frame(path, content)

    @staticmethod
    def _write_all_frame_pages(folder, frames):
        storage.write_frame_pages(folder, frames)

    async def find_session(self, session_id):
        """Resolve a session by its persisted UUID without trusting a supplied path."""
        return await storage.resolve_session(
            self.hass,
            self.root,
            self.entry.entry_id,
            self.active,
            session_id,
            self.log,
        )

    async def recover_session(self, session_id):
        """Attach an unfinished on-disk session to this manager and resume its schedule."""
        folder = await self.find_session(session_id)
        if folder is None:
            raise ValueError("Session was not found")
        metadata_path = folder / "metadata.json"
        raw = await self.hass.async_add_executor_job(metadata_path.read_text, encoding="utf-8")
        session = json.loads(raw)
        if session.get("id") != session_id or session.get("status") not in ("running", "paused"):
            raise ValueError("Only an unfinished session can be recovered")

        async with self.lock:
            if self.active and self.active.get("id") != session_id and self.active.get("status") != "finished":
                raise ValueError("Another session is already active")
            if self.active and self.active.get("id") == session_id:
                return {"session_id": session_id, "status": self.active["status"], "already_active": True}

            session["path"] = str(folder.resolve())
            session.setdefault("frames", [])
            session.setdefault("capture_errors", [])
            session["interval"] = max(1, int(session.get("interval", self.cfg.get("interval", 300))))
            self.active = session
            await self._async_meta()
            self.log(
                "INFO",
                "Unfinished session manually recovered",
                session_id=session_id,
                path=str(folder.resolve()),
                frame_count=len(session["frames"]),
                status=session["status"],
            )
            if session["status"] == "running":
                self.task = asyncio.create_task(self._loop())
            return {"session_id": session_id, "status": session["status"]}

    async def update_session(self, session_id, *, name=None, notes=None):
        """Update user-editable session fields using an atomic metadata write."""
        folder = await self.find_session(session_id)
        if folder is None:
            raise FileNotFoundError("Session does not exist")
        if self.active and self.active.get("id") == session_id:
            metadata = self.active
        else:
            metadata = await self.hass.async_add_executor_job(
                lambda: json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
            )
        if name is not None:
            metadata["name"] = str(name).strip()[:120]
        if notes is not None:
            metadata["notes"] = str(notes).strip()[:4000]

        await self._async_meta(metadata, folder)
        self.log(
            "INFO",
            "Session details updated",
            session_id=session_id,
            fields=[k for k, v in (("name", name), ("notes", notes)) if v is not None],
        )
        return metadata

    async def delete_session(self, session_id):
        """Delete a completed session only; active sessions are never removed."""
        if (
            self.active
            and self.active.get("id") == session_id
            and self.active.get("status") != "finished"
        ):
            raise ValueError("An active session cannot be deleted")
        folder = await self.find_session(session_id)
        if folder is None:
            raise FileNotFoundError("Session does not exist")
        root = (self.root / self.entry.entry_id).resolve()
        if not folder.is_relative_to(root) or folder == root:
            raise ValueError("Unsafe session path")
        video_task = self.video_tasks.get(session_id)
        if video_task and not video_task.done():
            video_task.cancel()
            await asyncio.gather(video_task, return_exceptions=True)
            self.video_tasks.pop(session_id, None)
            if self.video_task is video_task:
                self.video_task = None
                self.video_task_session_id = None
        await self.async_flush_logs()
        await self.hass.async_add_executor_job(shutil.rmtree, folder)
        if self.active and self.active.get("id") == session_id:
            self.active = None
        self.log("INFO", "Completed session deleted", session_id=session_id, path=str(folder))
        return str(folder)

    def _write_sensors_csv(self):
        if not self.active:
            return
        storage.write_sensors_csv(self.active, self.cfg)

    @staticmethod
    def _make_thumbnail(source: Path, destination: Path) -> bool:
        """Create a small preview without changing the source camera JPEG."""
        success = storage.make_thumbnail(source, destination)
        if not success:
            _LOGGER.error("Failed to create or copy thumbnail %s", source.name)
        return success

    async def _loop(self):
        while self.active and self.active["status"] == "running":
            self.interval_changed.clear()
            scheduled_at = dt_util.now() + timedelta(seconds=self.active["interval"])
            self.active["next_capture_at"] = scheduled_at.isoformat()
            await self._async_meta()
            self.log(
                "INFO",
                "Next capture scheduled",
                component="capture",
                scheduled_at=scheduled_at.isoformat(),
                interval_seconds=self.active["interval"],
            )
            try:
                await asyncio.wait_for(
                    self.interval_changed.wait(), timeout=self.active["interval"]
                )
                continue
            except TimeoutError:
                pass
            try:
                await self.capture(scheduled_at=scheduled_at)
            except Exception as err:
                self.log("WARNING", "Scheduled frame failed; session continues", error=repr(err))

    async def _run_ffmpeg_probe(self, *command):
        """Run a bounded FFmpeg inspection child and reap it during cancellation."""
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        self.child_processes.add(process)
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=60)
            return process.returncode, output
        except BaseException:
            if process.returncode is None:
                process.kill()
                await process.wait()
            raise
        finally:
            self.child_processes.discard(process)

    async def capture_preview(self):
        """Capture one current still into RAM without touching session storage."""
        operation_id = uuid.uuid4().hex
        started = time.monotonic()
        async with self.lock:
            self.preview_image_bytes = None
            self.latest_preview_capture = None
            light_entity = self.cfg.get("light")
            state = self.hass.states.get(light_entity) if light_entity else None
            light_was_on = bool(state and state.state == "on")
            try:
                self.log(
                    "INFO", "On-demand preview capture started", component="capture_preview",
                    operation_id=operation_id, camera=self.cfg["camera"],
                    adapter=self.cfg.get("capture_method", "auto"),
                )
                if light_entity and not light_was_on:
                    await self.hass.services.async_call(
                        "homeassistant", "turn_on", {"entity_id": light_entity}, blocking=True
                    )
                    await asyncio.sleep(max(0, int(self.cfg.get("light_wait", 2))))
                result = await self.capture_adapter.capture()
                await self.hass.async_add_executor_job(self._validate_jpeg, result.content)
                self.preview_image_bytes = result.content
                self.latest_preview_capture = {
                    "id": operation_id,
                    "time": dt_util.now().isoformat(),
                    "freshness": result.freshness,
                    "sha256": result.sha256,
                    "previous_sha256": result.previous_sha256,
                    "changed_since_previous": (
                        result.sha256 != result.previous_sha256
                        if result.previous_sha256
                        else None
                    ),
                    "bytes": len(result.content),
                }
                self.log(
                    "INFO", "On-demand preview capture succeeded", component="capture_preview",
                    operation_id=operation_id, freshness=result.freshness, sha256=result.sha256,
                    previous_sha256=result.previous_sha256,
                    changed_since_previous=(
                        result.sha256 != result.previous_sha256
                        if result.previous_sha256
                        else None
                    ),
                    bytes=len(result.content), duration_ms=round((time.monotonic() - started) * 1000),
                    persisted=False,
                )
                return self.latest_preview_capture
            except Exception as err:
                self.log(
                    "ERROR", "On-demand preview capture failed", component="capture_preview",
                    operation_id=operation_id, error=repr(err),
                    duration_ms=round((time.monotonic() - started) * 1000), persisted=False,
                )
                raise
            finally:
                if light_entity and not light_was_on:
                    try:
                        await self.hass.services.async_call(
                            "homeassistant", "turn_off", {"entity_id": light_entity}, blocking=True
                        )
                    except Exception as light_error:
                        self.log(
                            "ERROR", "Unable to restore preview light state", component="capture_preview",
                            operation_id=operation_id, entity_id=light_entity, error=repr(light_error),
                        )

    async def set_setting(self, key, value):
        previous_value = self.cfg.get(key)
        self.cfg[key] = value
        if key == "interval" and self.active and self.active.get("status") == "running":
            self.active["interval"] = int(value)
            await self._async_meta()
            self.interval_changed.set()
        self.log(
            "INFO",
            "Fermenter setting changed",
            setting=key,
            previous_value=previous_value,
            value=value,
        )

    async def diagnostic_probe(self, probe, session_id=None):
        """Run an explicit, logged diagnostic without changing session state."""
        operation_id = uuid.uuid4().hex
        started = time.monotonic()
        self.log("INFO", "Diagnostic probe started", operation_id=operation_id, probe=probe)
        try:
            if probe == "camera":
                state = self.hass.states.get(self.cfg["camera"])
                if not state or state.state in ("unknown", "unavailable"):
                    raise RuntimeError("Camera entity is unavailable")
                registry_entry = er.async_get(self.hass).async_get(self.cfg["camera"])
                details = {
                    "entity_id": self.cfg["camera"],
                    "state": state.state,
                    "platform": registry_entry.platform if registry_entry else None,
                    "capture_method": self.cfg.get("capture_method", "auto"),
                    "triggered_camera": False,
                }
            elif probe in ("capture", "image_update"):
                state = self.hass.states.get(self.cfg["camera"])
                if not state or state.state in ("unknown", "unavailable"):
                    raise RuntimeError("Camera entity is unavailable")
                previous_hash = None
                if self.active and self.active.get("frames"):
                    previous_hash = self.active["frames"][-1].get("sha256")
                result = await self.capture_adapter.capture(previous_hash)
                details = {
                    "entity_id": self.cfg["camera"],
                    "adapter": result.adapter,
                    "freshness": result.freshness,
                    "freshness_verified": result.freshness in {
                        "content_changed_after_capture_action",
                        "camera_state_refreshed_content_unchanged",
                        "camera_state_refreshed_first_frame",
                        "existing_live_stream_reused",
                    },
                    "attempts": result.attempts,
                    "jpeg_bytes": len(result.content),
                    "sha256": result.sha256,
                    "changed_since_last_capture": (
                        result.sha256 != result.previous_sha256
                        if result.previous_sha256
                        else None
                    ),
                    "previous_sha256": result.previous_sha256,
                    "attempt_details": result.attempt_details,
                }
            elif probe == "sensors":
                details = {}
                configured_sensors = {
                    key: self.cfg.get(key) or self.detected_sensors.get(key)
                    for key in ("temperature", "humidity", "battery", "wifi")
                }
                extra_entities = self.cfg.get("additional_sensors", [])
                if isinstance(extra_entities, str):
                    extra_entities = [extra_entities]
                configured_sensors.update({entity_id: entity_id for entity_id in extra_entities})
                for key, entity_id in configured_sensors.items():
                    state = self.hass.states.get(entity_id) if entity_id else None
                    details[key] = {
                        "entity_id": entity_id,
                        "available": bool(state and state.state not in ("unknown", "unavailable")),
                        "value": state.state
                        if state and state.state not in ("unknown", "unavailable")
                        else None,
                        "last_changed": state.last_changed.isoformat() if state else None,
                    }
            elif probe in ("storage", "permissions"):
                test_path = self.root / f".fermentation_write_test_{operation_id}"
                await self.hass.async_add_executor_job(test_path.write_text, "write-ok", "utf-8")
                read_back = await self.hass.async_add_executor_job(test_path.read_text, "utf-8")
                await self.hass.async_add_executor_job(test_path.unlink)
                usage = await self.hass.async_add_executor_job(shutil.disk_usage, self.root)
                details = {
                    "path": str(self.root.resolve()),
                    "writable": True,
                    "readable": os.access(self.root, os.R_OK),
                    "write_readback_ok": read_back == "write-ok",
                    "free_bytes": usage.free,
                }
            elif probe == "space":
                usage = await self.hass.async_add_executor_job(shutil.disk_usage, self.root)
                details = {
                    "total_bytes": usage.total,
                    "used_bytes": usage.used,
                    "free_bytes": usage.free,
                }
            elif probe == "ffmpeg":
                executable = _ffmpeg_executable()
                if not executable:
                    raise RuntimeError("No system or packaged FFmpeg executable is available")
                return_code, output = await self._run_ffmpeg_probe(
                    executable,
                    "-hide_banner",
                    "-encoders",
                )
                text = output.decode(errors="replace")
                if return_code or "libx264" not in text:
                    raise RuntimeError(f"FFmpeg H.264 encoder check failed: {text[-2000:]}")
                details = {
                    "executable": executable,
                    "libx264": True,
                    "encoders": [line.strip() for line in text.splitlines() if "264" in line],
                }
            elif probe == "generate_video":
                folder = self.root / f".diagnostic_video_{operation_id}"
                captures = folder / "captures"

                def create_test_frame():
                    from PIL import Image

                    captures.mkdir(parents=True)
                    Image.new("RGB", (64, 64), (120, 80, 40)).save(
                        captures / "000001_20261125_080000.jpg", format="JPEG"
                    )

                await self.hass.async_add_executor_job(create_test_frame)
                test_session = {
                    "id": operation_id,
                    "path": str(folder),
                    "status": "finished",
                    "started": dt_util.now().isoformat(),
                    "frames": [
                        {
                            "id": 1,
                            "file": "000001_20261125_080000.jpg",
                            "time": dt_util.now().isoformat(),
                            "elapsed_seconds": 0,
                        }
                    ],
                }
                # Diagnostic scratch output is temporary; keep its records in
                # the integration log instead of recreating a per-session log
                # directory after the scratch files have been removed.
                context_token = self._log_context.set((None, None, operation_id))
                try:
                    await self._generate_video(1, test_session, {"_operation_id": operation_id})
                    details = {
                        "path": str(folder / "timelapse.mp4"),
                        "validated": bool(test_session.get("video", {}).get("validated")),
                        "bytes": test_session.get("video", {}).get("bytes"),
                        "resolution": test_session.get("video", {}).get("resolution"),
                        "codec": test_session.get("video", {}).get("codec"),
                        "fps": test_session.get("video", {}).get("fps"),
                    }
                finally:
                    self._log_context.reset(context_token)
                    await self.hass.async_add_executor_job(shutil.rmtree, folder, True)
            elif probe == "validate_session":
                folder = await self.find_session(session_id)
                if folder is None:
                    raise FileNotFoundError("Session not found")

                def validate():
                    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
                    images = sorted((folder / "captures").glob("*.jpg"))
                    valid = [
                        image.name
                        for image in images
                        if image.read_bytes().startswith(b"\xff\xd8")
                        and image.read_bytes().endswith(b"\xff\xd9")
                    ]
                    video = folder / "timelapse.mp4"
                    return {
                        "session_id": metadata.get("id"),
                        "status": metadata.get("status"),
                        "frames": len(images),
                        "valid_frames": len(valid),
                        "video_exists": video.is_file(),
                        "video_bytes": video.stat().st_size if video.is_file() else 0,
                    }

                details = await self.hass.async_add_executor_job(validate)
            elif probe == "validate_photos":
                folder = await self.find_session(session_id)
                if folder is None:
                    raise FileNotFoundError("Session not found")

                def validate_photos():
                    from PIL import Image, UnidentifiedImageError

                    valid, corrupt = [], []
                    for image in sorted((folder / "captures").glob("*.jpg")):
                        try:
                            with Image.open(image) as decoded:
                                decoded.verify()
                            valid.append({"file": image.name, "bytes": image.stat().st_size})
                        except (OSError, UnidentifiedImageError, ValueError) as err:
                            corrupt.append({"file": image.name, "error": repr(err)})
                    return {"valid": valid, "corrupt": corrupt, "count": len(valid) + len(corrupt)}

                details = await self.hass.async_add_executor_job(validate_photos)
            elif probe == "validate_mp4":
                folder = await self.find_session(session_id)
                if folder is None:
                    raise FileNotFoundError("Session not found")
                video = folder / "timelapse.mp4"
                if not video.is_file() or video.stat().st_size < 256:
                    raise FileNotFoundError("Session MP4 is missing or too small")
                executable = _ffmpeg_executable()
                if not executable:
                    raise RuntimeError("No FFmpeg executable is available to validate MP4")
                return_code, output = await self._run_ffmpeg_probe(
                    executable, "-hide_banner", "-i", str(video), "-f", "null", "-"
                )
                if return_code:
                    raise RuntimeError(output.decode(errors="replace")[-2000:])
                probe_output = output.decode(errors="replace")
                frame_match = re.search(r"frame=\s*(\d+)\s+fps=", probe_output)
                if not frame_match or int(frame_match.group(1)) < 1:
                    raise RuntimeError("FFmpeg did not decode a video frame")
                details = {
                    "path": str(video),
                    "bytes": video.stat().st_size,
                    "decodes": True,
                    "decoded_frames": int(frame_match.group(1)),
                    "ffmpeg_output": probe_output[-2000:],
                }
            else:
                raise ValueError("Unsupported diagnostic probe")
            result = {
                "ok": True,
                "probe": probe,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "details": details,
            }
            self.log("INFO", "Diagnostic probe succeeded", operation_id=operation_id, **result)
            return result
        except Exception as err:
            result = {
                "ok": False,
                "probe": probe,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "error": repr(err),
            }
            self.log("ERROR", "Diagnostic probe failed", operation_id=operation_id, **result)
            return result

    async def capture(self, scheduled_at=None):
        if not self.active or self.active.get("status") == "finished":
            raise RuntimeError("There is no active fermentation session to capture")
        op = uuid.uuid4().hex
        operation_started = time.monotonic()
        async with self.lock:
            try:
                if not self.active or self.active.get("status") == "finished":
                    raise RuntimeError("There is no active fermentation session to capture")
                frame_number = len(self.active["frames"]) + 1
                capture_started_at = dt_util.now()
                self.log(
                    "INFO",
                    "Capture started",
                    component="capture",
                    operation_id=op,
                    frame_number=frame_number,
                    scheduled_at=scheduled_at.isoformat() if scheduled_at else None,
                    started_at=capture_started_at.isoformat(),
                    camera=self.cfg["camera"],
                    adapter=self.cfg.get("capture_method", "auto"),
                )
                free = await self.hass.async_add_executor_job(shutil.disk_usage, self.root)
                reserve = int(self.cfg.get("min_free_mb", 100)) * 1024 * 1024
                if free.free < reserve:
                    raise OSError(
                        f"Storage reserve reached: {free.free} bytes remain, {reserve} required"
                    )
                light_entity = self.cfg.get("light")
                state = self.hass.states.get(light_entity) if light_entity else None
                light_was_on = bool(state and state.state == "on")
                try:
                    if light_entity and not light_was_on:
                        await self.hass.services.async_call(
                            "homeassistant", "turn_on", {"entity_id": light_entity}, blocking=True
                        )
                        await asyncio.sleep(max(0, int(self.cfg.get("light_wait", 2))))
                    result = await self.capture_adapter.capture(
                        self.active["frames"][-1].get("sha256") if self.active["frames"] else None
                    )
                finally:
                    if light_entity and not light_was_on:
                        try:
                            await self.hass.services.async_call(
                                "homeassistant",
                                "turn_off",
                                {"entity_id": light_entity},
                                blocking=True,
                            )
                        except Exception as light_error:
                            self.log(
                                "ERROR",
                                "Unable to restore capture light state",
                                entity_id=light_entity,
                                error=repr(light_error),
                            )
                image = type("CapturedImage", (), {"content": result.content})()
                dimensions = await self.hass.async_add_executor_job(
                    self._validate_jpeg, image.content
                )
                now = dt_util.now()
                idx = len(self.active["frames"]) + 1
                filename = f"{idx:06d}_{now.strftime('%Y%m%d_%H%M%S')}.jpg"
                path = Path(self.active["path"]) / "captures" / filename
                await self.hass.async_add_executor_job(
                    self._write_original_frame, path, image.content
                )
                if idx == 1:
                    thumbnail = Path(self.active["path"]) / "thumbnail.jpg"
                    valid_thumbnail = await self.hass.async_add_executor_job(
                        self._make_thumbnail, path, thumbnail
                    )
                    if valid_thumbnail:
                        self.active["thumbnail"] = thumbnail.name
                    else:
                        self.log(
                            "WARNING",
                            "Unable to create session thumbnail; original frame retained",
                            operation_id=op,
                        )
                sensor_values = {}
                for key in ("temperature", "humidity", "battery", "wifi"):
                    entity_id = self.cfg.get(key) or self.detected_sensors.get(key)
                    state = self.hass.states.get(entity_id) if entity_id else None
                    if state and state.state not in ("unknown", "unavailable"):
                        sensor_values[key] = {
                            "entity_id": entity_id,
                            "value": state.state,
                            "unit": state.attributes.get("unit_of_measurement"),
                            "observed_at": state.last_changed.isoformat(),
                        }
                extra_entities = self.cfg.get("additional_sensors", [])
                if isinstance(extra_entities, str):
                    extra_entities = [extra_entities]
                for entity_id in extra_entities:
                    if not isinstance(entity_id, str) or entity_id in sensor_values:
                        continue
                    state = self.hass.states.get(entity_id)
                    if state and state.state not in ("unknown", "unavailable"):
                        sensor_values[entity_id] = {
                            "entity_id": entity_id,
                            "value": state.state,
                            "unit": state.attributes.get("unit_of_measurement"),
                            "observed_at": state.last_changed.isoformat(),
                        }
                try:
                    temperature = float(sensor_values.get("temperature", {}).get("value"))
                except (TypeError, ValueError):
                    temperature = None
                if temperature is not None:
                    statistics = self.active.setdefault(
                        "temperature_statistics",
                        {"count": 0, "sum": 0.0, "minimum": temperature, "maximum": temperature},
                    )
                    statistics["count"] += 1
                    statistics["sum"] += temperature
                    statistics["minimum"] = min(statistics["minimum"], temperature)
                    statistics["maximum"] = max(statistics["maximum"], temperature)
                    statistics["average"] = statistics["sum"] / statistics["count"]
                safe_attempt_details = redact(result.attempt_details)
                duration_ms = round((time.monotonic() - operation_started) * 1000)
                self.active["capture_bytes_total"] = self.active.get("capture_bytes_total", 0) + len(image.content)
                timing = self.active.setdefault(
                    "capture_timing_statistics",
                    {"count": 0, "sum_ms": 0, "average_ms": None, "maximum_ms": 0},
                )
                timing["count"] += 1
                timing["sum_ms"] += duration_ms
                timing["maximum_ms"] = max(timing["maximum_ms"], duration_ms)
                timing["average_ms"] = timing["sum_ms"] / timing["count"]
                self.active["frames"].append(
                    {
                        "id": idx,
                        "operation_id": op,
                        "time": now.isoformat(),
                        "file": filename,
                        "sha256": hashlib.sha256(image.content).hexdigest(),
                        "previous_sha256": result.previous_sha256,
                        "changed_since_previous": (
                            result.sha256 != result.previous_sha256
                            if result.previous_sha256
                            else None
                        ),
                        "bytes": len(image.content),
                        "status": "ok",
                        "freshness": result.freshness,
                        "adapter": result.adapter,
                        "attempts": result.attempts,
                        "attempt_details": safe_attempt_details,
                        "resolution": dimensions,
                        "duration_ms": duration_ms,
                        "sensors": sensor_values,
                        "elapsed_seconds": max(
                            0,
                            (now - dt_util.parse_datetime(self.active["started"])).total_seconds(),
                        ),
                        "rotation_degrees": int(
                            self.active.get("rotation_degrees", self.cfg.get("rotation_degrees", 0))
                        ),
                    }
                )
                await self._async_meta(frames_changed=True)
                await self.hass.async_add_executor_job(self._write_sensors_csv)
                self.log(
                    "INFO",
                    "Frame saved",
                    component="capture",
                    operation_id=op,
                    frame_number=idx,
                    scheduled_at=scheduled_at.isoformat() if scheduled_at else None,
                    started_at=capture_started_at.isoformat(),
                    completed_at=now.isoformat(),
                    camera=self.cfg["camera"],
                    adapter=result.adapter,
                    attempts=result.attempts,
                    attempt_details=safe_attempt_details,
                    freshness=result.freshness,
                    previous_sha256=result.previous_sha256,
                    changed_since_previous=(
                        result.sha256 != result.previous_sha256
                        if result.previous_sha256
                        else None
                    ),
                    sha256=result.sha256,
                    resolution=dimensions,
                    sensors=sensor_values,
                    elapsed_seconds=self.active["frames"][-1]["elapsed_seconds"],
                    duration_ms=duration_ms,
                    file=str(path.resolve()),
                    bytes=len(image.content),
                    next_capture_at=(
                        now
                        + timedelta(
                            seconds=self.active.get("interval", self.cfg.get("interval", 300))
                        )
                    ).isoformat(),
                    result="success",
                )
                self.hass.bus.async_fire(
                    f"{DOMAIN}_capture_saved",
                    {
                        "entry_id": self.entry.entry_id,
                        "session_id": self.active["id"],
                        "frame_id": idx,
                        "file": filename,
                    },
                )
                if self.active.get("measure_growth", True):
                    task = asyncio.create_task(
                        self._analyze_growth_frame(
                            self.active["id"], self.active["frames"][-1], len(self.active["frames"])
                        )
                    )
                    self.analysis_tasks.add(task)
                    task.add_done_callback(self.analysis_tasks.discard)
            except Exception as err:
                error_text = redact(repr(err))
                self.active.setdefault("capture_errors", []).append(
                    {
                        "operation_id": op,
                        "time": dt_util.now().isoformat(),
                        "status": "error",
                        "error": error_text,
                        "duration_ms": round((time.monotonic() - operation_started) * 1000),
                    }
                )
                await self._async_meta()
                self.log(
                    "ERROR",
                    "Capture failed",
                    component="capture",
                    operation_id=op,
                    frame_number=len(self.active.get("frames", [])) + 1,
                    scheduled_at=scheduled_at.isoformat() if scheduled_at else None,
                    duration_ms=round((time.monotonic() - operation_started) * 1000),
                    attempt_details=getattr(err, "attempt_details", []),
                    error=error_text,
                    result="error",
                )
                self.hass.bus.async_fire(
                    f"{DOMAIN}_capture_failed",
                    {
                        "entry_id": self.entry.entry_id,
                        "session_id": self.active["id"],
                        "operation_id": op,
                        "error": error_text,
                    },
                )
                raise

    async def _analyze_growth_frame(self, session_id, frame, total_frames):
        """Analyze one saved frame away from the capture path and HA event loop."""
        from . import growth

        lock = self.analysis_locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            analysis_ok = False
            try:
                folder = await self.find_session(session_id)
                if folder is None:
                    raise FileNotFoundError(
                        f"Session {session_id} disappeared before growth analysis"
                    )
                metadata = await self.hass.async_add_executor_job(
                    lambda: json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
                )
                session_rotation = metadata.get("rotation_degrees")
                if session_rotation is None:
                    session_rotation = metadata.get("video", {}).get(
                        "rotation_degrees", self.cfg.get("rotation_degrees", 0)
                    )
                outcome = await self.hass.async_add_executor_job(
                    growth.process_frame,
                    folder,
                    self.root,
                    self.entry.entry_id,
                    session_id,
                    frame,
                    int(session_rotation),
                    growth.ANALYSIS_VERSION,
                    total_frames,
                )
                result = outcome["result"]
                analysis_ok = True
                self.log(
                    "INFO" if not result.get("frames", [])[-1].get("error") else "WARNING",
                    "Growth frame analysis updated",
                    component="growth_analysis",
                    session_id=session_id,
                    frame_id=frame.get("id"),
                    analysis_version=growth.ANALYSIS_VERSION,
                    skipped=outcome["skipped"],
                    status=result.get("status"),
                    duration_ms=(result.get("frames", [])[-1] or {}).get("duration_ms"),
                    error=(result.get("frames", [])[-1] or {}).get("error"),
                )
            except Exception as err:
                self.log(
                    "ERROR",
                    "Growth frame analysis failed; capture retained",
                    component="growth_analysis",
                    session_id=session_id,
                    frame_id=frame.get("id"),
                    analysis_version=growth.ANALYSIS_VERSION,
                    error=repr(err),
                    exc_info=True,
                )
        self.hass.bus.async_fire(
            f"{DOMAIN}_analysis_updated",
            {
                "entry_id": self.entry.entry_id,
                "session_id": session_id,
                "frame_id": frame.get("id"),
                "analysis_version": growth.ANALYSIS_VERSION,
                "status": "updated" if analysis_ok else "failed",
            },
        )

    async def process_growth_session(self, session_id):
        """Queue reprocessing of every persisted frame using the current algorithm version."""
        from . import growth

        key = (session_id, growth.ANALYSIS_VERSION)
        current = self.analysis_session_tasks.get(key)
        if current and not current.done():
            return {"status": "running", "analysis_version": growth.ANALYSIS_VERSION}
        folder = await self.find_session(session_id)
        if folder is None:
            raise FileNotFoundError("Session was not found")
        metadata = await self.hass.async_add_executor_job(
            lambda: json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        )
        frames = metadata.get("frames", [])
        await self.hass.async_add_executor_job(
            growth.prepare_result,
            self.root,
            self.entry.entry_id,
            session_id,
            growth.ANALYSIS_VERSION,
            len(frames),
        )

        async def run():
            if not frames:
                await self.hass.async_add_executor_job(
                    growth.initialize_empty,
                    self.root,
                    self.entry.entry_id,
                    session_id,
                    growth.ANALYSIS_VERSION,
                )
            self.log(
                "INFO",
                "Growth session processing started",
                component="growth_analysis",
                session_id=session_id,
                analysis_version=growth.ANALYSIS_VERSION,
                frame_count=len(frames),
                session_path=str(folder.resolve()),
            )
            for index, frame in enumerate(frames):
                await self._analyze_growth_frame(session_id, frame, len(frames))
                if index % 10 == 0:
                    await asyncio.sleep(0)
            self.hass.bus.async_fire(
                f"{DOMAIN}_analysis_updated",
                {
                    "entry_id": self.entry.entry_id,
                    "session_id": session_id,
                    "analysis_version": growth.ANALYSIS_VERSION,
                    "status": "complete",
                },
            )
            self.log(
                "INFO",
                "Growth session processing completed",
                component="growth_analysis",
                session_id=session_id,
                analysis_version=growth.ANALYSIS_VERSION,
                frame_count=len(frames),
            )

        task = asyncio.create_task(run())
        self.analysis_session_tasks[key] = task
        self.analysis_tasks.add(task)
        task.add_done_callback(self.analysis_tasks.discard)
        return {"status": "queued", "analysis_version": growth.ANALYSIS_VERSION}

    async def set_growth_enabled(self, enabled):
        if not self.active or self.active.get("status") == "finished":
            raise ValueError("There is no active session to change")
        self.active["measure_growth"] = bool(enabled)
        await self._async_meta()
        self.log(
            "INFO",
            "Growth measurement setting changed",
            component="growth_analysis",
            session_id=self.active["id"],
            measure_growth=bool(enabled),
        )
        if enabled:
            return await self.process_growth_session(self.active["id"])
        return {"status": "disabled"}

    @staticmethod
    def _validate_jpeg(content):
        return storage.validate_jpeg(content)

    async def finish(self):
        async with self.lock:
            if not self.active or self.active.get("status") == "finished":
                return
            # Acquiring the lock drains a capture already in progress before finalization.
            if self.task:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
                self.task = None
            self.active["status"] = "finished"
            self.active["ended"] = dt_util.now().isoformat()
            session_id = self.active["id"]
            await self._async_meta()
            self.log("INFO", "Session finished")
            self.hass.bus.async_fire(
                f"{DOMAIN}_session_finished",
                {"entry_id": self.entry.entry_id, "session_id": self.active["id"]},
            )
        self._schedule_video(session_id)

    def _schedule_video(self, session_id):
        """Track each automatic encode so unload can cancel every child process."""
        existing = self.video_tasks.get(session_id)
        if existing and not existing.done():
            self.log("DEBUG", "Video generation already scheduled", session_id=session_id)
            return
        task = asyncio.create_task(self._generate_finished_session(session_id))
        self.video_tasks[session_id] = task
        self.video_task = task
        self.video_task_session_id = session_id
        task.add_done_callback(
            lambda done, ident=session_id: self.video_tasks.pop(ident, None)
            if self.video_tasks.get(ident) is done
            else None
        )

    async def _generate_finished_session(self, session_id):
        try:
            await self.generate_video(session_id=session_id)
        except Exception as err:
            self.log(
                "ERROR",
                "Automatic video generation failed",
                session_id=session_id,
                error=repr(err),
            )

    async def pause(self):
        async with self.lock:
            if self.active and self.active["status"] == "running":
                self.active["status"] = "paused"
                if self.task:
                    self.task.cancel()
                    await asyncio.gather(self.task, return_exceptions=True)
                    self.task = None
                await self._async_meta()
                self.log("INFO", "Session paused")

    async def resume(self):
        if self.active and self.active["status"] == "paused":
            self.active["status"] = "running"
            await self._async_meta()
            self.log("INFO", "Session resumed")
            self.task = asyncio.create_task(self._loop())

    async def generate_video(self, fps=None, session_id=None, **options):
        options["_operation_id"] = uuid.uuid4().hex
        task_session_id = session_id or (self.active or {}).get("id")
        current_task = asyncio.current_task()
        existing_task = self.video_tasks.get(task_session_id) if task_session_id else None
        if existing_task and existing_task is not current_task and not existing_task.done():
            raise RuntimeError("Video generation is already running for this session")
        if task_session_id and current_task:
            self.video_tasks[task_session_id] = current_task
        try:
            await self._generate_video_locked(fps, session_id, options)
        finally:
            if task_session_id and current_task and self.video_tasks.get(task_session_id) is current_task:
                self.video_tasks.pop(task_session_id, None)

    async def _generate_video_locked(self, fps, session_id, options):
        async with self.video_lock:
            session = (
                self.active
                if self.active and (not session_id or self.active.get("id") == session_id)
                else None
            )
            context_token = None
            try:
                if session is None and session_id:
                    folder = await self.find_session(session_id)
                    if folder:
                        session = await self.hass.async_add_executor_job(
                            lambda: json.loads(
                                (folder / "metadata.json").read_text(encoding="utf-8")
                            )
                        )
                if session is None:
                    raise FileNotFoundError("Session not found")
                if session.get("status") in ("running", "paused") and session is not self.active:
                    raise ValueError("Cannot generate a video for an unfinished inactive session")
                preview = bool(options.get("preview"))
                if preview and session.get("status") not in ("running", "paused"):
                    raise ValueError("Preview generation requires an active or paused session")
                video_key = "preview_video" if preview else "video"
                operation_id = options["_operation_id"]
                context_token = self._log_context.set((session["id"], session["path"], operation_id))
                session.setdefault(video_key, {})
                session[video_key].update(
                    {"status": "generating", "progress": 0, "task_id": operation_id}
                )
                await self._async_meta(session)
                await self._generate_video(fps, session, options)
            except Exception as err:
                if session:
                    video_key = "preview_video" if options.get("preview") else "video"
                    session[video_key] = {"status": "failed", "progress": 0, "error": repr(err)}
                    await self._async_meta(session)
                    self.hass.bus.async_fire(
                        f"{DOMAIN}_video_failed",
                        {
                            "entry_id": self.entry.entry_id,
                            "session_id": session["id"],
                            "error": repr(err),
                            "preview": bool(options.get("preview")),
                        },
                    )
                raise
            finally:
                if context_token is not None:
                    self._log_context.reset(context_token)

    async def _generate_video(self, fps, session, options=None):
        """Delegate encoding and validation to the video subsystem."""
        from .video import generate

        return await generate(self, fps, session, options)

    async def export_diagnostics(self, session_id=None, include_media=False):
        """Create a redacted archive without photos or videos by default."""
        await self.async_flush_logs()
        import platform
        import re

        if session_id and not re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
            raise ValueError("Invalid session identifier")
        import zipfile

        destination = self.root / "logs" / f"diagnostic_{uuid.uuid4().hex}.zip"
        root = self.root / self.entry.entry_id
        entity_states = {}
        for key in ("camera", "temperature", "humidity", "battery", "wifi", "light"):
            entity_id = self.cfg.get(key) or self.detected_sensors.get(key)
            state = self.hass.states.get(entity_id) if entity_id else None
            entity_states[key] = {
                "entity_id": entity_id,
                "state": state.state if state else None,
                "last_changed": state.last_changed.isoformat() if state else None,
            }

        def create():
            destination.parent.mkdir(parents=True, exist_ok=True)
            temp = destination.with_suffix(".tmp")
            ffmpeg_info = {"path": _ffmpeg_executable(), "version": None, "h264_encoders": []}
            if ffmpeg_info["path"]:
                try:
                    import subprocess

                    probe = subprocess.run(
                        [ffmpeg_info["path"], "-hide_banner", "-encoders"],
                        capture_output=True,
                        text=True,
                        timeout=20,
                        check=False,
                    )
                    output = probe.stdout + probe.stderr
                    ffmpeg_info["version"] = next(
                        (
                            line.strip()
                            for line in output.splitlines()
                            if "ffmpeg version" in line.lower()
                        ),
                        None,
                    )
                    ffmpeg_info["h264_encoders"] = [
                        line.strip() for line in output.splitlines() if "264" in line.lower()
                    ]
                except (OSError, subprocess.TimeoutExpired) as err:
                    ffmpeg_info["error"] = repr(err)
            with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                safe_config = redact(
                    {
                        key: value
                        for key, value in self.cfg.items()
                        if not any(
                            secret in key.lower()
                            for secret in ("password", "token", "secret", "custom_action_data")
                        )
                    }
                )
                archive.writestr("config.json", json.dumps(safe_config, indent=2, default=str))
                archive.writestr(
                    "environment.json",
                    json.dumps(
                        {
                            "python": platform.python_version(),
                            "platform": platform.platform(),
                            "architecture": platform.machine(),
                            "ffmpeg": ffmpeg_info,
                            "entities": entity_states,
                        },
                        indent=2,
                    ),
                )
                for log_file in (self.root / "logs").glob("integration.*"):
                    if log_file.is_file() and not log_file.name.endswith(".zip"):
                        archive.write(log_file, f"logs/{log_file.name}")
                if root.exists():
                    for metadata in root.glob("*/metadata.json"):
                        try:
                            data = json.loads(metadata.read_text(encoding="utf-8"))
                        except (OSError, ValueError):
                            continue
                        data_id = data.get("id")
                        if not isinstance(data_id, str) or not re.fullmatch(
                            r"[A-Fa-f0-9]{32}", data_id
                        ):
                            continue
                        if session_id and data_id != session_id:
                            continue
                        prefix = f"sessions/{data_id}"
                        archive.writestr(
                            f"{prefix}/metadata.json",
                            json.dumps(redact(data), indent=2, default=str),
                        )
                        session_logs = metadata.parent / "logs"
                        if session_logs.exists():
                            for log_file in session_logs.iterdir():
                                if log_file.is_file():
                                    archive.write(log_file, f"{prefix}/logs/{log_file.name}")
                        if include_media:
                            for media_file in metadata.parent.rglob("*"):
                                relative_media = media_file.relative_to(metadata.parent)
                                if (
                                    media_file.is_file()
                                    and not media_file.is_symlink()
                                    and (
                                        "captures" in relative_media.parts
                                        or media_file.suffix.lower()
                                        in (".mp4", ".jpg", ".jpeg", ".png")
                                    )
                                ):
                                    archive.write(media_file, f"{prefix}/{relative_media}")
                        inventory = []
                        for item in metadata.parent.rglob("*"):
                            relative = item.relative_to(metadata.parent)
                            if "captures" in relative.parts or item.suffix.lower() in (
                                ".mp4",
                                ".jpg",
                                ".jpeg",
                                ".png",
                            ):
                                continue
                            if item.is_file():
                                inventory.append(
                                    {"path": str(relative), "bytes": item.stat().st_size}
                                )
                        archive.writestr(
                            f"{prefix}/inventory.json", json.dumps(inventory, indent=2)
                        )
                archive.writestr(
                    "NOTICE.txt",
                    "Photos and videos are excluded by default. Diagnostic contents may contain local paths and should be reviewed before sharing.\n",
                )
            temp.replace(destination)

        await self.hass.async_add_executor_job(create)
        self.log("INFO", "Diagnostic bundle created", path=str(destination), session_id=session_id)
        return destination

    async def clear_logs(self):
        """Clear persisted integration/session logs while preserving diagnostic ZIPs."""
        await self.async_flush_logs()
        global_logs = self.root / "logs"
        session_root = self.root / self.entry.entry_id

        def clear():
            files = []
            for base in (global_logs,):
                if base.exists():
                    files.extend(
                        path
                        for path in base.iterdir()
                        if path.is_file()
                        and (
                            path.name.startswith("integration.")
                            or path.name == "errors.log"
                            or path.name.startswith("errors.log.")
                        )
                    )
            if session_root.exists():
                files.extend(path for path in session_root.glob("*/logs/*") if path.is_file())
            for path in files:
                path.unlink(missing_ok=True)
            return len(files)

        count = await self.hass.async_add_executor_job(clear)
        self.log("WARNING", "Persisted logs cleared by administrator", deleted_files=count)
        return count
