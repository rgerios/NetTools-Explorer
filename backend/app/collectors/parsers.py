import re
from typing import Any, Optional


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


_MAC_COLON_RE = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")

_DELL_PORT_ROW_RE = re.compile(
    r"^(?P<port>(?:Gi|Te|Fa|Tw|Fo|Hu)\S*)\s+(?P<desc>.*?)\s+"
    r"(?P<duplex>Full|Half|N/A)\s+(?P<speed>\d+|Unknown)\s+"
    r"(?P<neg>Auto|Off)\s+(?P<link>Up|Down)\s+(?P<flow>On|Off)"
    r"(?:\s+(?P<m>A|T)\s+(?P<vlan>.*\S)?)?\s*$"
)
_DELL_PORTCHANNEL_ROW_RE = re.compile(
    r"^(?P<port>Po\d+)\s+(?P<desc>.*?)\s+(?P<link>Up|Down)\s+(?P<m>A|T)\s+(?P<vlan>.*\S)?\s*$"
)


def _build_dell_os6_port(groups: dict[str, Optional[str]]) -> dict[str, Any]:
    link = groups.get("link")
    status = "up" if link == "Up" else "down"
    m_flag = groups.get("m")
    vlan_raw = (groups.get("vlan") or "").strip()
    port_type = "trunk" if m_flag == "T" else "access"

    native_vlan = None
    allowed_vlans = None
    if port_type == "trunk":
        allowed_vlans = vlan_raw or None
        native_match = re.search(r"\((\d+)\)", vlan_raw)
        if native_match:
            native_vlan = int(native_match.group(1))
    elif vlan_raw.isdigit():
        native_vlan = int(vlan_raw)

    duplex = groups.get("duplex")
    duplex = None if duplex in (None, "N/A") else duplex.lower()
    speed = groups.get("speed")
    speed = None if speed in (None, "Unknown") else speed

    return {
        "name": groups["port"],
        "description": (groups.get("desc") or "").strip() or None,
        "status": status,
        "duplex": duplex,
        "speed": speed,
        "port_type": port_type,
        "native_vlan": native_vlan,
        "allowed_vlans": allowed_vlans,
        "is_uplink": port_type == "trunk",
        "uplink_remote_device": None,
        "uplink_remote_port": None,
    }


def parse_dell_os6_interfaces_status(output: str) -> list[dict[str, Any]]:
    """Parse `show interfaces status` from Dell EMC Networking N-Series
    switches (Dell Networking OS6 / classic CLI, e.g. N3000 series),
    including the Port-Channel summary table at the end of the output."""
    ports: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None
    for raw_line in output.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            current = None
            continue

        match = _DELL_PORT_ROW_RE.match(line)
        if match:
            current = _build_dell_os6_port(match.groupdict())
            ports.append(current)
            continue

        match = _DELL_PORTCHANNEL_ROW_RE.match(line)
        if match:
            current = _build_dell_os6_port(match.groupdict())
            ports.append(current)
            continue

        stripped = line.strip()
        if current is not None and current["port_type"] == "trunk" and re.match(r"^[\d,\-()]+$", stripped):
            current["allowed_vlans"] = (current["allowed_vlans"] or "") + stripped
            continue

        current = None
    return ports


def parse_dell_os6_vlans(output: str) -> list[dict[str, Any]]:
    """Parse `show vlan` from a Dell N-Series (OS6) switch."""
    vlans: list[dict[str, Any]] = []
    row_re = re.compile(r"^(?P<id>\d+)\s+(?P<name>\S+)\s+.*?\b(?P<type>Default|Static|Dynamic)\s*$")
    for line in output.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        match = row_re.match(line)
        if match:
            vlans.append({
                "vlan_id": int(match.group("id")),
                "name": match.group("name"),
                "status": match.group("type").lower(),
            })
    return vlans


def _dell_column_spans(separator_line: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"-+", separator_line)]


