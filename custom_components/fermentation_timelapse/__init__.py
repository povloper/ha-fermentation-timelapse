import asyncio
import gzip
import json
import logging
import re
from pathlib import Path

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.components.frontend import async_register_built_in_panel, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS
from .manager import Manager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
DIAGNOSTIC_PROBES = frozenset(
    {
        "camera",
        "capture",
        "image_update",
        "permissions",
        "sensors",
        "storage",
        "space",
        "ffmpeg",
        "generate_video",
        "validate_session",
        "validate_photos",
        "validate_mp4",
    }
)


def _parse_log_time(value):
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        raise ValueError("Log date filters must be ISO-8601 timestamps")
    return dt_util.as_utc(parsed)


def _log_matches(row, filters):
    level = filters.get("level", "").upper()
    query = filters.get("query", "").casefold()
    if level and row.get("level") != level:
        return False
    result = filters.get("result", "").casefold()
    if result and str(row.get("result", "")).casefold() != result:
        return False
    for key in ("session_id", "operation_id", "component"):
        if filters.get(key) and row.get(key) != filters[key]:
            return False
    if query and query not in json.dumps(row, ensure_ascii=False).casefold():
        return False
    stamp = None
    if filters.get("start") or filters.get("end"):
        stamp = _parse_log_time(row.get("timestamp", ""))
        if stamp is None:
            return False
        start = filters.get("_start_time")
        end = filters.get("_end_time")
        if "_start_time" not in filters:
            start = _parse_log_time(filters.get("start"))
        if "_end_time" not in filters:
            end = _parse_log_time(filters.get("end"))
        if start and stamp < start or end and stamp > end:
            return False
    return True


def _iter_jsonl_reverse(path: Path, chunk_size=64 * 1024):
    """Yield JSONL records newest-first without loading a large log into memory."""
    with path.open("rb") as stream:
        position = stream.seek(0, 2)
        remainder = b""
        while position:
            size = min(chunk_size, position)
            position -= size
            stream.seek(position)
            lines = (stream.read(size) + remainder).split(b"\n")
            remainder = lines.pop(0)
            for line in reversed(lines):
                if line:
                    yield line.decode("utf-8", errors="replace")
        if remainder:
            yield remainder.decode("utf-8", errors="replace")


def _rotated_log_paths(path: Path, newest_first: bool):
    backups = []
    for candidate in path.parent.glob(f"{path.name}.*.gz"):
        match = re.fullmatch(re.escape(path.name) + r"\.(\d+)\.gz", candidate.name)
        if match:
            backups.append((int(match.group(1)), candidate))
    backups.sort(key=lambda item: item[0], reverse=not newest_first)
    ordered = [path, *(item[1] for item in backups)] if newest_first else [
        *(item[1] for item in backups), path
    ]
    return [candidate for candidate in ordered if candidate.is_file()]


