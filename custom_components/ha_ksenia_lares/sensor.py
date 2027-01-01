"""Read-only poll and command diagnostics."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, config_entry, async_add_entities):
    rt = config_entry.runtime_data
    async_add_entities(
        [
            Diagnostic(
                rt, "last_success", "Last successful poll", SensorDeviceClass.TIMESTAMP
            ),
            Diagnostic(
                rt,
                "latency_ms",
                "Poll latency",
                SensorDeviceClass.DURATION,
                UnitOfTime.MILLISECONDS,
            ),
            Diagnostic(rt, "errors", "Poll errors since setup"),
            Diagnostic(rt, "command_errors", "Command errors since setup"),
        ]
    )


class Diagnostic(CoordinatorEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True

    def __init__(self, rt, key, name, device_class=None, unit=None):
        super().__init__(rt.coordinator)
        self._key = key
        self._attr_unique_id = f"diagnostic-{key}"
        self._attr_device_info = DeviceInfo(identifiers=rt.device_info["identifiers"])
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        return getattr(self.coordinator, self._key)
