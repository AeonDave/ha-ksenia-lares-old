# Ksenia Lares Old 1.2

Home Assistant integration for pre-v4 Lares panels with a local HTTP XML
interface. Tested on Lares 128IP and Home Assistant Container 2026.12.
One panel is supported per HA instance. The integration handles digital
outputs. Alarm zones and partitions are outside its scope.

## Install

Place the directory `custom_components/ha_ksenia_lares` under the Home Assistant
configuration directory, restart HA and add Ksenia Lares Old. Configure the
panel IP, port and local credentials through the integration form. The panel
uses unencrypted HTTP. Keep access within a trusted LAN.

## Output mapping

- Ordinary named outputs appear as on/off lights.
- Matched TAPP SU and TAPP GIU pairs appear as shutter covers. Unpaired TAPP
  channels are excluded. Panel outputs marked NOT_USED are unavailable. Open and close pulse one relay,
  stop attempts to release both, including when the first release fails.
  Multiple up or down outputs for one room are ambiguous and skipped.
  A new movement is rejected while a command is pending, before a fresh poll
  or while motion is reported or estimated. Use stop and wait for an update
  before reversing. This software check cannot replace a hardware interlock.
- RISC. and RONZATORE outputs are switches disabled by default. Add any
  other technical outputs by numeric index in the panel configuration below.
- Diagnostics include connectivity, last successful poll, latency and error
  counts since setup. The status poll interval is 30 seconds. Commands trigger
  a debounced refresh. A command error does not trigger an automatic retry.

## Per-panel settings

Download diagnostics from the integration menu. Use the config entry ID in
`entry.entry_id` and the stable `unique_id` values in `shutter_covers`.
Here is an example for configuration.yaml. Use measured travel times only.
Remove both times to disable timing. Omitted covers use the panel labels.

```yaml
ha_ksenia_lares:
  "YOUR_CONFIG_ENTRY_ID":
    technical_outputs: [42]
    shutters:
      cover-20-21:
        invert: true
        up_seconds: 18.5
        down_seconds: 17
      cover-37-38:
        invert: false
```

Check configuration and restart after changes. Inversion swaps which relay
opens the cover and how active outputs are interpreted. If moving from a
template that swaps open and close, apply the inversion exactly once.

The panel has no position feedback. Without timing the state represents the
last accepted command and no travel percentage is fabricated. A stop without
a known position leaves the state unknown. With calibration, partial travel is
estimated from elapsed time. The timer never sends commands. A detected
external movement or loss of communication can invalidate the estimate.
Short wall-switch pulses between polls can go undetected. Never use these
states as proof of physical closure or a safety interlock.

After visual confirmation, call `ha_ksenia_lares.sync_position` on a stopped
cover with `position` from 0 (closed) to 100 (open). This action changes only
the estimate. HA restores the last stationary estimate after restart.

Example for a visually verified closed shutter. Substitute your own entity ID.

```yaml
action: ha_ksenia_lares.sync_position
target:
  entity_id: cover.example
data:
  position: 0
```

## Upgrade from 1.1

Check existing cards and scripts for direct relay references before upgrading.
Replace raw shutter lights with covers and disable orphaned light entries.
Keep only a single command path for each shutter. Review group and voice
targets. Test one direction at a time with the shutter in sight.

## Tests

Run `python -m pytest -q` for parsing, pairing and motion tests. Run
`PYTHONPATH=. python tests/ha_smoke.py` in the HA Python environment for
entity and service tests. For an isolated HA startup, XML endpoint, lost
reply, recovery and reload test, run `tests/ha_integration.py` in the same
environment. The simulated errors in that test are intentional. Both test
scripts use synthetic data only. Example from the repository root on Linux:

```sh
docker run --rm --network none --entrypoint python -e PYTHONPATH=/work \
  -v "$PWD:/work:ro" -w /work ghcr.io/home-assistant/home-assistant:2026.12.4 \
  tests/ha_integration.py
```
