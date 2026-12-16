import re
from typing import Any


_INTERFACE_PREFIX_ALIASES = {
    "gi": "gigabitethernet",
    "gig": "gigabitethernet",
    "ge": "gigabitethernet",
    "fa": "fastethernet",
    "fas": "fastethernet",
    "te": "tengigabitethernet",
    "ten": "tengigabitethernet",
    "tw": "twentyfivegige",
    "twe": "twentyfivegige",
    "fo": "fortygige",
    "hu": "hundredgige",
    "eth": "ethernet",
    "et": "ethernet",
}


def normalize_port_name(name: str) -> str:
    """Normalize interface names to a canonical form so short and long
    forms (e.g. "Gi1/0/1" and "GigabitEthernet1/0/1") compare equal."""
    name = name.strip().lower()
    match = re.match(r"^([a-z]+)\s*(\d.*)$", name)
    if not match:
        return name
    prefix, rest = match.groups()
    canonical_prefix = _INTERFACE_PREFIX_ALIASES.get(prefix, prefix)
    return f"{canonical_prefix}{rest}"


def parse_cisco_interfaces_status(output: str) -> list[dict[str, Any]]:
    """Parse `show interfaces status` output from Cisco IOS/IOS-XE/NX-OS."""
    ports: list[dict[str, Any]] = []
    for line in output.splitlines():
        line_stripped = line.strip()
        if not line_stripped or line_stripped.startswith("Port") or line_stripped.startswith("-"):
            continue
        # Example:
        # Gi1/0/1   Uplink Core   connected   trunk   a-full  a-1000 1000BaseSX
        # Gi1/0/2                 notconnect  10      auto    auto   10/100/1000BaseTX
        match = re.match(
            r"^(?P<port>\S+)\s+(?P<desc>.*?)\s+(?P<status>connected|notconnect|disabled|err-disabled|sfpAbsent|inactive|up|down)\s+(?P<vlan>\S+)\s+(?P<duplex>\S+)\s+(?P<speed>\S+)",
            line_stripped,
        )
        if not match:
            continue

        raw_status = match.group("status").lower()
        if raw_status in ("connected", "up"):
            status = "up"
        elif "err" in raw_status:
            status = "err-disabled"
        else:
            status = "down"

        vlan_val = match.group("vlan").lower()
        port_type = "trunk" if vlan_val == "trunk" else ("routed" if vlan_val == "routed" else "access")
        native_vlan = int(vlan_val) if vlan_val.isdigit() else None

        ports.append({
            "name": match.group("port"),
            "description": match.group("desc").strip() or None,
            "status": status,
            "port_type": port_type,
            "native_vlan": native_vlan,
            "duplex": match.group("duplex"),
            "speed": match.group("speed"),
            "is_uplink": port_type == "trunk",
            "uplink_remote_device": None,
            "uplink_remote_port": None,
        })
    return ports


def parse_cisco_vlans(output: str) -> list[dict[str, Any]]:
    """Parse `show vlan brief` output."""
    vlans: list[dict[str, Any]] = []
    for line in output.splitlines():
        match = re.match(r"^(?P<id>\d+)\s+(?P<name>\S+)\s+(?P<status>active|act/unsup|suspend)\b", line.strip())
        if match:
            vlans.append({
                "vlan_id": int(match.group("id")),
                "name": match.group("name"),
                "status": match.group("status"),
            })
    return vlans


def parse_cisco_mac_table(output: str) -> list[dict[str, Any]]:
    """Parse `show mac address-table` output."""
    entries: list[dict[str, Any]] = []
    mac_regex = re.compile(
        r"^\*?\s*(?P<vlan>\d+|All)\s+(?P<mac>[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}|(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2})\s+(?P<type>\S+)\s+(?:\S+\s+)*?(?P<port>\S+)\s*$"
    )
    for line in output.splitlines():
        match = mac_regex.match(line.strip())
        if not match:
            continue
        port = match.group("port")
        if port.upper() in ("CPU", "DROP", "ROUTER"):
            continue
        vlan_str = match.group("vlan")
        entries.append({
            "vlan_id": int(vlan_str) if vlan_str.isdigit() else None,
            "mac_address": match.group("mac").lower(),
            "entry_type": match.group("type").lower(),
            "port_name": port,
        })
    return entries