def parse_dell_lldp_remote_device_summary(output: str) -> list[dict[str, Any]]:
    """Parse `show lldp remote-device all` from a Dell N-Series (OS6) switch.

    Dell's classic CLI has no CDP and no `show lldp neighbors detail`
    equivalent; this summary table is the only neighbor view available, and
    it carries no capability codes. Neighbors are classified as a switch
    when their advertised Port ID looks like an interface name, or as a
    generic host/end-device when it is a MAC address (e.g. an AP, phone or
    camera advertising its own interface MAC as the port ID)."""
    neighbors: list[dict[str, Any]] = []
    spans: Optional[list[tuple[int, int]]] = None

    for raw_line in output.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if re.match(r"^-{3,}(\s+-{2,})+$", stripped):
            spans = _dell_column_spans(line)
            continue
        if not stripped or stripped.startswith(("Local", "Interface", "LLDP")):
            continue
        if spans is None or len(spans) < 4:
            continue

        cols = []
        for i, (start, end) in enumerate(spans):
            end_eff = len(line) if i == len(spans) - 1 else end
            cols.append(line[start:end_eff].strip() if start < len(line) else "")

        local_port = cols[0]
        if not local_port:
            continue
        chassis_id = cols[2]
        port_id = cols[3]
        system_name = cols[4] if len(cols) > 4 else ""
        remote_device = system_name or chassis_id or "Desconhecido"
        is_host = bool(_MAC_COLON_RE.match(port_id))

        neighbors.append({
            "local_port": local_port,
            "remote_device": remote_device,
            "remote_port": port_id or "-",
            "remote_ip": None,
            "platform": None,
            "capabilities": ["H"] if is_host else ["S"],
        })
    return neighbors


_CISCO_CPU_RE = re.compile(r"CPU utilization for five seconds:\s*(\d+)%")


_STP_VLAN_HEADER_RE = re.compile(r"^(?:VLAN0*(\d+)|MST(\d+))\s*$")
_STP_PRIORITY_RE = re.compile(r"Priority\s+(\d+)")
_STP_ADDRESS_RE = re.compile(r"Address\s+([0-9A-Fa-f.:]+)")
_STP_PORT_ROW_RE = re.compile(
    r"^(\S+)\s+(Root|Desg|Altn|Back|Boun|Edge)\s+(FWD|BLK|LRN|LIS|BKN\*?)\s*(\d+)\s+(\d+)\.(\d+)\s+(\S.*)?$"
)

_STP_ROLE_LABELS = {
    "Root": "root",
    "Desg": "designated",
    "Altn": "alternate",
    "Back": "backup",
    "Boun": "boundary",
    "Edge": "edge",
}
_STP_STATE_LABELS = {
    "FWD": "forwarding",
    "BLK": "blocking",
    "LRN": "learning",
    "LIS": "listening",
    "BKN": "broken",
    "BKN*": "broken",
}


