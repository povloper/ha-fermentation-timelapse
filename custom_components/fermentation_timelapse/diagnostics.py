"""Redacted, bounded and persistent diagnostics helpers."""

from __future__ import annotations

import gzip
import json
import logging
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from homeassistant.util import dt as dt_util

SENSITIVE = re.compile(
    r"(?i)(password|passwd|token|secret|authorization|cookie|credential|username|user_name|client[_-]?(?:id|secret)|private[_-]?key|api[_-]?key)"
)
VALUE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*")
SECRET_TEXT = re.compile(
    r"(?i)([\"']?(?:password|passwd|token|secret|authorization|cookie|username|user_name|client[_-]?(?:id|secret)|private[_-]?key|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)([^\"'\s,;}&]+)"
)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if SENSITIVE.search(str(k)) else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return SECRET_TEXT.sub(r"\1[REDACTED]", VALUE.sub(r"\1[REDACTED]", value))
    return value


class DiagnosticLogger:
    def __init__(
        self,
        root: Path,
        entry_id: str,
        *,
        max_bytes: int = 5_000_000,
        backups: int = 4,
        retention_days: int = 30,
    ):
        self.root = root
        self.entry_id = entry_id
        self.max_bytes = max_bytes
        self.backups = backups
        self.retention_days = retention_days
        # Keep runtime level changes scoped to one fermenter while allowing
        # records to propagate to Home Assistant's integration logger.
        self.logger = logging.getLogger(
            f"custom_components.fermentation_timelapse.{entry_id}"
        )

    def emit(self, level: str, message: str, **fields: Any) -> dict:
        message = redact(message)
        event = {
            "timestamp": dt_util.now().isoformat(timespec="milliseconds"),
            "level": level.upper(),
            "component": fields.pop("component", "integration"),
            "fermenter_id": self.entry_id,
            "session_id": fields.pop("session_id", None),
            "operation_id": fields.pop("operation_id", uuid.uuid4().hex),
            "message": message,
            "duration_ms": fields.pop("duration_ms", None),
            "result": fields.pop("result", None),
            "details": redact(fields),
        }
        directory = self.root / "logs"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            self._prune(directory)
            self._rotate(directory / "integration.jsonl")
            with (directory / "integration.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            self._rotate(directory / "integration.log")
            with (directory / "integration.log").open("a", encoding="utf-8") as stream:
                stream.write(
                    f"{event['timestamp']} {event['level']} [{event['operation_id']}] {message} {json.dumps(event['details'], default=str)}\n"
                )
            if event["level"] in ("ERROR", "CRITICAL"):
                self._append(directory / "errors.log", f"{event['timestamp']} {event['level']} [{event['operation_id']}] {message}\n")
        except OSError:
            self.logger.exception("Unable to persist Fermentation Timelapse diagnostics")
        session_path = fields.get("session_path")
        if session_path:
            try:
                session_logs = Path(session_path) / "logs"
                session_logs.mkdir(parents=True, exist_ok=True)
                self._prune(session_logs)
                for filename, record in (
                    ("session.jsonl", json.dumps(event, ensure_ascii=False, default=str) + "\n"),
                    (
                        "session.log",
                        f"{event['timestamp']} {event['level']} [{event['operation_id']}] {message}\n",
                    ),
                ):
                    log_path = session_logs / filename
                    self._rotate(log_path)
                    with log_path.open("a", encoding="utf-8") as stream:
                        stream.write(record)
                component_log = {
                    "capture": "captures.log",
                    "video": "video.log",
                }.get(event["component"])
                if component_log:
                    self._append(session_logs / component_log, f"{event['timestamp']} {event['level']} [{event['operation_id']}] {message} {json.dumps(event['details'], default=str)}\n")
                if event["level"] in ("ERROR", "CRITICAL"):
                    self._append(session_logs / "errors.log", f"{event['timestamp']} {event['level']} [{event['operation_id']}] {message}\n")
            except OSError:
                self.logger.exception("Unable to persist session diagnostics")
        self.logger.log(
            getattr(logging, event["level"], logging.INFO),
            "%s",
            message,
            extra={"fermentation_timelapse": event},
        )
        return event

    def _append(self, path: Path, record: str) -> None:
        self._rotate(path)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(record)

    def _prune(self, directory: Path) -> None:
        if not self.retention_days:
            return
        cutoff = dt_util.now().timestamp() - self.retention_days * 86400
        for path in directory.iterdir():
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                self.logger.exception("Unable to prune expired diagnostic log %s", path)

    def _rotate(self, path: Path) -> None:
        if not path.exists() or path.stat().st_size < self.max_bytes:
            return
        oldest = path.with_name(path.name + f".{self.backups}.gz")
        oldest.unlink(missing_ok=True)
        for i in range(self.backups - 1, 0, -1):
            src = path.with_name(path.name + f".{i}.gz")
            dst = path.with_name(path.name + f".{i + 1}.gz")
            if src.exists():
                src.replace(dst)
        with path.open("rb") as src, gzip.open(path.with_name(path.name + ".1.gz"), "wb") as dst:
            shutil.copyfileobj(src, dst)
        path.write_text("", encoding="utf-8")
