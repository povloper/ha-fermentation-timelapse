import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web

from custom_components.fermentation_timelapse.const import DOMAIN
from custom_components.fermentation_timelapse.manager import Manager
from custom_components.fermentation_timelapse.media import FRAME_NAME, SESSION_FILES, SESSION_ID


def test_media_path_allowlist_rejects_traversal():
    assert SESSION_ID.fullmatch("0123456789abcdef0123456789abcdef")
    assert FRAME_NAME.fullmatch("000001_20261125_080000.jpg")
    assert not FRAME_NAME.fullmatch("../../metadata.json")
    assert not FRAME_NAME.fullmatch("timelapse.mp4")
    assert "preview.mp4" in SESSION_FILES
    assert "../preview.mp4" not in SESSION_FILES
    assert not SESSION_ID.fullmatch("../outside")


class MediaHass:
    def __init__(self, entry_id, manager):
        self.data = {DOMAIN: {entry_id: manager}}

    async def async_add_executor_job(self, func, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: func(*args, **kwargs))


@pytest.mark.asyncio
async def test_authenticated_media_view_serves_files_and_rejects_symlink_escape(tmp_path: Path):
    from custom_components.fermentation_timelapse.media import SessionMediaView

    entry_id = "entry"
    session_id = "0123456789abcdef0123456789abcdef"
    session_path = tmp_path / entry_id / f"2026-11-25_{session_id[:8]}"
    captures = session_path / "captures"
    captures.mkdir(parents=True)
    (session_path / "metadata.json").write_text(
        json.dumps({"id": session_id, "status": "finished", "frames": []})
    )
    frame = captures / "000001_20261125_080000.jpg"
    frame.write_bytes(b"private frame")
    outside = tmp_path / "secret.txt"
    outside.write_text("outside storage")

    entry = SimpleNamespace(
        entry_id=entry_id,
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(SimpleNamespace(), entry)
    manager.root = tmp_path
    manager.active = None
    hass = MediaHass(entry_id, manager)
    manager.hass = hass
    view = SessionMediaView()
    view.hass = hass

    response = await view.get(
        SimpleNamespace(), entry_id, session_id, frame.name
    )
    assert response.headers["Cache-Control"] == "private, no-store"
    assert SessionMediaView.requires_auth

    escaped = captures / "000002_20261125_080001.jpg"
    escaped.symlink_to(outside)
    with pytest.raises(web.HTTPNotFound):
        await view.get(SimpleNamespace(), entry_id, session_id, escaped.name)
    with pytest.raises(web.HTTPNotFound):
        await view.get(SimpleNamespace(), entry_id, session_id, "../../secret.txt")


@pytest.mark.asyncio
async def test_preview_view_serves_only_ephemeral_memory_image(tmp_path: Path):
    from custom_components.fermentation_timelapse.media import PreviewImageView

    entry_id = "entry"
    entry = SimpleNamespace(entry_id=entry_id, data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)}, options={})
    manager = Manager(SimpleNamespace(), entry)
    manager.preview_image_bytes = b"private preview"
    hass = MediaHass(entry_id, manager)
    view = PreviewImageView()
    view.hass = hass

    response = await view.get(SimpleNamespace(), entry_id)
    assert response.body == b"private preview"
    assert response.content_type == "image/jpeg"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert PreviewImageView.requires_auth
    with pytest.raises(web.HTTPNotFound):
        await view.get(SimpleNamespace(), "unknown")