def parse_cisco_spanning_tree(output: str) -> list[dict[str, Any]]:
    """Parse `show spanning-tree` (Cisco PVST+/Rapid-PVST), one block per VLAN:
    root bridge id/address, whether this switch is the root, this switch's own
    bridge id, and the role/state of every interface in that instance."""
    instances: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None
    section: Optional[str] = None  # "root" | "bridge" | None, while parsing Priority/Address pairs
    in_table = False

    for line in output.splitlines():
        stripped = line.strip()
        header_match = _STP_VLAN_HEADER_RE.match(stripped)
        if header_match:
            if current:
                instances.append(current)
            vlan_num = header_match.group(1) or header_match.group(2)
            current = {
                "vlan_id": int(vlan_num),
                "mode": None,
                "is_root_bridge": False,
                "root_priority": None,
                "root_address": None,
                "bridge_priority": None,
                "bridge_address": None,
                "root_port": None,
                "ports": [],
            }
            section = None
            in_table = False
            continue

        if current is None:
            continue

        if protocol := re.search(r"enabled protocol (\S+)", stripped):
            current["mode"] = protocol.group(1).lower()
        if stripped.startswith("Root ID"):
            section = "root"
            in_table = False
        elif stripped.startswith("Bridge ID"):
            section = "bridge"
            in_table = False
        elif stripped.startswith("Interface"):
            in_table = True
            section = None
            continue
        elif stripped.startswith("---"):
            continue

        if section == "root":
            prio_match = _STP_PRIORITY_RE.search(stripped)
            if prio_match:
                current["root_priority"] = int(prio_match.group(1))
            addr_match = _STP_ADDRESS_RE.search(stripped)
            if addr_match:
                current["root_address"] = addr_match.group(1)
            if "This bridge is the root" in stripped:
                current["is_root_bridge"] = True
            port_match = re.search(r"^Port\s+\d+\s*\(([^)]+)\)", stripped)
            if port_match:
                current["root_port"] = port_match.group(1)
        elif section == "bridge":
            prio_match = _STP_PRIORITY_RE.search(stripped)
            if prio_match:
                current["bridge_priority"] = int(prio_match.group(1))
            addr_match = _STP_ADDRESS_RE.search(stripped)
            if addr_match:
                current["bridge_address"] = addr_match.group(1)

        if in_table:
            row_match = _STP_PORT_ROW_RE.match(stripped)
            if row_match:
                iface, role, state, cost, prio, _nbr, _type = row_match.groups()
                current["ports"].append(
                    {
                        "interface": iface,
                        "role": _STP_ROLE_LABELS.get(role, role.lower()),
                        "state": _STP_STATE_LABELS.get(state, state.lower()),
                        "cost": int(cost),
                        "priority": int(prio),
                    }
                )

    if current:
        instances.append(current)
    return instances


_STP_WORDS = {
    "fwd": "forwarding", "frw": "forwarding", "forwarding": "forwarding", "blk": "blocking", "blocking": "blocking", "dscr": "blocking", "dsc": "blocking",
    "discarding": "blocking", "lrn": "learning", "learning": "learning", "lis": "listening", "dis": "disabled", "dsbl": "disabled", "disabled": "disabled",
}
_STP_DELL_ROLES = {
    "root": "root", "desg": "designated", "designated": "designated", "altn": "alternate", "altr": "alternate", "alternate": "alternate",
    "bkup": "backup", "back": "backup", "backup": "backup", "mstr": "master", "disb": "disabled", "dsbl": "disabled", "disabled": "disabled",
}
_DELL_PORT_RE = re.compile(r"^(?:(?:Gi|Te|Tw|Fo|Hu|Po|ch|g|xg|e|ethernet|port-channel)\d[\d/:]*|\d+/(?:e|g|xg)\d+)$", re.IGNORECASE)
_STP_CHANGES_RE = re.compile(r"Number of topology changes:?\s+(\d+)(?:\s*,?\s*last change occ?urred:?\s+(?:(\d+)d)?(\d+):(\d+):(\d+))?", re.IGNORECASE)


def _mac(value: str) -> str:
    """One spelling for the address of a bridge, whatever the vendor."""
    digits = re.sub(r"[^0-9a-f]", "", value.lower())
    return ".".join(digits[i:i + 4] for i in range(0, 12, 4)) if len(digits) == 12 else value.lower()