def _iter_all_log_lines(path: Path, newest_first: bool):
    """Iterate current and compressed JSONL rotations in chronological order."""
    for source in _rotated_log_paths(path, newest_first):
        if source.suffix == ".gz":
            with gzip.open(source, "rt", encoding="utf-8", errors="replace") as stream:
                lines = stream.readlines()
            yield from reversed(lines) if newest_first else lines
        elif newest_first:
            yield from _iter_jsonl_reverse(source)
        else:
            with source.open(encoding="utf-8") as stream:
                yield from stream


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Controls live in the Fermentació sidebar; remove legacy entity controls
    # created by previous releases so the device page remains informational.
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain in {"switch", "number", "button"}:
            registry.async_remove(entity.entity_id)
    if not hass.data[DOMAIN].get("media_view_registered"):
        from .media import (
            DiagnosticDownloadView,
            GrowthAnnotationView,
            PreviewImageView,
            SessionMediaView,
        )

        hass.http.register_view(SessionMediaView)
        hass.http.register_view(DiagnosticDownloadView)
        hass.http.register_view(PreviewImageView)
        hass.http.register_view(GrowthAnnotationView)
        hass.data[DOMAIN]["media_view_registered"] = True
    mgr = Manager(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = mgr
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    try:
        await mgr.async_start()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await mgr.async_stop()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    if not hass.data[DOMAIN].get("panel"):
        async_register_built_in_panel(
            hass,
            "custom",
            sidebar_title="Fermentació",
            sidebar_icon="mdi:bread-slice",
            frontend_url_path="fermentation-timelapse",
            config={
                "_panel_custom": {
                    "name": "fermentation-timelapse-panel",
                    # The cache key must change with each release. HA's frontend can
                    # keep custom panel modules in its module cache across reloads.
                    "module_url": "/fermentation_timelapse/fermentation-timelapse.js?v=0.2.15",
                }
            },
            require_admin=False,
        )
        hass.data[DOMAIN]["panel"] = True
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    "/fermentation_timelapse/fermentation-timelapse.js",
                    hass.config.path(
                        "custom_components/fermentation_timelapse/www/fermentation-timelapse.js"
                    ),
                    False,
                )
            ]
        )
    if not hass.data[DOMAIN].get("services"):

        async def get_manager(call: ServiceCall):
            ident = call.data.get("entry_id")
            manager = hass.data[DOMAIN].get(ident)
            if not isinstance(manager, Manager):
                raise TypeError("Unknown fermentation entry")
            return manager

        async def action(method, call):
            manager = await get_manager(call)
            await getattr(manager, method)(
                **{k: v for k, v in call.data.items() if k not in ("entry_id",)}
            )

        for name, method in (
            ("start", "start"),
            ("finish", "finish"),
            ("pause", "pause"),
            ("resume", "resume"),
            ("capture", "capture"),
            ("preview_capture", "capture_preview"),
            ("generate_video", "generate_video"),
        ):
            async def handle_action(call, selected_method=method):
                await action(selected_method, call)

            hass.services.async_register(DOMAIN, name, handle_action)
        hass.data[DOMAIN]["services"] = True
    if not hass.data[DOMAIN].get("ws_registered"):
        for handler in (
            ws_command,
            ws_action,
            ws_capture_preview,
            ws_sessions,
            ws_frames,
            ws_timeline,
            ws_growth_analysis,
            ws_frame,
            ws_logs,
            ws_export_logs,
            ws_export_diagnostics,
            ws_set_log_level,
            ws_update_session,
            ws_delete_session,
            ws_set_setting,
            ws_diagnostic_probe,
            ws_clear_logs,
        ):
            websocket_api.async_register_command(hass, handler)
        hass.data[DOMAIN]["ws_registered"] = True
    return True


