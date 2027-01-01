"""Parse Lares <v4 output XML and pair shutter pulse channels.

Kept free of Home Assistant imports so unit tests can run without HA.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from xml.etree import ElementTree

_SHUTTER_NAME = re.compile(
    r"^TAPP\s+(SU|GIU|GIÙ)\s+(.+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class OutputStatus:
    status: str
    type: str
    value: str
    no_pin: str
    remote_control: str

    @property
    def controllable(self) -> bool:
        return (
            self.remote_control == "TRUE"
            and self.type == "DIGITAL"
            and self.status in {"ON", "OFF"}
        )


@dataclass(frozen=True)
class ShutterPair:
    name: str
    up_id: int
    down_id: int

    @property
    def unique_id(self) -> str:
        lo, hi = sorted((self.up_id, self.down_id))
        return f"cover-{lo}-{hi}"


def parse_outputs_description(xml: bytes) -> dict[int, str]:
    root = ElementTree.fromstring(xml)
    outputs: dict[int, str] = {}
    for index, node in enumerate(root.findall("output")):
        text = (node.text or "").strip()
        if text:
            outputs[index] = text
    return outputs


def parse_outputs_status(xml: bytes) -> list[OutputStatus]:
    root = ElementTree.fromstring(xml)
    statuses: list[OutputStatus] = []
    for node in root.findall("output"):
        statuses.append(
            OutputStatus(
                status=_child_text(node, "status"),
                type=_child_text(node, "type"),
                value=_child_text(node, "value"),
                no_pin=_child_text(node, "noPIN"),
                remote_control=_child_text(node, "remoteControl"),
            )
        )
    return statuses


def pair_shutters(descriptions: dict[int, str]) -> list[ShutterPair]:
    """Pair TAPP SU / TAPP GIU outputs that share the same room name."""
    rooms = defaultdict(list)
    for index, name in descriptions.items():
        parsed = _parse_shutter_name(name)
        if parsed is not None:
            direction, room = parsed
            rooms[room.casefold()].append((direction, room, index))

    pairs = []
    for _, entries in sorted(rooms.items()):
        # Ambiguous labels must never cause channels on different motors to be paired.
        if len(entries) != 2 or entries[0][0] == entries[1][0]:
            continue
        channels = {direction: index for direction, _, index in entries}
        pairs.append(ShutterPair(entries[0][1], channels["SU"], channels["GIU"]))
    return pairs


def _parse_shutter_name(name: str) -> tuple[str, str] | None:
    match = _SHUTTER_NAME.match(name.strip())
    if not match:
        return None
    direction = "SU" if match.group(1).upper() == "SU" else "GIU"
    room = " ".join(match.group(2).split())
    return direction, room


def _child_text(node: ElementTree.Element, tag: str) -> str:
    child = node.find(tag)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def output_kind(name: str) -> str:
    """Never expose a motor winding or a technical relay as a light."""
    label = " ".join(name.upper().split())
    if (
        not label
        or label in {"NOT USED", "NON USATO"}
        or re.match(r"^TAPP(?:$|[ ._/-])", label)
    ):
        return "skip"
    if re.match(r"^(RISC|RONZATORE)(?:$|[ ._/-])", label):
        return "technical"
    return "light"
