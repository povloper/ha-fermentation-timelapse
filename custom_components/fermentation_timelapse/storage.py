"""Filesystem operations for durable fermentation sessions."""

from __future__ import annotations

import csv
import json
import shutil
import uuid
from io import BytesIO
from pathlib import Path


def write_metadata(path: Path, payload: str) -> None:
    """Atomically replace a JSON metadata or page file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)


def write_original_frame(path: Path, content: bytes) -> None:
    """Atomically save the original camera JPEG bytes unchanged."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_frame_pages(folder: Path, frames: list[dict]) -> None:
    """Write bounded frame index pages for long sessions."""
    pages = folder / "frame_pages"
    pages.mkdir(parents=True, exist_ok=True)
    for offset in range(0, len(frames), 100):
        payload = json.dumps(
            {"offset": offset, "total": len(frames), "frames": frames[offset : offset + 100]},
            indent=2,
        )
        write_metadata(pages / f"{offset // 100:06d}.json", payload)


def write_sensors_csv(session: dict, config: dict) -> None:
    """Export standard and user-selected sensor values without fabricating data."""
    path = Path(session["path"]) / "sensors.csv"
    temporary = path.with_suffix(".tmp")
    extra_entities = config.get("additional_sensors", [])
    if isinstance(extra_entities, str):
        extra_entities = [extra_entities]
    columns = [
        "frame_id",
        "timestamp",
        "elapsed_seconds",
        "temperature",
        "humidity",
        "battery",
        "wifi",
        *sorted(set(extra_entities)),
    ]
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for frame in session.get("frames", []):
            row = {
                "frame_id": frame["id"],
                "timestamp": frame["time"],
                "elapsed_seconds": frame.get("elapsed_seconds"),
            }
            sensors = frame.get("sensors", {})
            for key in ("temperature", "humidity", "battery", "wifi", *extra_entities):
                sample = sensors.get(key)
                if sample:
                    row[key] = sample["value"]
            writer.writerow(row)
    temporary.replace(path)


def make_thumbnail(source: Path, destination: Path) -> bool:
    """Create a preview image while leaving the source photo untouched."""
    try:
        from PIL import Image

        with Image.open(source) as image:
            image.thumbnail((640, 640))
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            image.save(destination, format="JPEG", quality=82, optimize=True)
        return True
    except (OSError, ValueError):
        try:
            shutil.copyfile(source, destination)
            return True
        except OSError:
            return False


def validate_jpeg(content: bytes) -> list[int]:
    """Decode/verify a JPEG and return its dimensions."""
    from PIL import Image

    with Image.open(BytesIO(content)) as image:
        image.verify()
    with Image.open(BytesIO(content)) as image:
        return list(image.size)


async def resolve_session(hass, root: Path, entry_id: str, active: dict | None, session_id: str, log):
    """Resolve a session identifier beneath its configured fermenter directory."""
    import re

    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Fa-f0-9]{32}", session_id):
        raise ValueError("Invalid session identifier")
    session_root = (root / entry_id).resolve()
    if active and active.get("id") == session_id:
        path = Path(active["path"]).resolve()
        if path.is_relative_to(session_root):
            return path

    def resolve():
        if not session_root.exists():
            return None
        candidates = list(session_root.glob(f"*_{session_id[:8]}/metadata.json"))
        # The fallback keeps previously created/imported sessions accessible.
        if not candidates:
            candidates = list(session_root.glob("*/metadata.json"))
        for metadata in candidates:
            try:
                raw = json.loads(metadata.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                log(
                    "WARNING",
                    "Unreadable metadata while resolving session",
                    path=str(metadata),
                    error=repr(err),
                )
                continue
            if raw.get("id") == session_id:
                folder = metadata.parent.resolve()
                return folder if folder.is_relative_to(session_root) else None
        return None

    return await hass.async_add_executor_job(resolve)