@websocket_api.websocket_command({"type": "fermentation_timelapse/list"})
@websocket_api.async_response
async def ws_command(hass, connection, msg):
    managers = [m for m in hass.data[DOMAIN].values() if isinstance(m, Manager)]
    entries = await asyncio.gather(*(manager.async_summary() for manager in managers))
    for row, manager in zip(entries, managers, strict=True):
        row["latest_preview_capture"] = manager.latest_preview_capture
    if connection.user.is_admin:
        for row, manager in zip(entries, managers, strict=True):
            if row.get("session"):
                row["session"]["path"] = manager.active.get("path")
    connection.send_result(msg["id"], {"entries": entries})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/action",
        vol.Required("entry_id"): str,
        vol.Required("action"): str,
        vol.Optional("data", default={}): dict,
    }
)
@websocket_api.async_response
async def ws_action(hass, connection, msg):
    """Run a sidebar session action over the authenticated HA WebSocket."""
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    methods = {
        "start": manager.start if isinstance(manager, Manager) else None,
        "finish": manager.finish if isinstance(manager, Manager) else None,
        "pause": manager.pause if isinstance(manager, Manager) else None,
        "resume": manager.resume if isinstance(manager, Manager) else None,
        "capture": manager.capture if isinstance(manager, Manager) else None,
        "recover_session": manager.recover_session if isinstance(manager, Manager) else None,
        "preview_capture": manager.capture_preview if isinstance(manager, Manager) else None,
        "generate_video": manager.generate_video if isinstance(manager, Manager) else None,
        "set_growth_enabled": manager.set_growth_enabled if isinstance(manager, Manager) else None,
    }
    method = methods.get(msg["action"])
    if method is None:
        connection.send_error(msg["id"], "invalid_format", "Unknown fermenter action")
        return
    data = msg["data"]
    if not isinstance(data, dict):
        connection.send_error(msg["id"], "invalid_format", "Action data must be an object")
        return
    if msg["action"] == "recover_session" and not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access is required")
        return
    try:
        result = await method(**data)
    except Exception as err:
        connection.send_error(msg["id"], "action_failed", str(err))
        return
    connection.send_result(msg["id"], {"result": result})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/capture_preview",
        vol.Required("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_capture_preview(hass, connection, msg):
    """Take and retain one in-memory still for the sidebar preview."""
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    try:
        result = await manager.capture_preview()
    except Exception as err:
        connection.send_error(msg["id"], "capture_failed", str(err))
        return
    connection.send_result(msg["id"], {"preview": result})


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    manager = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if isinstance(manager, Manager) and manager.skip_reload_update:
        manager.skip_reload_update = False
        manager.cfg = dict(entry.data) | dict(entry.options)
        manager.capture_adapter.config = manager.cfg
        manager.level = str(manager.cfg.get("log_level", manager.level)).upper()
        manager.diagnostics.logger.setLevel(getattr(logging, manager.level, logging.INFO))
        return
    if isinstance(manager, Manager):
        new_config = dict(entry.data) | dict(entry.options)
        excluded = {"custom_action_data"}
        changes = {
            key: {
                "previous": manager.cfg.get(key),
                "new": value,
            }
            for key, value in new_config.items()
            if key not in excluded
            and manager.cfg.get(key) != value
            and not re.search(r"(?i)(password|token|secret|credential|cookie)", key)
        }
        if changes:
            manager.log("INFO", "Configuration updated", changes=changes)
            await manager.async_flush_logs()
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    mgr = hass.data[DOMAIN].get(entry.entry_id)
    if not isinstance(mgr, Manager):
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        return False
    await mgr.async_stop()
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not any(isinstance(value, Manager) for value in hass.data[DOMAIN].values()):
        if hass.data[DOMAIN].pop("panel", False):
            async_remove_panel(hass, "fermentation-timelapse", warn_if_unknown=False)
        if hass.data[DOMAIN].pop("services", False):
            for service in ("start", "finish", "pause", "resume", "capture", "generate_video"):
                hass.services.async_remove(DOMAIN, service)
    return True


@websocket_api.websocket_command({"type": "fermentation_timelapse/sessions", "entry_id": str})
@websocket_api.async_response
async def ws_sessions(hass, connection, msg):
    import json

    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    is_admin = connection.user.is_admin

    def read_sessions():
        items = []
        base = manager.root / manager.entry.entry_id
        if base.exists():
            for meta in base.glob("*/metadata.json"):
                summary_path = meta.with_name("summary.json")
                try:
                    if summary_path.is_file():
                        data = json.loads(summary_path.read_text(encoding="utf-8"))
                    else:
                        data = json.loads(meta.read_text(encoding="utf-8"))
                        frames = data.pop("frames", [])
                        errors = data.pop("capture_errors", [])
                        temperatures = []
                        for frame in frames:
                            value = frame.get("sensors", {}).get("temperature", {}).get("value")
                            try:
                                if value is not None:
                                    temperatures.append(float(value))
                            except (TypeError, ValueError):
                                continue
                        data.update(
                            {
                                "frame_count": len(frames),
                                "last_frame": frames[-1] if frames else None,
                                "capture_error_count": len(errors),
                                "last_capture_error": errors[-1].get("error") if errors else None,
                                "capture_bytes_total": sum(frame.get("bytes", 0) for frame in frames),
                                "temperature_statistics": (
                                    {
                                        "average": sum(temperatures) / len(temperatures),
                                        "minimum": min(temperatures),
                                        "maximum": max(temperatures),
                                    }
                                    if temperatures
                                    else None
                                ),
                                "capture_timing_statistics": _capture_timing_stats(frames),
                            }
                        )
                        data.pop("path", None)
                        manager._write_metadata(summary_path, json.dumps(data, indent=2))
                    data["logs_bytes"] = sum(
                        item.stat().st_size
                        for item in (meta.parent / "logs").glob("*")
                        if item.is_file()
                    ) if (meta.parent / "logs").exists() else 0
                    if is_admin:
                        data["path"] = str(meta.parent.resolve())
                    items.append(data)
                except (OSError, ValueError, TypeError) as err:
                    manager.log(
                        "ERROR",
                        "Invalid session metadata in history",
                        path=str(meta),
                        error=repr(err),
                    )
        return sorted(items, key=lambda row: row.get("started", ""), reverse=True)

    connection.send_result(
        msg["id"], {"sessions": await hass.async_add_executor_job(read_sessions)}
    )


def _capture_timing_stats(frames):
    durations = []
    for frame in frames:
        try:
            if frame.get("duration_ms") is not None:
                durations.append(float(frame["duration_ms"]))
        except (TypeError, ValueError):
            continue
    return {
        "count": len(durations),
        "average_ms": sum(durations) / len(durations) if durations else None,
        "maximum_ms": max(durations) if durations else None,
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/frames",
        vol.Required("entry_id"): str,
        vol.Required("session_id"): str,
        vol.Required("page"): int,
        vol.Optional("page_size", default=100): int,
    }
)
@websocket_api.async_response
async def ws_frames(hass, connection, msg):
    import json

    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager) or not re.fullmatch(r"[A-Fa-f0-9]{32}", msg["session_id"]):
        connection.send_error(msg["id"], "invalid_format", "Invalid entry or session identifier")
        return
    folder = await manager.find_session(msg["session_id"])
    if folder is None:
        connection.send_error(msg["id"], "not_found", "Session not found")
        return
    page = max(0, msg["page"])
    page_size = max(1, min(200, msg["page_size"]))

    def read_page():
        start = page * page_size
        page_file = folder / "frame_pages" / f"{page:06d}.json"
        summary_file = folder / "summary.json"
        if page_file.is_file():
            page_data = json.loads(page_file.read_text(encoding="utf-8"))
            total = (
                json.loads(summary_file.read_text(encoding="utf-8")).get(
                    "frame_count", page_data.get("total", 0)
                )
                if summary_file.is_file()
                else page_data.get("total", 0)
            )
            return {
                "frames": page_data.get("frames", [])[:page_size],
                "offset": start,
                "total": total,
            }
        metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        frames = metadata.get("frames", [])
        Manager._write_all_frame_pages(folder, frames)
        return {"frames": frames[start : start + page_size], "offset": start, "total": len(frames)}

    connection.send_result(msg["id"], await hass.async_add_executor_job(read_page))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/timeline",
        vol.Required("entry_id"): str,
        vol.Required("session_id"): str,
        vol.Optional("max_points", default=1500): int,
    }
)
@websocket_api.async_response
async def ws_timeline(hass, connection, msg):
    import json

    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager) or not re.fullmatch(r"[A-Fa-f0-9]{32}", msg["session_id"]):
        connection.send_error(msg["id"], "invalid_format", "Invalid entry or session identifier")
        return
    folder = await manager.find_session(msg["session_id"])
    if folder is None:
        connection.send_error(msg["id"], "not_found", "Session not found")
        return
    limit = max(100, min(2000, msg["max_points"]))

    def read_timeline():
        frames = json.loads((folder / "metadata.json").read_text(encoding="utf-8")).get(
            "frames", []
        )
        stride = max(1, (len(frames) + limit - 1) // limit)
        indexes = list(range(0, len(frames), stride))
        if frames and indexes[-1] != len(frames) - 1:
            indexes.append(len(frames) - 1)
        return {
            "total": len(frames),
            "points": [
                {
                    "index": index,
                    "time": frames[index].get("time"),
                    "sensors": frames[index].get("sensors", {}),
                }
                for index in indexes
            ],
        }

    connection.send_result(msg["id"], await hass.async_add_executor_job(read_timeline))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/growth_analysis",
        vol.Required("entry_id"): str,
        vol.Required("session_id"): str,
        vol.Required("action"): vol.In(("status", "process")),
        vol.Optional("version"): str,
    }
)
@websocket_api.async_response
async def ws_growth_analysis(hass, connection, msg):
    """List versioned measurements or schedule explicit session reprocessing."""
    from . import growth

    manager = hass.data[DOMAIN].get(msg["entry_id"])
    session_id = msg["session_id"]
    if not isinstance(manager, Manager) or not re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
        connection.send_error(msg["id"], "invalid_format", "Invalid entry or session identifier")
        return
    folder = await manager.find_session(session_id)
    if folder is None:
        connection.send_error(msg["id"], "not_found", "Session not found")
        return
    if msg["action"] == "process":
        if not connection.user.is_admin:
            connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
            return
        try:
            result = await manager.process_growth_session(session_id)
        except (OSError, ValueError) as err:
            connection.send_error(msg["id"], "analysis_failed", str(err))
            return
        connection.send_result(msg["id"], result)
        return

    try:
        versions = await hass.async_add_executor_job(
            growth.list_versions, manager.root, manager.entry.entry_id, session_id
        )
    except (OSError, ValueError, TypeError) as err:
        manager.log(
            "ERROR",
            "Unable to read growth analysis results",
            component="growth_analysis",
            session_id=session_id,
            error=repr(err),
        )
        connection.send_error(msg["id"], "analysis_read_failed", "Unable to read analysis results")
        return
    requested_version = msg.get("version")
    selected = next((item for item in versions if item.get("analysis_version") == requested_version), None)
    if selected is None:
        completed = [item for item in versions if item.get("status") == "complete"]
        selected = completed[-1] if completed else (versions[-1] if versions else None)
    connection.send_result(
        msg["id"],
        {
            "analysis_version": growth.ANALYSIS_VERSION,
            "selected_version": selected.get("analysis_version") if selected else None,
            "versions": [
                {key: value for key, value in item.items() if key != "frames"}
                for item in versions
            ],
            "analysis": selected,
        },
    )


