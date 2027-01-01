"""Run with the deployed HA image and no network, using only fake outputs."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.ha_ksenia_lares import (
    CONFIG_SCHEMA,
    DOMAIN,
    async_setup,
    binary_sensor,
    light,
    sensor,
    switch,
)
from custom_components.ha_ksenia_lares.coordinator import LaresOutputsCoordinator
from custom_components.ha_ksenia_lares.cover import LaresShutter
from custom_components.ha_ksenia_lares.outputs import ShutterPair


async def run():
    hass = HomeAssistant("/tmp")
    cfg = CONFIG_SCHEMA(
        {DOMAIN: {"test": {"shutters": {"cover-37-38": {"invert": False}}}}}
    )
    await async_setup(hass, cfg)
    assert hass.services.has_service(DOMAIN, "sync_position")
    info = {"identifiers": {(DOMAIN, "test")}, "name": "Lares"}
    rows = [SimpleNamespace(status="OFF", remote_control="TRUE") for _ in range(40)]
    co = SimpleNamespace(
        data=rows,
        send=AsyncMock(),
        async_request_refresh=AsyncMock(),
        last_update_success=True,
        hass=hass,
    )
    rt = SimpleNamespace(
        coordinator=co,
        pin="dummy",
        device_info=info,
        descriptions={
            4: "LUCE",
            16: "RONZATORE BAGNO",
            37: "TAPP GIU CAMERA",
            38: "TAPP SU CAMERA",
        },
        technical=set(),
    )
    for module, count in [(binary_sensor, 1), (sensor, 4), (switch, 1), (light, 1)]:
        entities = []
        await module.async_setup_entry(
            hass, SimpleNamespace(runtime_data=rt), entities.extend
        )
        assert len(entities) == count
    for invert, up, down in [(False, 38, 37), (True, 37, 38)]:
        c = LaresShutter(
            co, {"invert": invert}, "dummy", ShutterPair("CAMERA", 38, 37), info
        )
        c.async_write_ha_state = Mock()
        co.send.reset_mock()
        await c.async_sync_position(0)
        assert c.state == "closed" and c.current_cover_position == 0
        co.send.assert_not_awaited()
        await c.async_open_cover()
        co.send.assert_awaited_with("dummy", (up, "255"))
        assert c.state == "open" and c.current_cover_position is None
        assert c.extra_state_attributes["position_source"] == "last_request"
        await c.async_close_cover()
        assert c.state == "closed" and c.current_cover_position is None
        co.send.assert_awaited_with("dummy", (down, "255"))
        await c.async_stop_cover()
        co.send.assert_awaited_with("dummy", (38, "0"), (37, "0"))
        co.send.side_effect = HomeAssistantError("test")
        await c.async_sync_position(50)
        try:
            await c.async_close_cover()
        except HomeAssistantError:
            assert c.state is None
        else:
            raise AssertionError("command error swallowed")
        co.send.side_effect = None
    client = SimpleNamespace(command_output=AsyncMock(side_effect=[False, True]))
    mock = SimpleNamespace(
        _client=client, command_errors=0, async_update_listeners=Mock()
    )
    try:
        await LaresOutputsCoordinator.send(mock, "dummy", (38, "0"), (37, "0"))
    except HomeAssistantError:
        assert client.command_output.await_count == 2 and mock.command_errors == 1
    else:
        raise AssertionError("stop failure swallowed")
    print("HA smoke OK: services, diagnostics, routing, sync, stop and error paths")


asyncio.run(run())
