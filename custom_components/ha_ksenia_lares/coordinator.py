"""Shared poller for Lares digital outputs."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .base import LaresBase
from .const import OUTPUT_OFF_VALUE, OUTPUT_ON_VALUE
from .outputs import OutputStatus

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=30)
DEFAULT_TIMEOUT = 10


class LaresOutputsCoordinator(DataUpdateCoordinator[list[OutputStatus]]):
    """Poll output status XML on a fixed interval."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: LaresBase,
        device_info: dict[str, str],
        config_entry,
        minimum_outputs: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="lares_outputs",
            update_interval=SCAN_INTERVAL,
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=1, immediate=True
            ),
        )
        self.last_success: datetime | None = None
        self.latency_ms: int | None = None
        self.errors = 0
        self.command_errors = 0
        self.last_poll_start = 0.0
        self._minimum_outputs = minimum_outputs
        self._client = client
        self._device_info = device_info

    async def set_output(self, pin: str, index: int, on: bool) -> None:
        rows = self.data or []
        if (
            not self.last_update_success
            or not 0 <= index < len(rows)
            or not rows[index].controllable
        ):
            raise HomeAssistantError(
                f"Output {index} is not available for remote control"
            )
        await self.send(pin, (index, OUTPUT_ON_VALUE if on else OUTPUT_OFF_VALUE))
        await asyncio.sleep(0.35)
        await self.async_request_refresh()

    async def send(self, pin: str, *commands: tuple[int, str]) -> None:
        """Always try both OFF commands on stop, even if the first fails."""
        failed = []
        for output, value in commands:
            try:
                ok = await self._client.command_output(pin, str(output), value)
            except (OSError, ValueError, LookupError):
                ok = False
            if not ok:
                failed.append(output)
                self.command_errors += 1
        if failed:
            self.async_update_listeners()
            raise HomeAssistantError(f"Lares did not confirm outputs {failed}")

    async def _async_update_data(self) -> list[OutputStatus]:
        start = monotonic()
        try:
            async with asyncio.timeout(DEFAULT_TIMEOUT):
                data = await self._client.outputs_status(self._device_info)
        except (TimeoutError, OSError) as err:
            self.errors += 1
            raise UpdateFailed("Lares connection failed") from err
        if not data or len(data) < self._minimum_outputs:
            self.errors += 1
            raise UpdateFailed("Missing or truncated output status from Lares")
        self.last_poll_start = start
        self.last_success = datetime.now(UTC)
        self.latency_ms = round((monotonic() - start) * 1000)
        return data