@websocket_api.websocket_command(
    {"type": "fermentation_timelapse/frame", "entry_id": str, "session_id": str, "filename": str}
)
@websocket_api.async_response
async def ws_frame(hass, connection, msg):
    import base64
    import re
    from pathlib import Path

    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if (
        not isinstance(manager, Manager)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", msg["session_id"])
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}\.jpg", msg["filename"])
    ):
        connection.send_error(msg["id"], "invalid_format", "Invalid entry, session, or filename")
        return
    root = (manager.root / manager.entry.entry_id).resolve()
    candidates = list((root).glob(f"*_{msg['session_id'][:8]}"))
    session = manager.active
    folder = (
        Path(session["path"]).resolve()
        if session and session.get("id") == msg["session_id"]
        else (candidates[0].resolve() if candidates else None)
    )
    if folder is None or not folder.is_relative_to(root):
        connection.send_error(msg["id"], "not_found", "Session not found")
        return
    image_path = (folder / "captures" / msg["filename"]).resolve()
    if not image_path.is_relative_to(folder) or not image_path.is_file():
        connection.send_error(msg["id"], "not_found", "Frame not found")
        return
    content = await hass.async_add_executor_job(image_path.read_bytes)
    connection.send_result(
        msg["id"],
        {"content_type": "image/jpeg", "content": base64.b64encode(content).decode("ascii")},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/logs",
        vol.Required("entry_id"): str,
        vol.Required("page"): int,
        vol.Required("page_size"): int,
        vol.Optional("level"): str,
        vol.Optional("result"): str,
        vol.Optional("session_id"): str,
        vol.Optional("operation_id"): str,
        vol.Optional("component"): str,
        vol.Optional("query"): str,
        vol.Optional("start"): str,
        vol.Optional("end"): str,
    }
)
@websocket_api.async_response
async def ws_logs(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    await manager.async_flush_logs()
    page = max(0, msg["page"])
    size = max(1, min(500, msg["page_size"]))
    try:
        filters = {
            **msg,
            "_start_time": _parse_log_time(msg.get("start")),
            "_end_time": _parse_log_time(msg.get("end")),
        }
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return

    def read_page():
        path = manager.root / "logs" / "integration.jsonl"
        if not _rotated_log_paths(path, newest_first=True):
            return {"records": [], "total": 0}
        total = errors = warnings = 0
        records = []
        try:
            lines = _iter_all_log_lines(path, newest_first=True)
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not _log_matches(row, filters):
                    continue
                if row.get("level") in ("ERROR", "CRITICAL"):
                    errors += 1
                elif row.get("level") == "WARNING":
                    warnings += 1
                if page * size <= total < (page + 1) * size:
                    records.append(row)
                total += 1
        except FileNotFoundError:
            pass
        return {"records": records, "total": total, "errors": errors, "warnings": warnings}

    connection.send_result(msg["id"], await hass.async_add_executor_job(read_page))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/export_logs",
        vol.Required("entry_id"): str,
        vol.Optional("level"): str,
        vol.Optional("result"): str,
        vol.Optional("session_id"): str,
        vol.Optional("operation_id"): str,
        vol.Optional("component"): str,
        vol.Optional("query"): str,
        vol.Optional("start"): str,
        vol.Optional("end"): str,
    }
)
@websocket_api.async_response
async def ws_export_logs(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    await manager.async_flush_logs()
    try:
        filters = {
            **msg,
            "_start_time": _parse_log_time(msg.get("start")),
            "_end_time": _parse_log_time(msg.get("end")),
        }
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    filename = f"logs_{__import__('uuid').uuid4().hex}.jsonl"

    def export():
        source = manager.root / "logs" / "integration.jsonl"
        destination = manager.root / "logs" / filename
        with destination.open("w", encoding="utf-8") as output:
            for line in _iter_all_log_lines(source, newest_first=False):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not _log_matches(row, filters):
                    continue
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
        return destination

    try:
        await hass.async_add_executor_job(export)
    except OSError as err:
        manager.log("ERROR", "Filtered log export failed", error=repr(err))
        connection.send_error(msg["id"], "unknown_error", "Unable to export filtered logs")
        return
    connection.send_result(
        msg["id"],
        {"url": f"/api/fermentation_timelapse/{manager.entry.entry_id}/diagnostics/{filename}"},
    )


@websocket_api.websocket_command(
    {
        "type": "fermentation_timelapse/export_diagnostics",
        "entry_id": str,
        vol.Optional("session_id"): str,
        vol.Optional("include_media", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_export_diagnostics(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    session_id = msg.get("session_id")
    if session_id is not None and not re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
        connection.send_error(msg["id"], "invalid_format", "Invalid session identifier")
        return
    path = await manager.export_diagnostics(session_id, msg["include_media"])
    connection.send_result(
        msg["id"],
        {"url": f"/api/fermentation_timelapse/{manager.entry.entry_id}/diagnostics/{path.name}"},
    )


@websocket_api.websocket_command(
    {"type": "fermentation_timelapse/set_log_level", "entry_id": str, "level": str}
)
@websocket_api.async_response
async def ws_set_log_level(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    level = msg["level"].upper()
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if not isinstance(manager, Manager) or level not in {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    }:
        connection.send_error(msg["id"], "invalid_format", "Invalid fermenter or log level")
        return
    manager.level = level
    manager.diagnostics.logger.setLevel(getattr(logging, level))
    manager.skip_reload_update = True
    hass.config_entries.async_update_entry(
        manager.entry, options={**manager.entry.options, "log_level": level}
    )
    manager.log("INFO", "Logging level changed", new_level=level)
    connection.send_result(msg["id"], {"level": level})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/update_session",
        vol.Required("entry_id"): str,
        vol.Required("session_id"): str,
        vol.Optional("name"): str,
        vol.Optional("notes"): str,
    }
)
@websocket_api.async_response
async def ws_update_session(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if not isinstance(manager, Manager) or not any(k in msg for k in ("name", "notes")):
        connection.send_error(msg["id"], "invalid_format", "Invalid entry or no session fields")
        return
    try:
        session = await manager.update_session(
            msg["session_id"], name=msg.get("name"), notes=msg.get("notes")
        )
    except (ValueError, FileNotFoundError) as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    connection.send_result(msg["id"], {"session": session})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/delete_session",
        vol.Required("entry_id"): str,
        vol.Required("session_id"): str,
    }
)
@websocket_api.async_response
async def ws_delete_session(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    try:
        path = await manager.delete_session(msg["session_id"])
    except (ValueError, FileNotFoundError) as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    connection.send_result(msg["id"], {"deleted": True, "path": path})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/set_setting",
        vol.Required("entry_id"): str,
        vol.Required("key"): str,
        vol.Required("value"): object,
    }
)
@websocket_api.async_response
async def ws_set_setting(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    key, value = msg["key"], msg["value"]
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if (
        not isinstance(manager, Manager)
        or not _valid_setting(key, value)
    ):
        connection.send_error(msg["id"], "invalid_format", "Invalid setting or value")
        return
    await manager.set_setting(key, value)
    manager.skip_reload_update = True
    hass.config_entries.async_update_entry(
        manager.entry, options={**manager.entry.options, key: value}
    )
    connection.send_result(msg["id"], {"key": key, "value": value})


def _valid_setting(key, value):
    if key == "interval":
        return type(value) is int and 10 <= value <= 86400
    if key == "fps":
        return type(value) is int and 1 <= value <= 60
    if key == "video_resolution":
        return isinstance(value, str) and value in ("original", "640x480", "1280x720", "1920x1080")
    if key == "video_quality":
        return type(value) is int and 0 <= value <= 51
    if key == "rotation_degrees":
        return type(value) is int and 0 <= value <= 359
    if key in {"overlay_date", "overlay_elapsed", "overlay_temperature", "overlay_humidity"}:
        return type(value) is bool
    if key == "overlay_position":
        return isinstance(value, str) and value in {"top_left", "top_right", "bottom_left", "bottom_right"}
    if key == "overlay_size":
        return type(value) is int and 12 <= value <= 72
    if key == "overlay_color":
        return isinstance(value, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))
    return False


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/diagnostic_probe",
        vol.Required("entry_id"): str,
        vol.Required("probe"): str,
        vol.Optional("session_id"): str,
    }
)
@websocket_api.async_response
async def ws_diagnostic_probe(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if not isinstance(manager, Manager) or msg["probe"] not in DIAGNOSTIC_PROBES:
        connection.send_error(msg["id"], "invalid_format", "Invalid entry or diagnostic probe")
        return
    result = await manager.diagnostic_probe(msg["probe"], msg.get("session_id"))
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fermentation_timelapse/clear_logs",
        vol.Required("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_clear_logs(hass, connection, msg):
    manager = hass.data[DOMAIN].get(msg["entry_id"])
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator permissions required")
        return
    if not isinstance(manager, Manager):
        connection.send_error(msg["id"], "not_found", "Unknown fermenter")
        return
    deleted = await manager.clear_logs()
    connection.send_result(msg["id"], {"deleted_files": deleted})
