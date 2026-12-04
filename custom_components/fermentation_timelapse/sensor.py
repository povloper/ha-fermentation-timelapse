from datetime import timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.util import dt as dt_util

from .const import DOMAIN

SENSORS = {
    "status": "Status",
    "count": "Frames",
    "last": "Last capture",
    "duration": "Duration",
    "next": "Next capture",
    "temperature": "Temperature",
    "humidity": "Humidity",
    "battery": "Battery",
    "wifi": "Wi-Fi signal",
    "video": "Video generation",
    "video_progress": "Video progress",
    "interval": "Capture interval",
    "fps": "Video FPS",
    "rotation": "Image rotation",
    "capture_method": "Capture method",
    "camera_entity": "Camera entity",
    "storage_path": "Storage path",
}


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SessionSensor(manager, key, name) for key, name in SENSORS.items()])


class SessionSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, manager, key, name):
        self.manager = manager
        self._attr_device_info = manager.device_info
        self.key = key
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_translation_key = key
        if key in ("last", "next"):
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif key == "duration":
            self._attr_device_class = SensorDeviceClass.DURATION
            self._attr_native_unit_of_measurement = "s"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "count":
            self._attr_native_unit_of_measurement = "frames"
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif key == "video_progress":
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "interval":
            self._attr_native_unit_of_measurement = "s"
        elif key == "fps":
            self._attr_native_unit_of_measurement = "fps"
        elif key == "rotation":
            self._attr_native_unit_of_measurement = "°"
        elif key in ("temperature", "humidity", "battery", "wifi"):
            entity_id = manager.cfg.get(key) or manager.detected_sensors.get(key)
            state = manager.hass.states.get(entity_id) if entity_id else None
            if state:
                self._attr_device_class = state.attributes.get("device_class")
                self._attr_native_unit_of_measurement = state.attributes.get("unit_of_measurement")

    @property
    def native_value(self):
        session = self.manager.active
        frames = session.get("frames", []) if session else []
        if self.key == "status":
            return session.get("status", "idle") if session else "idle"
        if self.key == "count":
            return len(frames)
        if self.key == "last":
            return dt_util.parse_datetime(frames[-1]["time"]) if frames else None
        if self.key == "duration":
            if not session:
                return 0
            started = dt_util.parse_datetime(session["started"])
            ended = (
                dt_util.parse_datetime(session["ended"]) if session.get("ended") else dt_util.now()
            )
            return max(0, int((ended - started).total_seconds()))
        if self.key == "next":
            if not session or session.get("status") != "running":
                return None
            if session.get("next_capture_at"):
                return dt_util.parse_datetime(session["next_capture_at"])
            last = (
                dt_util.parse_datetime(frames[-1]["time"])
                if frames
                else dt_util.parse_datetime(session["started"])
            )
            return last + timedelta(seconds=session.get("interval", 300))
        if self.key in ("temperature", "humidity", "battery", "wifi"):
            value = (
                self.manager.hass.states.get(
                    self.manager.cfg.get(self.key) or self.manager.detected_sensors.get(self.key)
                )
                if self.manager.cfg.get(self.key) or self.manager.detected_sensors.get(self.key)
                else None
            )
            if not value or value.state in ("unknown", "unavailable"):
                return None
            try:
                reading = float(value.state)
                return round(reading, 1) if self.key == "temperature" else reading
            except ValueError:
                return value.state
        if self.key == "video":
            video = session.get("video", {}) if session else {}
            return (
                "generated"
                if video.get("validated")
                else video.get("status", "pending")
                if session
                else "idle"
            )
        if self.key == "video_progress":
            video = session.get("video", {}) if session else {}
            if not video:
                return None
            return int(video.get("progress", 100 if video.get("validated") else 0))
        if self.key == "interval":
            return int(self.manager.cfg.get("interval", 300))
        if self.key == "fps":
            return int(self.manager.cfg.get("fps", 10))
        if self.key == "rotation":
            return int(self.manager.cfg.get("rotation_degrees", 0))
        if self.key == "capture_method":
            return self.manager.cfg.get("capture_method", "auto")
        if self.key == "camera_entity":
            return self.manager.cfg.get("camera")
        if self.key == "storage_path":
            return str(self.manager.root)
        return None

    @property
    def extra_state_attributes(self):
        if self.key == "video_progress":
            video = (self.manager.active or {}).get("video", {})
            return {
                "status": video.get("status", "idle"),
                "task_id": video.get("task_id"),
                "validated": video.get("validated", False),
                "error": video.get("error"),
            }
        return None
