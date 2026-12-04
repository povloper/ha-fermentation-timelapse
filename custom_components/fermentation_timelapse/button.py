from homeassistant.components.button import ButtonEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Capture(manager), Regenerate(manager)])


class Capture(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "capture"

    def __init__(self, manager):
        self.manager = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_capture"
        self._attr_device_info = manager.device_info

    async def async_press(self):
        await self.manager.capture()


class Regenerate(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "regenerate"

    def __init__(self, manager):
        self.manager = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_regenerate"
        self._attr_device_info = manager.device_info

    async def async_press(self):
        await self.manager.generate_video()
