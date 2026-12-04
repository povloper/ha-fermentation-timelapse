import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.fermentation_timelapse.const import DOMAIN


@pytest.mark.asyncio
async def test_visual_config_flow_creates_independent_entry(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            "name": "Kitchen dough",
            "camera": "camera.test",
            "capture_method": "generic",
            "additional_sensors": ["sensor.proofing_pressure"],
            "interval": 300,
            "fps": 10,
            "storage": "/tmp/fermentation-flow-test",
            "retry_count": 1,
            "retry_delay": 2,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen dough"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["type"] is FlowResultType.FORM
    updated = await hass.config_entries.options.async_configure(
        options["flow_id"],
        user_input={
            "name": "Kitchen dough",
            "camera": "camera.test",
            "capture_method": "generic",
            "additional_sensors": ["sensor.proofing_pressure", "sensor.room_humidity"],
            "interval": 600,
            "fps": 12,
            "storage": "/tmp/fermentation-flow-test",
            "retry_count": 2,
            "retry_delay": 5,
            "retention_days": 0,
            "max_storage_mb": 0,
            "min_free_mb": 100,
            "light_wait": 2,
        },
    )
    assert updated["type"] is FlowResultType.CREATE_ENTRY
    assert updated["data"]["interval"] == 600
    assert updated["data"]["temperature"] == ""
    assert updated["data"]["additional_sensors"] == [
        "sensor.proofing_pressure",
        "sensor.room_humidity",
    ]
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_custom_action_configuration_reports_field_errors(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            "name": "Test dough",
            "camera": "camera.test",
            "capture_method": "custom",
            "custom_action": "invalid",
            "custom_action_data": "[]",
            "interval": 300,
            "fps": 10,
            "storage": "/tmp/fermentation-flow-validation",
            "retry_count": 1,
            "retry_delay": 2,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["custom_action"] == "invalid_action"
    assert result["errors"]["custom_action_data"] == "invalid_action_data"
