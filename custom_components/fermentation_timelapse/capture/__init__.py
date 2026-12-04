"""Capture adapters for native HA cameras and Blink integrations."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field

from homeassistant.components.camera import async_get_image
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)
_LOCKS: dict[str, asyncio.Lock] = {}
_BLINK_ACTION_MIN_INTERVAL = 5.0
_LAST_BLINK_ACTION_AT: float | None = None


@dataclass
class CaptureResult:
    content: bytes
    adapter: str
    attempts: int
    freshness: str
    sha256: str
    attempt_details: list[dict] = field(default_factory=list)
    previous_sha256: str | None = None


class CaptureError(RuntimeError):
    """Capture exception that retains sanitized per-attempt timing details."""

    def __init__(self, message, attempts):
        super().__init__(message)
        self.attempt_details = attempts


class CaptureAdapter:
    def __init__(self, hass, config):
        self.hass = hass
        self.config = config
        self.last_sha256: str | None = None

    async def capture(self, previous_hash=None):
        entity = self.config["camera"]
        method = self.config.get("capture_method", "auto")
        registry_entry = er.async_get(self.hass).async_get(entity)
        platform = registry_entry.platform if registry_entry else ""
        lock_key = (
            "blink_sync_modules"
            if method in ("blink", "blink_plus") or platform in ("blink", "blink_plus")
            else entity
        )
        lock = _LOCKS.setdefault(lock_key, asyncio.Lock())
        async with lock:
            previous_hash = previous_hash or self.last_sha256
            attempts = max(0, min(5, int(self.config.get("retry_count", 2)))) + 1
            last = None
            attempt_details = []
            for attempt in range(1, attempts + 1):
                started = time.monotonic()
                service_domain = None
                service_name = None
                response_seconds = None
                update_wait_seconds = 0.0
                action_spacing_wait_seconds = 0.0
                try:
                    before_state = self.hass.states.get(entity)
                    before_updated = getattr(before_state, "last_updated", None)
                    trigger_sent = False
                    if method == "blink":
                        service_domain = "blink"
                    elif method == "blink_plus":
                        service_domain = "blink_plus"
                    elif method == "auto" and platform in ("blink", "blink_plus"):
                        service_domain = platform
                    reuse_live_stream = bool(
                        service_domain == "blink_plus"
                        and before_state
                        and getattr(before_state, "attributes", {}).get("live_view_state")
                        == "streaming"
                    )
                    if service_domain and not reuse_live_stream:
                        service_name = "trigger_camera"
                        if not self.hass.services.has_service(service_domain, "trigger_camera"):
                            raise RuntimeError(
                                f"Required service {service_domain}.trigger_camera is not loaded"
                            )
                        global _LAST_BLINK_ACTION_AT
                        if _LAST_BLINK_ACTION_AT is not None:
                            action_spacing_wait_seconds = max(
                                0.0,
                                _BLINK_ACTION_MIN_INTERVAL
                                - (time.monotonic() - _LAST_BLINK_ACTION_AT),
                            )
                            if action_spacing_wait_seconds:
                                _LOGGER.debug(
                                    "Waiting %.3f seconds to respect Blink action rate limit",
                                    action_spacing_wait_seconds,
                                )
                                await asyncio.sleep(action_spacing_wait_seconds)
                        service_started = time.monotonic()
                        _LAST_BLINK_ACTION_AT = service_started
                        await asyncio.wait_for(
                            self.hass.services.async_call(
                                service_domain, "trigger_camera", {"entity_id": entity}, blocking=True
                            ),
                            timeout=max(1, int(self.config.get("capture_timeout", 10))),
                        )
                        trigger_sent = True
                        response_seconds = time.monotonic() - service_started
                    elif method == "custom":
                        action = self.config.get("custom_action", "")
                        try:
                            domain, service = action.split(".", 1)
                            service_domain, service_name = domain, service
                            service_data = json.loads(self.config.get("custom_action_data") or "{}")
                            if not isinstance(service_data, dict):
                                raise TypeError("Custom action data must be a JSON object")
                            service_started = time.monotonic()
                            await asyncio.wait_for(
                                self.hass.services.async_call(
                                    domain, service, service_data, blocking=True
                                ),
                                timeout=max(1, int(self.config.get("capture_timeout", 10))),
                            )
                            trigger_sent = True
                            response_seconds = time.monotonic() - service_started
                        except (ValueError, json.JSONDecodeError) as err:
                            raise ValueError(
                                "Custom capture requires domain.service and JSON object data"
                            ) from err
                    poll_timeout = max(
                        0, min(120, int(self.config.get("freshness_timeout", 20)))
                    ) if trigger_sent else 0
                    wait_started = time.monotonic()
                    deadline = wait_started + poll_timeout
                    payload = b""
                    freshness_proven = False
                    state_refreshed = False
                    checks = 0
                    while True:
                        image = await async_get_image(
                            self.hass,
                            entity,
                            timeout=max(1, int(self.config.get("capture_timeout", 10))),
                        )
                        payload = image.content
                        checks += 1
                        if (
                            not payload
                            or not payload.startswith(b"\xff\xd8")
                            or not payload.endswith(b"\xff\xd9")
                        ):
                            raise ValueError("Camera response is not a complete JPEG")
                        digest = hashlib.sha256(payload).hexdigest()
                        after_state = self.hass.states.get(entity)
                        after_updated = getattr(after_state, "last_updated", None)
                        state_refreshed = bool(
                            before_updated
                            and after_updated
                            and after_updated > before_updated
                        )
                        freshness_proven = (
                            (previous_hash is not None and digest != previous_hash)
                            or state_refreshed
                        )
                        if not trigger_sent or freshness_proven or time.monotonic() >= deadline:
                            break
                        await asyncio.sleep(min(1, max(0, deadline - time.monotonic())))
                    update_wait_seconds = time.monotonic() - wait_started
                    if (
                        not payload
                        or not payload.startswith(b"\xff\xd8")
                        or not payload.endswith(b"\xff\xd9")
                    ):
                        raise ValueError("Camera response is not a complete JPEG")
                    freshness = "unverified"
                    if reuse_live_stream:
                        freshness = "existing_live_stream_reused"
                    elif trigger_sent and freshness_proven:
                        freshness = "camera_state_refreshed_content_unchanged" if digest == previous_hash else "content_changed_after_capture_action"
                        if previous_hash is None and state_refreshed:
                            freshness = "camera_state_refreshed_first_frame"
                    elif trigger_sent:
                        freshness = (
                            "same_content_after_capture_timeout"
                            if previous_hash and digest == previous_hash
                            else "freshness_unverified_timeout"
                        )
                    elif previous_hash is None:
                        freshness = "unverified_first_frame"
                    elif digest == previous_hash:
                        freshness = "possibly_unchanged_scene_or_stale_cache"
                        _LOGGER.warning(
                            "Camera returned same JPEG content hash; identical scenes are valid, freshness cannot be proven"
                        )
                    else:
                        freshness = "content_changed_since_previous"
                    attempt_details.append(
                        {
                            "attempt": attempt,
                            "service": "camera.async_get_image (Blink Plus active stream)"
                            if reuse_live_stream
                            else f"{service_domain}.{service_name}"
                            if service_domain
                            else "camera.async_get_image",
                            "response_seconds": response_seconds,
                            "action_spacing_wait_seconds": action_spacing_wait_seconds,
                            "image_update_wait_seconds": update_wait_seconds,
                            "image_checks": checks,
                            "camera_state_refreshed": state_refreshed,
                            "live_stream_reused": reuse_live_stream,
                            "elapsed_seconds": round(time.monotonic() - started, 3),
                            "result": "success",
                            "sha256": digest,
                            "content_matches_previous": (
                                digest == previous_hash if previous_hash else None
                            ),
                            "freshness": freshness,
                        }
                    )
                    adapter_name = service_domain or ("custom" if method == "custom" else "generic")
                    result = CaptureResult(
                        payload,
                        adapter_name,
                        attempt,
                        freshness,
                        digest,
                        attempt_details,
                        previous_hash,
                    )
                    self.last_sha256 = digest
                    return result
                except Exception as err:
                    last = err
                    attempt_details.append(
                        {
                            "attempt": attempt,
                            "service": f"{service_domain}.{service_name}"
                            if service_domain
                            else "camera.async_get_image",
                            "response_seconds": response_seconds,
                            "action_spacing_wait_seconds": action_spacing_wait_seconds,
                            "image_update_wait_seconds": update_wait_seconds,
                            "elapsed_seconds": round(time.monotonic() - started, 3),
                            "result": "error",
                            "error": repr(err),
                        }
                    )
                    if attempt < attempts:
                        await asyncio.sleep(max(1, int(self.config.get("retry_delay", 10))))
            raise CaptureError(
                f"Capture failed after {attempts} attempt(s): {last}", attempt_details
            ) from last
