from homeassistant.components.number import NumberEntity, NumberMode

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [Interval(hass.data[DOMAIN][entry.entry_id]), FPS(hass.data[DOMAIN][entry.entry_id])]
    )


class Base(NumberEntity):
    _attr_has_entity_name = True
    _attr_native_min_value = 1
    _attr_native_max_value = 3600
    _attr_mode = NumberMode.BOX

    def __init__(self, m, key, name, mn, mx):
        self.m = m
        self._attr_device_info = m.device_info
        self.key = key
        self._attr_unique_id = f"{m.entry.entry_id}_{key}"
        self._attr_translation_key = key
        if key == "interval":
            self._attr_native_unit_of_measurement = "s"
        elif key == "fps":
            self._attr_native_unit_of_measurement = "fps"
        self._attr_native_min_value = mn
        self._attr_native_max_value = mx

    @property
    def native_value(self):
        return int(self.m.cfg.get(self.key, 300 if self.key == "interval" else 10))

    async def async_set_native_value(self, v):
        await self.m.set_setting(self.key, int(v))
        options = {**self.m.entry.options, self.key: int(v)}
        self.m.skip_reload_update = True
        self.m.hass.config_entries.async_update_entry(self.m.entry, options=options)
        self.async_write_ha_state()


class Interval(Base):
    def __init__(self, m):
        super().__init__(m, "interval", "Capture interval", 10, 86400)


class FPS(Base):
    def __init__(self, m):
        super().__init__(m, "fps", "Video FPS", 1, 60)
