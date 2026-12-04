import hashlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from custom_components.fermentation_timelapse.capture import CaptureAdapter


@pytest.fixture(autouse=True)
def reset_blink_action_cooldown(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    monkeypatch.setattr(capture_module, "_LAST_BLINK_ACTION_AT", None)


class Services:
    def __init__(self, enabled):
        self.enabled = enabled
        self.calls = []

    def has_service(self, domain, service):
        return (domain, service) in self.enabled

    async def async_call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, data, blocking))


class FakeHass:
    def __init__(self, services):
        self.services = services
        self.states = SimpleNamespace(get=lambda _entity: None)


class CameraRegistry:
    def __init__(self, platform):
        self.platform = platform

    def async_get(self, entity_id):
        return SimpleNamespace(platform=self.platform)


@pytest.mark.asyncio
async def test_generic_capture_does_not_trigger_blink(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    services = Services({("blink", "trigger_camera"), ("blink_plus", "trigger_camera")})
    hass = FakeHass(services)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("generic"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8fresh\xff\xd9"),
    )
    result = await CaptureAdapter(
        hass, {"camera": "camera.generic", "capture_method": "auto"}
    ).capture()
    assert result.content == b"\xff\xd8fresh\xff\xd9"
    assert services.calls == []


@pytest.mark.asyncio
async def test_official_blink_requests_fresh_image(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    services = Services({("blink", "trigger_camera")})
    hass = FakeHass(services)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8new\xff\xd9"),
    )

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(capture_module.asyncio, "sleep", no_wait)
    result = await CaptureAdapter(
        hass,
        {"camera": "camera.blink", "capture_method": "auto", "retry_delay": 0, "freshness_timeout": 0},
    ).capture()
    assert result.freshness == "freshness_unverified_timeout"
    assert result.attempt_details[0]["image_checks"] == 1
    assert services.calls[0][:3] == ("blink", "trigger_camera", {"entity_id": "camera.blink"})


@pytest.mark.asyncio
async def test_blink_action_observes_five_second_minimum_spacing(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    services = Services({("blink", "trigger_camera")})
    hass = FakeHass(services)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8new\xff\xd9"),
    )
    monkeypatch.setattr(
        capture_module, "_LAST_BLINK_ACTION_AT", capture_module.time.monotonic() - 2
    )
    waits = []

    async def record_wait(seconds):
        waits.append(seconds)

    monkeypatch.setattr(capture_module.asyncio, "sleep", record_wait)
    result = await CaptureAdapter(
        hass,
        {"camera": "camera.blink", "capture_method": "auto", "freshness_timeout": 0},
    ).capture()

    assert result.content == b"\xff\xd8new\xff\xd9"
    assert waits == pytest.approx([3], abs=0.1)
    assert result.attempt_details[0]["action_spacing_wait_seconds"] == pytest.approx(3, abs=0.1)


@pytest.mark.asyncio
async def test_blink_same_scene_uses_entity_refresh_to_establish_freshness(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    state = SimpleNamespace(last_updated=datetime.now(UTC))
    services = Services({("blink", "trigger_camera")})
    hass = FakeHass(services)
    hass.states = SimpleNamespace(get=lambda _entity: state)
    services.async_call = _refresh_state(state)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8same-scene\xff\xd9"),
    )
    result = await CaptureAdapter(
        hass,
        {"camera": "camera.blink", "capture_method": "auto", "freshness_timeout": 3},
    ).capture(hashlib.sha256(b"\xff\xd8same-scene\xff\xd9").hexdigest())
    assert result.freshness == "camera_state_refreshed_content_unchanged"
    assert result.attempt_details[0]["camera_state_refreshed"] is True


@pytest.mark.asyncio
async def test_blink_first_image_requires_entity_refresh_or_prior_hash(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    services = Services({("blink", "trigger_camera")})
    hass = FakeHass(services)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8first\xff\xd9"),
    )
    monkeypatch.setattr(capture_module.asyncio, "sleep", lambda _seconds: _no_wait())
    result = await CaptureAdapter(
        hass,
        {"camera": "camera.blink", "capture_method": "auto", "freshness_timeout": 0},
    ).capture()
    assert result.freshness == "freshness_unverified_timeout"


@pytest.mark.asyncio
async def test_blink_same_image_as_previous_capture_is_explicitly_unverified(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    content = b"\xff\xd8cached-image\xff\xd9"
    services = Services({("blink", "trigger_camera")})
    hass = FakeHass(services)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(content),
    )
    monkeypatch.setattr(capture_module.asyncio, "sleep", lambda _seconds: _no_wait())
    adapter = CaptureAdapter(
        hass,
        {"camera": "camera.blink", "capture_method": "auto", "freshness_timeout": 0},
    )
    adapter.last_sha256 = hashlib.sha256(content).hexdigest()

    result = await adapter.capture()

    assert result.previous_sha256 == result.sha256
    assert result.freshness == "same_content_after_capture_timeout"
    assert result.attempt_details[0]["content_matches_previous"] is True


@pytest.mark.asyncio
async def test_blink_plus_reuses_existing_live_stream_without_waking_camera(monkeypatch):
    import custom_components.fermentation_timelapse.capture as capture_module

    state = SimpleNamespace(
        last_updated=datetime.now(UTC),
        attributes={"live_view_state": "streaming"},
    )
    services = Services({("blink_plus", "trigger_camera")})
    hass = FakeHass(services)
    hass.states = SimpleNamespace(get=lambda _entity: state)
    monkeypatch.setattr(capture_module.er, "async_get", lambda _hass: CameraRegistry("blink_plus"))
    monkeypatch.setattr(
        capture_module,
        "async_get_image",
        lambda _hass, _entity, **_kwargs: _image(b"\xff\xd8stream-frame\xff\xd9"),
    )

    result = await CaptureAdapter(
        hass, {"camera": "camera.blink_plus", "capture_method": "auto"}
    ).capture()

    assert result.freshness == "existing_live_stream_reused"
    assert result.attempt_details[0]["live_stream_reused"] is True
    assert services.calls == []


async def _no_wait():
    return None


def _refresh_state(state):
    async def async_call(domain, service, data, blocking=False):
        state.last_updated += timedelta(seconds=1)

    return async_call


def _image(content):
    async def get_image():
        return SimpleNamespace(content=content)

    return get_image()
