"""Lares XML connectivity, independent of individual output availability."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, config_entry, async_add_entities):
    async_add_entities([Connection(config_entry.runtime_data)])


class Connection(CoordinatorEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_has_entity_name = True
    _attr_name = "Connection"
    _attr_unique_id = "diagnostic-connectivity"

    def __init__(self, rt):
        super().__init__(rt.coordinator)
        self._attr_device_info = DeviceInfo(identifiers=rt.device_info["identifiers"])

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return self.coordinator.last_update_success
