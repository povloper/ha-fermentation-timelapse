from homeassistant.components.switch import SwitchEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([SessionSwitch(hass.data[DOMAIN][entry.entry_id])])


class SessionSwitch(SwitchEntity):
    _attr_has_entity_name = True

    def __init__(self, m):
        self.m = m
        self._attr_device_info = m.device_info
        self._attr_unique_id = f"{m.entry.entry_id}_session"
        self._attr_name = "Timelapse"

    @property
    def is_on(self):
        return bool(self.m.active and self.m.active.get("status") in ("running", "paused"))

    async def async_turn_on(self, **kwargs):
        await self.m.start()

    async def async_turn_off(self, **kwargs):
        await self.m.finish()
