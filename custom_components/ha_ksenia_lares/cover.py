"""Shutter covers built from TAPP SU / TAPP GIU pulse output pairs."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from time import monotonic
from typing import Any

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import OUTPUT_OFF_VALUE, OUTPUT_ON, OUTPUT_ON_VALUE
from .coordinator import LaresOutputsCoordinator
from .motion import Travel
from .outputs import OutputStatus, ShutterPair, pair_shutters

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = config_entry.runtime_data
    pairs = pair_shutters(runtime.descriptions)
    entities = [
        LaresShutter(
            coordinator=runtime.coordinator,
            settings=runtime.shutters.get(pair.unique_id, {}),
            pin=runtime.pin,
            pair=pair,
            device_info=runtime.device_info,
        )
        for pair in pairs
    ]
    _LOGGER.info("Setting up %s Lares shutter covers", len(entities))
    async_add_entities(entities)


class LaresShutter(
    CoordinatorEntity[LaresOutputsCoordinator], CoverEntity, RestoreEntity
):
    _attr_device_class = CoverDeviceClass.SHUTTER
    _attr_supported_features = (
        CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    )
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: LaresOutputsCoordinator,
        settings,
        pin: str,
        pair: ShutterPair,
        device_info: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, context=pair.unique_id)
        self._invert = settings.get("invert", False)
        self._last_request: bool | None = None
        self._travel = Travel(
            settings.get("up_seconds", 0), settings.get("down_seconds", 0)
        )
        self._cancel_tick = None
        self._lock = asyncio.Lock()
        self._sent_at = 0.0
        self._pin = pin
        self._pair = pair
        self._attr_name = pair.name.title()
        self._attr_unique_id = pair.unique_id
        self._attr_icon = "mdi:window-shutter"
        self._attr_device_info = DeviceInfo(
            identifiers=device_info["identifiers"],
            name=device_info["name"],
            manufacturer=device_info.get("manufacturer"),
            model=device_info.get("model"),
            sw_version=device_info.get("sw_version"),
        )

    def _row(self, output_id: int) -> OutputStatus | None:
        try:
            return self.coordinator.data[output_id]
        except (TypeError, IndexError, KeyError):
            return None

    def _both_remote(self) -> bool:
        up = self._row(self._pair.up_id)
        down = self._row(self._pair.down_id)
        return bool(up and down and up.controllable and down.controllable)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and self._both_remote()

    _attr_assumed_state = True

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if (
            previous
            and previous.state in ("open", "closed")
            and self.available
            and not self._active(True)
            and not self._active(False)
            and previous.attributes.get("inverted") == self._invert
        ):
            position = previous.attributes.get("current_position")
            if isinstance(position, (int, float)) and 0 <= position <= 100:
                self._travel.position = position
            elif previous.attributes.get("position_source") == "last_request":
                self._last_request = previous.state == "open"
        self.async_on_remove(self._cancel_timer)

    @property
    def extra_state_attributes(self):
        return {
            "position_source": "estimated"
            if self._travel.position is not None
            else ("last_request" if self._last_request is not None else "unknown"),
            "inverted": self._invert,
            "timed_travel": bool(self._travel.up_seconds and self._travel.down_seconds),
        }

    def _output(self, opening: bool) -> int:
        return self._pair.up_id if opening != self._invert else self._pair.down_id

    def _active(self, opening: bool) -> bool:
        row = self._row(self._output(opening))
        return bool(row and row.status == OUTPUT_ON)

    @property
    def current_cover_position(self) -> int | None:
        return self._travel.percent(monotonic())

    @property
    def is_closed(self) -> bool | None:
        pos = self.current_cover_position
        if pos is None:
            return None if self._last_request is None else not self._last_request
        return pos == 0

    @property
    def is_opening(self) -> bool:
        return self._travel.direction == 1 or self._active(True)

    @property
    def is_closing(self) -> bool:
        return self._travel.direction == -1 or self._active(False)

    @callback
    def _cancel_timer(self):
        if self._cancel_tick:
            self._cancel_tick()
            self._cancel_tick = None

    @callback
    def _tick(self, now):
        self._travel.tick(monotonic())
        if not self._travel.direction:
            self._cancel_timer()
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self):
        if self._lock.locked() or (
            self.coordinator.last_update_success and self._awaiting_poll
        ):
            # A request already in flight before the last command can return stale rows.
            return
        # A wall switch can move the blind without a Home Assistant command.
        if (
            not self.available
            or (
                self._active(True)
                and self._travel.direction != 1
                and self._last_request is not True
            )
            or (
                self._active(False)
                and self._travel.direction != -1
                and self._last_request is not False
            )
        ):
            self._cancel_timer()
            self._travel.invalidate()
            self._last_request = None
        super()._handle_coordinator_update()

    @property
    def _awaiting_poll(self) -> bool:
        return self.coordinator.last_poll_start < self._sent_at

    async def async_sync_position(self, position: int) -> None:
        """Synchronize a known physical position without sending a command."""
        if (
            not self.available
            or self._awaiting_poll
            or self._lock.locked()
            or self.is_opening
            or self.is_closing
        ):
            raise HomeAssistantError("Wait until the shutter has stopped")
        self._last_request = None
        self._travel.position = position
        self.async_write_ha_state()

    async def _command(self, opening: bool | None) -> None:
        # Do not queue new pulses behind a pending command. Stop remains available.
        if opening is not None and (self._lock.locked() or self._awaiting_poll):
            raise HomeAssistantError("Wait for a fresh Lares status or press stop")
        async with self._lock:
            if opening is None:
                commands = [
                    (self._pair.up_id, OUTPUT_OFF_VALUE),
                    (self._pair.down_id, OUTPUT_OFF_VALUE),
                ]
            else:
                if not self.available:
                    raise HomeAssistantError("Shutter is unavailable")
                if self.is_opening or self.is_closing:
                    raise HomeAssistantError(
                        "Stop the shutter before requesting movement"
                    )
                commands = [(self._output(opening), OUTPUT_ON_VALUE)]
            self._cancel_timer()
            self._last_request = None
            try:
                await self.coordinator.send(self._pin, *commands)
            except (HomeAssistantError, asyncio.CancelledError):
                self._travel.invalidate()
                self.async_write_ha_state()
                raise
            finally:
                self._sent_at = monotonic()
            if opening is None:
                self._travel.stop(monotonic())
            else:
                self._travel.start(opening, monotonic())
                if not self._travel.direction:
                    self._last_request = opening
                else:
                    self._cancel_tick = async_track_time_interval(
                        self.hass, self._tick, timedelta(seconds=1)
                    )
            self.async_write_ha_state()
        await asyncio.sleep(0.35)
        await self.coordinator.async_request_refresh()

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self._command(True)

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self._command(False)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        await self._command(None)