def parse_cdp_neighbors_detail(output: str) -> list[dict[str, Any]]:
    """Parse `show cdp neighbors detail` output into a list of neighbor records,
    each carrying the remote platform and capability codes so callers can tell
    a switch uplink apart from an IP phone or a workstation."""
    neighbors: list[dict[str, Any]] = []
    for block in re.split(r"-{5,}", output):
        if "Device ID" not in block:
            continue
        device_match = re.search(r"Device ID:\s*(\S+)", block)
        iface_match = re.search(r"Interface:\s*(\S+),\s*Port ID \(outgoing port\):\s*(.+)", block)
        if not device_match or not iface_match:
            continue
        ip_match = re.search(r"IP address:\s*([\d.]+)", block)
        platform_match = re.search(r"Platform:\s*([^,]+),\s*Capabilities:\s*(.*)", block)
        neighbors.append({
            "local_port": iface_match.group(1),
            "remote_device": device_match.group(1),
            "remote_port": iface_match.group(2).strip(),
            "remote_ip": ip_match.group(1) if ip_match else None,
            "platform": platform_match.group(1).strip() if platform_match else None,
            "capabilities": platform_match.group(2).split() if platform_match else [],
        })
    return neighbors


def parse_lldp_neighbors_detail(output: str) -> list[dict[str, Any]]:
    """Parse `show lldp neighbors detail` output into the same neighbor record shape
    as parse_cdp_neighbors_detail."""
    neighbors: list[dict[str, Any]] = []
    for block in re.split(r"-{5,}", output):
        local_match = re.search(r"Local Intf:\s*(\S+)", block)
        if not local_match:
            continue
        port_match = re.search(r"Port id:\s*(\S+)", block)
        sysname_match = re.search(r"System Name:\s*(\S+)", block)
        ip_match = re.search(r"Management Address(?:es)?:?\s*\n?\s*(?:IP:\s*)?([\d.]+)", block)
        caps_match = re.search(r"System Capabilities Enabled:\s*(.+)", block)
        neighbors.append({
            "local_port": local_match.group(1),
            "remote_device": sysname_match.group(1) if sysname_match else "Desconhecido",
            "remote_port": port_match.group(1) if port_match else "-",
            "remote_ip": ip_match.group(1) if ip_match else None,
            "platform": None,
            "capabilities": [c.strip() for c in caps_match.group(1).split(",")] if caps_match else [],
        })
    return neighbors


def classify_neighbor_capabilities(capabilities: list[str]) -> str:
    """Classify a CDP/LLDP neighbor as 'switch', 'phone', 'host' or 'other' from
    its capability codes (e.g. 'S', 'Switch') or words (e.g. 'Phone')."""
    caps_text = " ".join(capabilities).strip().lower()
    tokens = caps_text.replace(",", " ").split()
    if "switch" in caps_text or "router" in caps_text or "bridge" in caps_text or "s" in tokens or "r" in tokens:
        return "switch"
    if "phone" in caps_text or "telephone" in caps_text or "p" in tokens:
        return "phone"
    if "host" in caps_text or "station" in caps_text or "h" in tokens:
        return "host"
    return "other"


def parse_neighbors(output: str) -> dict[str, dict[str, str]]:
    """Parse `show cdp neighbors` or `show lldp neighbors` to map local_port -> remote info."""
    neighbors: dict[str, dict[str, str]] = {}
    for line in output.splitlines():
        line_s = line.strip()
        if not line_s or line_s.startswith(("Device", "Capability", "Port", "Total", "-")):
            continue
        # Match typical CDP/LLDP table row: DeviceID  LocalIntrfce  Holdtme  Capability  Platform  PortID
        parts = line_s.split()
        if len(parts) >= 4:
            device_id = parts[0]
            # Find interface-like token in parts[1:3]
            local_port = parts[1]
            if len(parts) >= 3 and parts[1] in ("Gig", "Fas", "Ten", "Eth", "Twe", "Fo") and parts[2][0].isdigit():
                local_port = f"{parts[1]}{parts[2]}"
            remote_port = parts[-1]
            if len(parts) >= 2 and parts[-2] in ("Gig", "Fas", "Ten", "Eth", "Twe", "Fo") and parts[-1][0].isdigit():
                remote_port = f"{parts[-2]}{parts[-1]}"
            neighbors[local_port] = {
                "remote_device": device_id,
                "remote_port": remote_port,
            }
    return neighbors
