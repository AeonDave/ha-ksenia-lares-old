"""Technical relays. Opt in explicitly before using these switches."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import OUTPUT_CONTROL, OUTPUT_ON
from .outputs import output_kind


async def async_setup_entry(hass, config_entry, async_add_entities):
    rt = config_entry.runtime_data
    async_add_entities(
        TechnicalOutput(rt, index, name)
        for index, name in rt.descriptions.items()
        if output_kind(name) != "skip"
        and (index in rt.technical or output_kind(name) == "technical")
    )


class TechnicalOutput(CoordinatorEntity, SwitchEntity):
    _attr_entity_registry_enabled_default = False

    def __init__(self, rt, index, name):
        super().__init__(rt.coordinator)
        self._index = index
        self._pin = rt.pin
        self._attr_name = name
        self._attr_unique_id = f"technical-{index}"
        self._attr_device_info = DeviceInfo(identifiers=rt.device_info["identifiers"])

    @property
    def available(self):
        rows = self.coordinator.data
        return (
            super().available
            and self._index < len(rows)
            and rows[self._index].remote_control == OUTPUT_CONTROL
        )

    @property
    def is_on(self):
        rows = self.coordinator.data or []
        return self._index < len(rows) and rows[self._index].status == OUTPUT_ON

    async def async_turn_on(self, **kwargs):
        await self.coordinator.set_output(self._pin, self._index, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.set_output(self._pin, self._index, False)
