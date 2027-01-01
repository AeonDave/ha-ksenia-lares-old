"""Ksenia Lares < v4.0 Home Assistant integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from homeassistant import config_entries, core
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .base import LaresBase, prevent_command_retry
from .const import DOMAIN
from .coordinator import LaresOutputsCoordinator
from .outputs import pair_shutters

_LOGGER = logging.getLogger(__name__)
TRAVEL_TIME = vol.All(vol.Coerce(float), vol.Range(min=1, max=300))
PANEL_SCHEMA = vol.Schema(
    {
        vol.Optional("technical_outputs", default=[]): [cv.positive_int],
        vol.Optional("shutters", default={}): {
            vol.Match(r"^cover-[0-9]+-[0-9]+$"): {
                vol.Optional("invert", default=False): cv.boolean,
                vol.Inclusive("up_seconds", "travel"): TRAVEL_TIME,
                vol.Inclusive("down_seconds", "travel"): TRAVEL_TIME,
            }
        },
    }
)
CONFIG_SCHEMA = vol.Schema(
    {vol.Optional(DOMAIN, default={}): {str: PANEL_SCHEMA}}, extra=vol.ALLOW_EXTRA
)
PLATFORMS = [
    Platform.LIGHT,
    Platform.COVER,
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


@dataclass
class LaresRuntimeData:
    client: LaresBase
    coordinator: LaresOutputsCoordinator
    device_info: dict[str, Any]
    descriptions: dict[int, str]
    pin: str
    technical: set[int]
    shutters: dict[str, dict[str, Any]]


async def async_setup_entry(
    hass: core.HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    hass.data.setdefault(DOMAIN, {})
    if any(
        e.entry_id != entry.entry_id
        and e.state == config_entries.ConfigEntryState.LOADED
        for e in hass.config_entries.async_entries(DOMAIN)
    ):
        raise ConfigEntryError("Only one Lares panel is supported")
    session = async_create_clientsession(hass, middlewares=(prevent_command_retry,))
    client = LaresBase(entry.data, session)

    device_info = await client.device_info()
    if device_info is None:
        raise ConfigEntryNotReady("Impossible to get Lares device info")
    basis_info = await client.basis_info()
    if basis_info is None or "PINToUse" not in basis_info:
        raise ConfigEntryNotReady("Impossible to get Lares basis info")
    descriptions = await client.outputs_descriptions(device_info)
    if not descriptions:
        raise ConfigEntryNotReady("Impossible to get Lares outputs descriptions")

    settings_by_entry = hass.data[DOMAIN]
    if settings_by_entry and entry.entry_id not in settings_by_entry:
        raise ConfigEntryError("Lares YAML settings reference a different config entry")
    settings = settings_by_entry.get(entry.entry_id, {})
    pairs = {pair.unique_id for pair in pair_shutters(descriptions)}
    if unknown := set(settings.get("shutters", {})) - pairs:
        raise ConfigEntryError(
            f"Unknown or ambiguous Lares shutter pairs: {sorted(unknown)}"
        )

    if entry.unique_id:
        device_info["identifiers"] = {(DOMAIN, entry.unique_id)}

    coordinator = LaresOutputsCoordinator(
        hass, client, device_info, entry, max(descriptions) + 1
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = LaresRuntimeData(
        client=client,
        coordinator=coordinator,
        device_info=device_info,
        descriptions=descriptions,
        pin=basis_info["PINToUse"],
        technical=set(settings.get("technical_outputs", [])),
        shutters=settings.get("shutters", {}),
    )
    entry.async_on_unload(entry.add_update_listener(options_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "Lares setup complete: %s outputs, coordinator items=%s",
        len(descriptions),
        len(coordinator.data or []),
    )
    return True


async def options_update_listener(
    hass: core.HomeAssistant, config_entry: config_entries.ConfigEntry
):
    await hass.config_entries.async_reload(config_entry.entry_id)


async def async_unload_entry(
    hass: core.HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_setup(hass: core.HomeAssistant, config: dict) -> bool:
    hass.data[DOMAIN] = config.get(DOMAIN, {})
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "sync_position",
        entity_domain="cover",
        func="async_sync_position",
        schema={vol.Required("position"): vol.All(int, vol.Range(min=0, max=100))},
    )
    return True
