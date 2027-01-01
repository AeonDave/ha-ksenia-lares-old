"""Exercise the actual integration on HA with a localhost-only XML panel.

Run in an isolated Home Assistant container with --network none and an empty
configuration. Never read or reuse a real config entry.
"""

import asyncio
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest.mock import patch

from aiohttp import ThreadedResolver, web
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.ha_ksenia_lares import CONFIG_SCHEMA, DOMAIN
from custom_components.ha_ksenia_lares.config_flow import (
    CannotConnect,
    InvalidAuth,
    validate_input,
)
from custom_components.ha_ksenia_lares.diagnostics import (
    async_get_config_entry_diagnostics,
)

logging.basicConfig(level=logging.WARNING)
INFO = """<generalInfo><productName>Lares 128IP</productName><info1>Ksenia</info1>
<productHighRevision>1</productHighRevision><productLowRevision>2</productLowRevision>
<productBuildRevision>3</productBuildRevision></generalInfo>"""
BASIS = """<basisInfo><askPIN>FALSE</askPIN><PINToUse>11&amp;33</PINToUse>
<PINTimeout>1</PINTimeout><startFromMap>0</startFromMap></basisInfo>"""


class Panel:
    def __init__(self):
        self.commands = []
        self.fault = None
        self.down = False
        self.outputs = ["OFF"] * 6

    async def route(self, request):
        path = request.path
        if path == "/xml/info/generalInfo.xml":
            if self.fault in (401, 404):
                return web.Response(status=self.fault)
            return web.Response(text=INFO)
        if path == "/xml/info/basisInfo.xml":
            return web.Response(text=BASIS)
        if path == "/xml/outputs/outputsDescription128IP.xml":
            names = [
                "Not Used",
                "LAMP",
                "TAPP SU TEST",
                "TAPP GIU TEST",
                "BUZZ",
                "TAPP SU SOLO",
            ]
            return web.Response(
                text="<outputsDescription>"
                + "".join(f"<output>{s}</output>" for s in names)
                + "</outputsDescription>"
            )
        if path == "/xml/outputs/outputsStatus128IP.xml":
            rows = self.outputs if not self.down else self.outputs[:1]
            return web.Response(
                text="<outputsStatus>"
                + "".join(
                    f"<output><status>{s}</status><type>DIGITAL</type><value>0</value>"
                    "<remoteControl>TRUE</remoteControl></output>"
                    for s in rows
                )
                + "</outputsStatus>"
            )
        if path != "/xml/cmd/cmdOk.xml":
            raise web.HTTPNotFound()
        q = request.query
        assert q["pin"] == "11&33" and q["cmd"] == "setOutput"
        action = int(q["outputId"]), int(q["outputValue"])
        self.commands.append(action)
        fail, self.fault = self.fault, None
        if fail == "lost":
            request.transport.close()
            return web.Response()
        if fail == "encoding":
            return web.Response(body=b'<?xml version="1.0" encoding="broken"?><ok/>')
        if fail == "denied":
            return web.Response(text="<response><error>denied</error></response>")
        if action[0] == 1:
            self.outputs[1] = "ON" if action[1] else "OFF"
        return web.Response(text="<cmd/>")


