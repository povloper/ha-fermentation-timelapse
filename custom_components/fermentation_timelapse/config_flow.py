import json
import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import DOMAIN


class FermentationFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            errors = _validate_input(user_input)
            if not errors:
                user_input["name"] = user_input["name"].strip()
                return self.async_create_entry(title=user_input["name"], data=user_input)
        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Required("camera"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="camera")
                ),
                vol.Required("capture_method", default="auto"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["auto", "blink", "blink_plus", "generic", "custom"]
                    )
                ),
                vol.Optional("temperature"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=False)
                ),
                vol.Optional("humidity"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional("battery"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional("wifi"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional("additional_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=True)
                ),
                vol.Optional("light"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["light", "switch"])
                ),
                vol.Required("light_wait", default=2): vol.All(int, vol.Range(min=0, max=120)),
                vol.Optional("custom_action"): str,
                vol.Optional("custom_action_data"): str,
                vol.Required("interval", default=300): vol.All(int, vol.Range(min=10, max=86400)),
                vol.Required("fps", default=10): vol.All(int, vol.Range(min=1, max=60)),
                vol.Required("storage", default="/media/fermentation_timelapse"): str,
                vol.Required("retry_count", default=2): vol.All(int, vol.Range(min=0, max=5)),
                vol.Required("retry_delay", default=10): vol.All(int, vol.Range(min=1, max=300)),
                vol.Required("capture_timeout", default=10): vol.All(int, vol.Range(min=1, max=60)),
                vol.Required("freshness_timeout", default=20): vol.All(int, vol.Range(min=0, max=120)),
                vol.Required("log_max_mb", default=5): vol.All(int, vol.Range(min=1, max=100)),
                vol.Required("log_backups", default=4): vol.All(int, vol.Range(min=1, max=20)),
                vol.Required("log_retention_days", default=30): vol.All(int, vol.Range(min=0, max=365)),
                vol.Required("log_level", default="INFO"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
                    )
                ),
                vol.Required("retention_days", default=0): vol.All(int, vol.Range(min=0)),
                vol.Required("max_storage_mb", default=0): vol.All(int, vol.Range(min=0)),
                vol.Required("min_free_mb", default=100): vol.All(int, vol.Range(min=0)),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return FermentationOptions()


class FermentationOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            # Empty optional selectors must override the original entry values.
            for key in ("temperature", "humidity", "battery", "wifi", "light"):
                user_input.setdefault(key, "")
            user_input.setdefault("additional_sensors", [])
            errors = _validate_input(user_input)
            if errors:
                current = dict(self.config_entry.data) | dict(self.config_entry.options)
                return self.async_show_form(
                    step_id="init", data_schema=_options_schema(current), errors=errors
                )
            return self.async_create_entry(title="", data=user_input)
        current = dict(self.config_entry.data) | dict(self.config_entry.options)
        return self.async_show_form(step_id="init", data_schema=_options_schema(current))


def _options_schema(current):
    schema = vol.Schema(
        {
            vol.Required("name", default=current.get("name", "Fermentadora")): str,
            vol.Required("camera", default=current.get("camera")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="camera")
            ),
            vol.Required(
                "capture_method", default=current.get("capture_method", "auto")
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["auto", "blink", "blink_plus", "generic", "custom"]
                )
            ),
            (
                vol.Optional("temperature", default=current["temperature"])
                if current.get("temperature")
                else vol.Optional("temperature")
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            (
                vol.Optional("humidity", default=current["humidity"])
                if current.get("humidity")
                else vol.Optional("humidity")
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            (
                vol.Optional("battery", default=current["battery"])
                if current.get("battery")
                else vol.Optional("battery")
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            (
                vol.Optional("wifi", default=current["wifi"])
                if current.get("wifi")
                else vol.Optional("wifi")
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            (
                vol.Optional("light", default=current["light"])
                if current.get("light")
                else vol.Optional("light")
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain=["light", "switch"])),
            vol.Optional("additional_sensors", default=current.get("additional_sensors", [])): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", multiple=True)
            ),
            vol.Required("light_wait", default=current.get("light_wait", 2)): vol.All(
                int, vol.Range(min=0, max=120)
            ),
            vol.Optional("custom_action", default=current.get("custom_action", "")): str,
            vol.Optional(
                "custom_action_data", default=current.get("custom_action_data", "{}")
            ): str,
            vol.Required("interval", default=current.get("interval", 300)): vol.All(
                int, vol.Range(min=10, max=86400)
            ),
            vol.Required("fps", default=current.get("fps", 10)): vol.All(
                int, vol.Range(min=1, max=60)
            ),
            vol.Required(
                "storage", default=current.get("storage", "/media/fermentation_timelapse")
            ): str,
            vol.Required("retry_count", default=current.get("retry_count", 2)): vol.All(
                int, vol.Range(min=0, max=5)
            ),
            vol.Required("retry_delay", default=current.get("retry_delay", 10)): vol.All(
                int, vol.Range(min=1, max=300)
            ),
            vol.Required("capture_timeout", default=current.get("capture_timeout", 10)): vol.All(
                int, vol.Range(min=1, max=60)
            ),
            vol.Required("freshness_timeout", default=current.get("freshness_timeout", 20)): vol.All(
                int, vol.Range(min=0, max=120)
            ),
            vol.Required("log_max_mb", default=current.get("log_max_mb", 5)): vol.All(
                int, vol.Range(min=1, max=100)
            ),
            vol.Required("log_backups", default=current.get("log_backups", 4)): vol.All(
                int, vol.Range(min=1, max=20)
            ),
            vol.Required("log_retention_days", default=current.get("log_retention_days", 30)): vol.All(
                int, vol.Range(min=0, max=365)
            ),
            vol.Required("video_resolution", default=current.get("video_resolution", "original")): selector.SelectSelector(
                selector.SelectSelectorConfig(options=["original", "640x480", "1280x720", "1920x1080"])
            ),
            vol.Required("video_quality", default=current.get("video_quality", 23)): vol.All(int, vol.Range(min=0, max=51)),
            vol.Required("overlay_date", default=current.get("overlay_date", False)): bool,
            vol.Required("overlay_elapsed", default=current.get("overlay_elapsed", False)): bool,
            vol.Required("overlay_temperature", default=current.get("overlay_temperature", False)): bool,
            vol.Required("overlay_humidity", default=current.get("overlay_humidity", False)): bool,
            vol.Required("overlay_position", default=current.get("overlay_position", "bottom_left")): selector.SelectSelector(
                selector.SelectSelectorConfig(options=["top_left", "top_right", "bottom_left", "bottom_right"])
            ),
            vol.Required("overlay_size", default=current.get("overlay_size", 24)): vol.All(int, vol.Range(min=12, max=72)),
            vol.Required("overlay_color", default=current.get("overlay_color", "#ffffff")): str,
            vol.Required("rotation_degrees", default=current.get("rotation_degrees", 0)): vol.All(int, vol.Range(min=0, max=359)),
            vol.Required(
                "log_level", default=current.get("log_level", "INFO")
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
                )
            ),
            vol.Required("retention_days", default=current.get("retention_days", 0)): vol.All(
                int, vol.Range(min=0)
            ),
            vol.Required("max_storage_mb", default=current.get("max_storage_mb", 0)): vol.All(
                int, vol.Range(min=0)
            ),
            vol.Required("min_free_mb", default=current.get("min_free_mb", 100)): vol.All(
                int, vol.Range(min=0)
            ),
        }
    )
    return schema


def _validate_input(user_input):
    errors = {}
    if not user_input.get("name", "").strip():
        errors["name"] = "invalid_name"
    if user_input.get("capture_method") == "custom":
        action = user_input.get("custom_action", "").split(".")
        if len(action) != 2 or not all(action):
            errors["custom_action"] = "invalid_action"
        try:
            custom_data = json.loads(user_input.get("custom_action_data") or "{}")
            if not isinstance(custom_data, dict):
                errors["custom_action_data"] = "invalid_action_data"
        except json.JSONDecodeError:
            errors["custom_action_data"] = "invalid_action_data"
    if "video_resolution" in user_input and user_input["video_resolution"] not in (
        "original", "640x480", "1280x720", "1920x1080"
    ):
        errors["video_resolution"] = "invalid_video_settings"
    if "overlay_position" in user_input and user_input["overlay_position"] not in (
        "top_left", "top_right", "bottom_left", "bottom_right"
    ):
        errors["overlay_position"] = "invalid_video_settings"
    if "overlay_color" in user_input and not re.fullmatch(r"#[0-9a-fA-F]{6}", user_input["overlay_color"]):
        errors["overlay_color"] = "invalid_video_settings"
    return errors
