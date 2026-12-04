"""Atomic metadata writer shared by the standalone growth analyzer."""

from __future__ import annotations

import uuid
from pathlib import Path


def write_metadata(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)