async def exercise(hass, panel, port):
    # HA installs its schema compatibility module during import.
    import voluptuous as vol

    entry = config_entries.ConfigEntry(
        domain=DOMAIN,
        title="Test",
        version=1,
        minor_version=1,
        entry_id="test",
        unique_id="localhost:1",
        data={
            "host": "127.0.0.1",
            "port": port,
            "username": "dummy",
            "password": "fixture-password",
        },
        options={},
        subentries_data=(),
        source="user",
        discovery_keys=MappingProxyType({}),
    )
    for status, expected in [(401, InvalidAuth), (404, CannotConnect)]:
        panel.fault = status
        try:
            await validate_input(entry.data)
        except expected:
            pass
        else:
            raise AssertionError(f"Unexpected result for {status}")
    panel.fault = None
    assert (await validate_input(entry.data))["title"] == "Lares 128IP"
    try:
        CONFIG_SCHEMA(
            {DOMAIN: {"test": {"shutters": {"cover-2-3": {"up_seconds": 5}}}}}
        )
    except vol.Invalid:
        pass
    else:
        raise AssertionError("Partial calibration accepted")
    await hass.config_entries.async_add(entry)
    await hass.async_block_till_done()
    assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
    co = entry.runtime_data.coordinator
    (light,) = hass.states.async_entity_ids("light")
    (cover,) = hass.states.async_entity_ids("cover")
    assert not hass.states.async_entity_ids("switch")
    reg = er.async_get(hass)
    sensors = [
        eid
        for eid in hass.states.async_entity_ids("sensor")
        if reg.async_get(eid) and reg.async_get(eid).config_entry_id == entry.entry_id
    ]
    assert len(sensors) == 4, sensors
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["entry_id"] == entry.entry_id
    assert all(
        secret not in json.dumps(diag)
        for secret in ("11&33", "fixture-password", "127.0.0.1")
    )

    async def invoke(action, target=cover, **kw):
        domain, name = action.split(".")
        await hass.services.async_call(
            domain, name, {"entity_id": target, **kw}, blocking=True
        )

    async def fails(action, target=cover):
        try:
            await invoke(action, target)
        except HomeAssistantError:
            return
        raise AssertionError(f"Expected failure for {action}")

    await invoke(f"{DOMAIN}.sync_position", position=0)
    assert not panel.commands and hass.states.get(cover).state == "closed"
    await invoke("light.turn_on", light)
    assert panel.commands == [(1, 255)] and hass.states.get(light).state == "on"
    await invoke("cover.open_cover")
    assert panel.commands[-1] == (3, 255)
    await fails("cover.close_cover")
    assert len(panel.commands) == 2
    panel.fault = "encoding"
    await fails("cover.stop_cover")
    assert panel.commands[-2:] == [(2, 0), (3, 0)] and co.command_errors == 1
    await co.async_refresh()
    panel.fault = "lost"
    count = len(panel.commands)
    await fails("light.turn_off", light)
    assert len(panel.commands) == count + 1 and co.command_errors == 2
    panel.fault = "denied"
    await fails("light.turn_off", light)
    assert co.command_errors == 3
    panel.outputs[3] = "ON"
    await co.async_refresh()
    count = len(panel.commands)
    await fails("cover.close_cover")
    assert len(panel.commands) == count
    panel.outputs[3] = "OFF"
    await co.async_refresh()
    await invoke(f"{DOMAIN}.sync_position", position=50)
    await invoke("cover.close_cover")
    assert panel.commands[-1] == (2, 255)
    await asyncio.sleep(1.2)
    assert hass.states.get(cover).state == "closed"
    panel.down = True
    await co.async_refresh()
    assert not co.last_update_success and co.errors == 1
    assert hass.states.get(cover).state == "unavailable"
    panel.down = False
    await co.async_refresh()
    assert co.last_update_success and hass.states.get(cover).state == "unknown"
    await invoke(f"{DOMAIN}.sync_position", position=0)
    count = len(panel.commands)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(panel.commands) == count and hass.states.get(cover).state == "closed"
    assert await hass.config_entries.async_unload(entry.entry_id)
    print(
        "PASS HA: XML, routing, interlock, diagnostics, stop, lost response, recovery, reload"
    )


async def main():
    panel = Panel()
    app = web.Application()
    app.router.add_get("/{path:.*}", panel.route)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    with TemporaryDirectory() as tmp:
        (Path(tmp) / "custom_components").symlink_to(
            Path(__file__).resolve().parents[1] / "custom_components",
            target_is_directory=True,
        )
        hass = core.HomeAssistant(tmp)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        cfg = {
            "homeassistant": {
                "time_zone": "UTC",
                "latitude": 0,
                "longitude": 0,
                "elevation": 0,
                "unit_system": "metric",
                "country": "IT",
            },
            DOMAIN: {
                "test": {
                    "technical_outputs": [4],
                    "shutters": {
                        "cover-2-3": {
                            "invert": True,
                            "up_seconds": 2,
                            "down_seconds": 2,
                        }
                    },
                }
            },
        }
        try:
            assert await bootstrap.async_from_config_dict(cfg, hass)
            await hass.async_start()
            await exercise(hass, panel, runner.addresses[0][1])
        finally:
            await hass.async_stop(force=True)
            await runner.cleanup()


# Docker --network none has loopback only. No multicast or external DNS.
class LoopbackResolver(ThreadedResolver):
    real_close = ThreadedResolver.close


with patch(
    "homeassistant.helpers.aiohttp_client._async_make_resolver",
    side_effect=lambda hass: LoopbackResolver(),
):
    asyncio.run(main())
