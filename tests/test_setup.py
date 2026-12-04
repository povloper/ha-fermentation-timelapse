import json
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.http import HomeAssistantHTTP
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.fermentation_timelapse import (
    DIAGNOSTIC_PROBES,
    _valid_setting,
    async_reload_entry,
    async_setup,
    async_unload_entry,
)
from custom_components.fermentation_timelapse.const import DOMAIN
from custom_components.fermentation_timelapse.manager import Manager
from custom_components.fermentation_timelapse.media import (
    DiagnosticDownloadView,
    SessionMediaView,
)
from custom_components.fermentation_timelapse.sensor import SessionSensor


@pytest.mark.asyncio
async def test_setup_registers_authenticated_media_view(hass):
    assert await async_setup(hass, {})
    assert hass.data["fermentation_timelapse"] == {}
    assert SessionMediaView.requires_auth
    assert DiagnosticDownloadView.requires_auth
    assert {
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
    } == DIAGNOSTIC_PROBES


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("interval", 300, True),
        ("fps", 0, False),
        ("video_resolution", "1920x1080", True),
        ("rotation_degrees", 90, True),
        ("rotation_degrees", 360, False),
        ("rotation_degrees", True, False),
        ("video_resolution", [], False),
        ("overlay_position", {"bad": "input"}, False),
        ("overlay_position", "top_left", True),
        ("overlay_date", True, True),
        ("overlay_date", 1, False),
        ("overlay_color", "#aa00ff", True),
        ("overlay_color", "red", False),
    ],
)
def test_setting_validation_rejects_malformed_websocket_values(key, value, expected):
    assert _valid_setting(key, value) is expected


@pytest.mark.asyncio
async def test_config_entry_load_registers_panel_platforms_and_unloads_cleanly(
    hass, tmp_path, monkeypatch
):
    registered_views = []
    original_register_view = HomeAssistantHTTP.register_view

    def register_view(http, view):
        registered_views.append(getattr(view, "__name__", type(view).__name__))
        return original_register_view(http, view)

    monkeypatch.setattr(HomeAssistantHTTP, "register_view", register_view)
    hass.states.async_set("camera.test", "idle")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dough",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert {
        "DiagnosticDownloadView",
        "PreviewImageView",
        "SessionMediaView",
    }.issubset(registered_views)
    assert entry.state is ConfigEntryState.LOADED
    assert "fermentation-timelapse" in hass.data[DATA_PANELS]
    assert hass.services.has_service(DOMAIN, "start")
    assert hass.services.has_service(DOMAIN, "preview_capture")
    registry = er.async_get(hass)
    entity_ids = [
        entity.entity_id for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
    ]
    assert any(entity_id.startswith("sensor.") for entity_id in entity_ids)
    assert not any(entity_id.startswith(("switch.", "number.", "button.")) for entity_id in entity_ids)
    entity_entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert len({entity.device_id for entity in entity_entries}) == 1
    assert entity_entries[0].device_id is not None
    manager = hass.data[DOMAIN][entry.entry_id]
    await manager.async_flush_logs()
    startup_events = [
        json.loads(line)
        for line in (tmp_path / "logs" / "integration.jsonl").read_text().splitlines()
    ]
    detection = next(
        event
        for event in startup_events
        if event["message"] == "Capture integration and entity selection detected"
    )
    assert "camera_platform" in detection["details"]
    assert detection["details"]["configured_entities"]["camera"] == "camera.test"
    runtime = next(event for event in startup_events if event["message"] == "Runtime diagnostic summary")
    assert "dependencies" in runtime["details"]
    manager.camera_platform = "blink"
    assert manager.as_dict()["live_supported"] is False
    manager.camera_platform = "blink_plus"
    assert manager.as_dict()["live_supported"] is True
    manager.active = {
        "status": "finished",
        "frames": [],
        "video": {"status": "generating", "progress": 43, "task_id": "task-1"},
    }
    progress = SessionSensor(manager, "video_progress", "Video progress")
    assert progress.native_value == 43
    assert progress.extra_state_attributes["task_id"] == "task-1"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert "fermentation-timelapse" not in hass.data[DATA_PANELS]
    assert not hass.services.has_service(DOMAIN, "start")


@pytest.mark.asyncio
async def test_failed_platform_unload_keeps_manager_running(hass, tmp_path, monkeypatch):
    hass.states.async_set("camera.test", "idle")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dough",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    manager = hass.data[DOMAIN][entry.entry_id]
    stop = AsyncMock(wraps=manager.async_stop)
    monkeypatch.setattr(manager, "async_stop", stop)
    monkeypatch.setattr(
        hass.config_entries, "async_unload_platforms", AsyncMock(return_value=False)
    )

    assert await async_unload_entry(hass, entry) is False
    assert hass.data[DOMAIN][entry.entry_id] is manager
    stop.assert_not_awaited()
    assert hass.services.has_service(DOMAIN, "start")
    monkeypatch.undo()
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_reload_logs_safe_configuration_diff_before_reloading():
    class FakeManager(Manager):
        def __init__(self):
            self.cfg = {"interval": 300, "custom_action_data": '{"token":"old"}'}
            self.skip_reload_update = False
            self.records = []

        def log(self, level, message, **fields):
            self.records.append((level, message, fields))

        async def async_flush_logs(self):
            return None

    class FakeConfigEntries:
        def __init__(self):
            self.reloaded = []

        async def async_reload(self, entry_id):
            self.reloaded.append(entry_id)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dough",
        data={"interval": 600, "custom_action_data": '{"token":"new"}'},
        options={},
    )
    manager = FakeManager()
    hass = type("FakeHass", (), {})()
    hass.data = {DOMAIN: {entry.entry_id: manager}}
    hass.config_entries = FakeConfigEntries()

    await async_reload_entry(hass, entry)

    assert hass.config_entries.reloaded == [entry.entry_id]
    level, message, fields = manager.records[0]
    assert (level, message) == ("INFO", "Configuration updated")
    assert fields["changes"]["interval"] == {"previous": 300, "new": 600}
    assert "custom_action_data" not in fields["changes"]
