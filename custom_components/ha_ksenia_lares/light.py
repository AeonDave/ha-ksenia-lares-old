"""Lights only. Motor channels are controlled by cover entities."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import OUTPUT_CONTROL, OUTPUT_ON
from .coordinator import LaresOutputsCoordinator
from .outputs import OutputStatus, output_kind

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = config_entry.runtime_data
    entities = [
        LaresOutput(
            coordinator=runtime.coordinator,
            pin=runtime.pin,
            name=name,
            idx=str(index),
            device_info=runtime.device_info,
        )
        for index, name in runtime.descriptions.items()
        if output_kind(name) == "light" and index not in runtime.technical
    ]
    _LOGGER.info("Setting up %s Lares light entities", len(entities))
    async_add_entities(entities)


class LaresOutput(CoordinatorEntity[LaresOutputsCoordinator], LightEntity):
    _attr_supported_color_modes = frozenset({ColorMode.ONOFF})
    _attr_color_mode = ColorMode.ONOFF
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: LaresOutputsCoordinator,
        pin: str,
        name: str,
        idx: str,
        device_info: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, context=idx)
        self._pin = pin
        self._idx = idx
        self._attr_name = name
        self._attr_unique_id = idx
        self._attr_device_info = DeviceInfo(
            identifiers=device_info["identifiers"],
            name=device_info["name"],
            manufacturer=device_info.get("manufacturer"),
            model=device_info.get("model"),
            sw_version=device_info.get("sw_version"),
        )
        self._attr_icon = "mdi:lightbulb"

    def _row(self) -> OutputStatus | None:
        try:
            return self.coordinator.data[int(self._idx)]
        except (TypeError, IndexError, KeyError, ValueError):
            return None

    @property
    def is_on(self) -> bool:
        row = self._row()
        return bool(row and row.status == OUTPUT_ON)

    @property
    def available(self) -> bool:
        if not self.coordinator.last_update_success:
            return False
        row = self._row()
        return bool(row and row.remote_control == OUTPUT_CONTROL)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.set_output(self._pin, int(self._idx), True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.set_output(self._pin, int(self._idx), False)