def parse_dell_spanning_tree(output: str) -> list[dict[str, Any]]:
    """`show spanning-tree` of Dell N-Series (OS6), PowerConnect and, not yet
    confirmed on a device, OS10. Without a VLAN header the tree is common to
    every VLAN and is stored as VLAN 0."""
    instances: list[dict[str, Any]] = []
    mode: Optional[str] = None
    current: dict[str, Any] = {}
    section: Optional[str] = None

    def start(vlan: int) -> None:
        nonlocal current, section
        current = {"vlan_id": vlan, "mode": mode, "is_root_bridge": False, "root_priority": None, "root_address": None, "bridge_priority": None, "bridge_address": None, "root_port": None, "ports": {}}
        section = None
        instances.append(current)

    for raw in output.splitlines():
        line = re.sub(r"\x1b?\[[\d;]*m", "", raw).strip()
        if m := re.search(r"\b(?:mode:?|protocol)\s+((?:rapid-)?pvst\+?|rstp|mstp?|stp)\b", line, re.IGNORECASE):
            mode = m.group(1).lower()
            if current:
                current["mode"] = mode
        if m := re.match(r"^#*\s*(?:VLAN|MSTI?)\s*:?\s*0*(\d+)\b", line, re.IGNORECASE):
            start(int(m.group(1)))
            continue
        if re.match(r"^ROOT ID\b", line, re.IGNORECASE):
            if not current or current["root_address"]:
                start(0)
            section = "root"
        elif re.match(r"^BRIDGE ID\b", line, re.IGNORECASE):
            section = "bridge"
        elif re.match(r"^(Interfaces?|Name)\b", line, re.IGNORECASE):
            section = None
        if not current:
            continue
        if section:
            if (m := re.search(r"\bPriority:?\s+(\d+)", line, re.IGNORECASE)) and current[f"{section}_priority"] is None:
                current[f"{section}_priority"] = int(m.group(1))
            if (m := re.search(r"\bAddress:?\s+([0-9a-f]{2,4}(?:[.:-][0-9a-f]{2,4})+)", line, re.IGNORECASE)) and current[f"{section}_address"] is None:
                current[f"{section}_address"] = _mac(m.group(1))
            if section == "root" and (m := re.match(r"^(?:Root\s+)?Port:?\s+(\S+)", line, re.IGNORECASE)):
                current["root_port"] = m.group(1)
        if re.search(r"\b(?:this (?:switch|bridge) is|we are) the root\b", line, re.IGNORECASE):
            current["is_root_bridge"] = True

        words = line.split()
        if words and _DELL_PORT_RE.match(words[0]):
            rest = [w.lower() for w in words[1:]]
            port = current["ports"].setdefault(words[0], {"interface": words[0], "role": "unknown", "state": "unknown", "cost": None, "priority": None})
            # "Enabled/Disabled" right after the name is the setting of the port, not its state.
            rest = rest[1:] if rest and rest[0] in ("enabled", "disabled") else rest
            states = [i for i, w in enumerate(rest) if w in _STP_WORDS]
            if states:
                port["state"] = _STP_WORDS[rest[states[0]]]
                if states[0] and rest[states[0] - 1].isdigit():
                    port["cost"] = int(rest[states[0] - 1])
            role = next((w for i, w in enumerate(rest) if w in _STP_DELL_ROLES and (not states or i != states[0])), None)
            if role:
                port["role"] = _STP_DELL_ROLES[role]
            if number := next((w for w in rest if re.fullmatch(r"\d+\.\d+", w)), None):
                port["priority"] = int(number.split(".")[0])

    found = [i for i in instances if i["root_address"]]
    for i in found:
        i["ports"] = list(i["ports"].values())
        if i["is_root_bridge"] and i["bridge_address"] is None:
            i["bridge_address"], i["bridge_priority"] = i["root_address"], i["root_priority"]
        i["is_root_bridge"] = i["is_root_bridge"] or i["bridge_address"] == i["root_address"]
        i["root_port"] = None if i["is_root_bridge"] else i["root_port"]
    return found


def parse_stp_changes(output: str) -> dict[int, tuple[int, Optional[int]]]:
    """VLAN (0 = the common tree) -> (topology changes, seconds since the last)."""
    out: dict[int, tuple[int, Optional[int]]] = {}
    vlan = 0
    for line in output.splitlines():
        if m := re.match(r"^\s*#*\s*(?:VLAN|MSTI?)\s*:?\s*0*(\d+)\b", line, re.IGNORECASE):
            vlan = int(m.group(1))
        if (m := _STP_CHANGES_RE.search(line)) and vlan not in out:
            count, days, hours, minutes, seconds = m.groups()
            out[vlan] = (int(count), int(days or 0) * 86400 + int(hours) * 3600 + int(minutes) * 60 + int(seconds) if hours else None)
    return out


def parse_cisco_cpu_usage(output: str) -> dict[str, Any]:
    """Parse `show processes cpu` (Cisco IOS/IOS-XE/NX-OS), a one-line summary
    whose format has been stable across Cisco platforms and versions."""
    match = _CISCO_CPU_RE.search(output)
    if not match:
        return {}
    return {"cpu_pct": float(match.group(1))}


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
