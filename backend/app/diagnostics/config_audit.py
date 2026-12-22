"""What the saved running-config says about loop protection and trunks.

Only reads text that is already collected every day, so it costs the switch
nothing. Cisco, OS6 and OS10 share these commands, with small differences."""

import re
from typing import Any, Iterable, Optional

from app.collectors.parsers import normalize_port_name

VENDORS = {"cisco_ios", "dell_os6", "dell_os10"}
ALL_VLANS = frozenset(range(1, 4095))
_EDGE = re.compile(r"spanning-tree (portfast(?! (disable|trunk$))|port type edge)")
_GUARD = re.compile(r"spanning-tree (bpduguard enable|bpdu-?protection|bpduguard$)")
_FILTER = re.compile(r"spanning-tree (portfast )?bpdufilter( enable)?$")


def split_config(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """(global lines, lines of each interface). OS6 does not indent and closes
    a block with `exit`; the others indent and separate with `!`."""
    lines: list[str] = []
    interfaces: dict[str, list[str]] = {}
    block: Optional[list[str]] = None
    indented = False
    for raw in text.splitlines():
        line = raw.strip()
        if m := re.match(r"^interface\s+(?!range\b)(.+)$", raw.rstrip(), re.IGNORECASE):
            block = interfaces.setdefault(normalize_port_name(m.group(1).strip('" ')), [])
            indented = False
        elif not line or line.startswith("!") or line.lower() == "exit":
            block = None
        elif block is not None and (raw[0].isspace() or not indented):
            indented = indented or raw[0].isspace()
            block.append(line.lower())
        else:
            block = None
            lines.append(line.lower())
    return lines, interfaces


def parse_vlan_list(text: Optional[str]) -> Optional[frozenset[int]]:
    """'(1),10,20-30' or 'all' -> VLAN ids; None when it is not a list."""
    if not text:
        return None
    text = re.sub(r"[()\s]", "", text.lower())
    if text == "all":
        return ALL_VLANS
    if text == "none":
        return frozenset()
    if not re.fullmatch(r"\d+(-\d+)?(,\d+(-\d+)?)*", text):
        return None
    out: set[int] = set()
    for part in text.split(","):
        first, _, last = part.partition("-")
        out.update(range(int(first), min(int(last or first), 4094) + 1))
    return frozenset(out)


def trunk_vlans(block: Iterable[str]) -> tuple[Optional[int], Optional[frozenset[int]]]:
    """(native VLAN, allowed VLANs) written in an interface, None when absent."""
    native, allowed = None, None
    for line in block:
        if m := re.fullmatch(r"switchport trunk native vlan (\d+)", line):
            native = int(m.group(1))
        if (m := re.fullmatch(r"switchport trunk allowed vlan (add )?([\d,\- ]+|all|none)", line)) and (ids := parse_vlan_list(m.group(2))) is not None:
            allowed = (allowed or frozenset()) | ids if m.group(1) else ids
    return native, allowed


def audit(text: str, access_ports: Iterable[str]) -> dict[str, Any]:
    lines, interfaces = split_config(text)
    has = lambda pattern: any(re.match(pattern, x) for x in lines)  # noqa: E731
    edge_default = has(r"spanning-tree portfast( edge)? default") and not has(r"no spanning-tree portfast default")
    guard_default = has(r"spanning-tree (portfast (edge )?bpduguard default|bpdu-protection)")
    filter_default = has(r"spanning-tree portfast (edge )?bpdufilter default")
    result: dict[str, Any] = {
        "readable": bool(interfaces),
        "stp_off": has(r"no spanning-tree$|spanning-tree disable$"),
        "vlans_off": [m.group(1) for x in lines if (m := re.fullmatch(r"no spanning-tree vlan ([\d,\-]+)", x))],
        "dhcp_snooping": has(r"ip dhcp snooping"),
        "storm_control": any(x.startswith("storm-control") for b in interfaces.values() for x in b) or has(r"storm-control"),
        "access_ports": 0, "no_edge": [], "no_guard": [], "filter": [], "port_stp_off": [],
    }
    for name in access_ports:
        block = interfaces.get(normalize_port_name(name), [])
        result["access_ports"] += 1
        if not edge_default and not any(_EDGE.match(x) for x in block):
            result["no_edge"].append(name)
        if not guard_default and not any(_GUARD.match(x) for x in block):
            result["no_guard"].append(name)
        if any(_FILTER.match(x) for x in block) or filter_default:
            result["filter"].append(name)
        if any(re.fullmatch(r"spanning-tree disable|no spanning-tree", x) for x in block):
            result["port_stp_off"].append(name)
    return result
