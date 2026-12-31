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


# LLDP letters differ from the CDP ones: there S is a switch, here a station.
def lldp_kind(capabilities: str) -> list[str]:
    text = capabilities.lower()
    codes = set(re.split(r"[\s,]+", text))
    if "t" in codes or "phone" in text:
        return ["Phone"]
    if "w" in codes or "wlan" in text or "access point" in text or "access-point" in text:
        return ["AP"]
    if codes & {"b", "r"} or "bridge" in text or "router" in text or "switch" in text:
        return ["Switch"]
    return ["Host"] if codes & {"s", "h"} or "station" in text else []


def _told(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip()
    return None if not value or re.fullmatch(r"-+|n/?a|none|not[ -]advertised", value, re.IGNORECASE) else value


def parse_lldp_neighbors_detail(output: str) -> list[dict[str, Any]]:
    """Parse `show lldp neighbors detail` output into the same neighbor record shape
    as parse_cdp_neighbors_detail."""
    neighbors: list[dict[str, Any]] = []
    for block in re.split(r"-{5,}", output):
        local_match = re.search(r"Local Intf:\s*(\S+)", block)
        if not local_match:
            continue
        def line(title: str) -> Optional[str]:
            m = re.search(rf"^[ \t]*{title}:[ \t]*(.*)$", block, re.IGNORECASE | re.MULTILINE)
            return _told(m[1]) if m else None

        chassis = line("Chassis id")
        about = re.search(r"System Description:[ \t]*\n?[ \t]*(\S.*)", block)
        ip_match = re.search(r"Management Address(?:es)?:?\s*\n?\s*(?:IP:\s*)?([\d.]+)", block)
        caps_match = re.search(r"System Capabilities Enabled:\s*(.+)", block)
        neighbors.append({
            "local_port": local_match.group(1),
            "remote_device": line("System Name") or chassis or "Desconhecido",
            "remote_port": line("Port id") or "-",
            "remote_port_description": line("Port Description"),
            "chassis_id": chassis,
            "description": _told(about[1]) if about else None,
            "remote_ip": ip_match.group(1) if ip_match else None,
            "platform": None,
            "capabilities": lldp_kind(caps_match.group(1)) if caps_match else [],
        })
    return neighbors


def classify_neighbor_capabilities(capabilities: list[str]) -> str:
    """Classify a CDP/LLDP neighbor as 'switch', 'phone', 'ap', 'host' or 'other' from
    its capability codes (e.g. 'S', 'Switch') or words (e.g. 'Phone')."""
    caps_text = " ".join(capabilities).strip().lower()
    tokens = caps_text.replace(",", " ").split()
    if tokens == ["ap"]:
        return "ap"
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
            "chassis_id": chassis_id or None,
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


_OS10_PORT_RE = re.compile(
    r"^(?P<kind>Eth|ethernet|Po|port-channel)\s*(?P<number>\d\S*)\s+(?:(?P<desc>\S.*?)\s+)?(?P<status>up|down)\s+"
    r"(?P<speed>\d+[KMGT]?|-|auto)(?:\s+(?P<duplex>full|half|auto))?(?:\s+(?P<mode>[A-Z]|-)(?:\s+(?P<vlan>\d+|-))?(?:\s+(?P<tagged>\d[\d,\- ]*|-))?)?\s*$",
    re.IGNORECASE,
)


def parse_dell_os10_interfaces_status(output: str) -> list[dict[str, Any]]:
    """`show interface status` of OS10. The table says "Eth 1/1/1" and every
    other command says "ethernet1/1/1", which is the name kept."""
    ports: list[dict[str, Any]] = []
    for raw in output.splitlines():
        line = raw.strip()
        if ports and ports[-1]["port_type"] == "trunk" and re.fullmatch(r"[\d,\-]*\d[\d,\-]*", line):
            ports[-1]["allowed_vlans"] = (ports[-1]["allowed_vlans"] or "") + line
            continue
        m = _OS10_PORT_RE.match(line)
        if not m:
            continue
        mode, vlan, tagged = (m["mode"] or "-").upper(), m["vlan"], m["tagged"]
        trunk = mode == "T"
        ports.append({
            "name": ("ethernet" if m["kind"].lower().startswith("eth") else "port-channel") + m["number"],
            "description": m["desc"],
            "status": m["status"].lower(),
            "speed": None if m["speed"] in ("-", "0") else m["speed"],
            "duplex": m["duplex"].lower() if m["duplex"] else None,
            # "-" is a port without VLANs of its own: routed, or a member of a port-channel.
            "port_type": "trunk" if trunk else "access" if mode == "A" else "routed",
            "native_vlan": int(vlan) if vlan and vlan.isdigit() else None,
            "allowed_vlans": tagged.replace(" ", "") if trunk and tagged and tagged != "-" else None,
            "is_uplink": trunk,
            "uplink_remote_device": None,
            "uplink_remote_port": None,
        })
    return ports


def parse_dell_os10_lldp(output: str) -> list[dict[str, Any]]:
    """`show lldp neighbors` of OS10: local port, name, remote port, chassis.
    No capability is shown, so a port that is a MAC address is a device."""
    neighbors: list[dict[str, Any]] = []
    for line in output.splitlines():
        m = re.match(r"^\s*((?:ethernet|mgmt)\S+)\s+(\S.*?)\s+((?:[A-Za-z][A-Za-z\-]*\s)?\S+)\s+((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\s*$", line, re.IGNORECASE)
        if not m:
            continue
        local, name, remote, chassis = m.groups()
        columns = re.split(r"\s{2,}", line.strip())
        if len(columns) == 4:
            _, name, remote, _ = columns
        neighbors.append({
            "local_port": local, "chassis_id": chassis, "remote_device": chassis if name.lower() == "not advertised" else name, "remote_port": remote,
            "remote_ip": None, "platform": None, "capabilities": ["H"] if _MAC_COLON_RE.match(remote) else ["S"],
        })
    return neighbors


def parse_dell_os10_lldp_detail(output: str) -> list[dict[str, Any]]:
    """`show lldp neighbors detail` of OS10, one "Title: value" per line."""
    records: list[dict[str, str]] = []
    for line in output.splitlines():
        title, colon, value = line.partition(":")
        title = title.strip().lower()
        if not colon:
            continue
        if title == "remote chassis id subtype" or not records or (title == "remote chassis id" and title in records[-1]):
            records.append({})
        records[-1].setdefault(title, value.strip())
    neighbors: list[dict[str, Any]] = []
    for r in records:
        local, chassis = r.get("local port id"), _told(r.get("remote chassis id"))
        if not local:
            continue
        address = next((m[0] for t, v in r.items() if t.startswith("remote management address") and (m := re.search(r"\d+(?:\.\d+){3}", v))), None)
        capabilities = _told(r.get("enabled system capabilities")) or _told(r.get("existing system capabilities")) or ""
        name = _told(r.get("remote system name"))
        neighbors.append({
            "local_port": local.replace(" ", ""), "remote_device": name or chassis or "Desconhecido", "remote_port": _told(r.get("remote port id")) or "-",
            "remote_port_description": _told(r.get("remote port description")), "chassis_id": chassis, "remote_ip": address, "platform": None,
            "description": _told(r.get("remote system desc")) or _told(r.get("remote system description")), "capabilities": lldp_kind(capabilities), "detailed": True,
        })
    return neighbors


# PowerConnect: g1, e1 or 1/e1 (3500, 5400), 1/g1 or 1/xg1 (6200), Gi1/0/1 (5500, 7000, 8000)
_PC_PORT = r"(?:\d+/)?(?:xg|xe|g|e|ch)\d+|(?:gi|te|fa|po)\d+(?:/\d+)*"
_PC_ROW_RE = re.compile(
    rf"^\s*(?P<port>{_PC_PORT})\s+(?:\S.*?\s+)?(?P<duplex>Full|Half|N/A|Unknown|--)\s+(?P<speed>\d+|Unknown|N/A|--)\s+"
    r"(?:Auto|Off|On|Enabled|Disabled|N/A|--)\s+(?:(?:On|Off|--)\s+)?(?P<link>Up|Down)\b", re.IGNORECASE,
)
_PC_CHANNEL_RE = re.compile(r"^\s*(?P<port>(?:ch|po)\d+)\s+.*?\b(?P<link>Up|Down)\b", re.IGNORECASE)


def powerconnect_port_key(name: str) -> str:
    """The same port, as the tables (g1, ch1) and the configuration
    (ethernet g1, port-channel 1) write it."""
    name = re.sub(r"^ethernet\s+", "", name.strip().lower())
    if m := re.match(r"^(?:ch|po|port-channel)\s*(\d+)$", name):
        return f"port-channel{m.group(1)}"
    return normalize_port_name(name)


def parse_powerconnect_interfaces_status(output: str) -> list[dict[str, Any]]:
    """`show interfaces status` of PowerConnect. The newest print the table of
    OS6; the others have no VLAN there, see apply_powerconnect_config."""
    if ports := parse_dell_os6_interfaces_status(output):
        return ports
    for line in output.splitlines():
        if m := _PC_ROW_RE.match(line) or _PC_CHANNEL_RE.match(line):
            row = m.groupdict()
            duplex, speed = (row.get("duplex") or "").lower(), row.get("speed") or ""
            ports.append({
                "name": row["port"], "description": None, "status": row["link"].lower(),
                "duplex": duplex if duplex in ("full", "half") else None, "speed": speed if speed.isdigit() else None,
                "port_type": "access", "native_vlan": None, "allowed_vlans": None,
                "is_uplink": False, "uplink_remote_device": None, "uplink_remote_port": None,
            })
    return ports


def apply_powerconnect_descriptions(ports: list[dict[str, Any]], output: str) -> None:
    """`show interfaces description`"""
    names = {}
    for line in output.splitlines():
        if m := re.match(rf"^\s*({_PC_PORT})\s+(\S.*?)\s*$", line, re.IGNORECASE):
            names[powerconnect_port_key(m.group(1))] = m.group(2)
    for p in ports:
        p["description"] = names.get(powerconnect_port_key(p["name"])) or p["description"]


def _powerconnect_range(text: str) -> list[str]:
    """'ethernet g(1-4,6),g9', '1/g1-1/g4' or 'gi1/0/1-4' -> keys of the ports."""
    kind = "port-channel" if re.search(r"port-channel", text, re.IGNORECASE) else ""
    text = re.sub(r"(?i)\b(?:range|ethernet|port-channel)\b|\s", "", text)
    text = re.sub(r"([^\s,()]+)\(([\d,\-]+)\)", lambda m: ",".join(m[1] + part for part in m[2].split(",")), text)
    out: list[str] = []
    prefix = ""
    for part in filter(None, text.split(",")):
        m = re.fullmatch(r"(.*?)(\d+)(?:-(?:.*?)(\d+))?", part)
        if not m:
            continue
        prefix = m[1] or prefix
        out += [powerconnect_port_key(f"{kind}{prefix}{n}") for n in range(int(m[2]), min(int(m[3] or m[2]), int(m[2]) + 512) + 1)]
    return out


def _powerconnect_vlans(text: str) -> set[int]:
    out: set[int] = set()
    for first, last in re.findall(r"(\d+)(?:-(\d+))?", text):
        out.update(range(int(first), min(int(last or first), 4094) + 1))
    return out


def apply_powerconnect_config(ports: list[dict[str, Any]], output: str) -> None:
    """Mode and VLANs of each port, from the running-config. Only what is
    written there: the rest is the default of the switch, access."""
    by_key: dict[str, dict[str, Any]] = {}
    current: list[str] = []
    for raw in output.splitlines():
        line = raw.strip().lower()
        if m := re.match(r"^interface\s+(.+)$", line):
            current = _powerconnect_range(m.group(1))
        elif line in ("exit", "!"):
            current = []
        if not line.startswith("switchport"):
            continue
        for key in current:
            c = by_key.setdefault(key, {"mode": "access", "access": None, "native": None, "tagged": set(), "all": False})
            if m := re.match(r"switchport mode (access|trunk|general)", line):
                c["mode"] = m[1]
            elif m := re.match(r"switchport access vlan (\d+)", line):
                c["access"] = int(m[1])
            elif m := re.match(r"switchport (?:trunk native vlan|general pvid) (\d+)", line):
                c["native"] = int(m[1])
            elif m := re.match(r"switchport (trunk|general) allowed vlan (?:(add|remove)\s+)?(all|[\d,\-]+)(.*)", line):
                if m[1] == "general" and "tagged" not in m[4].split():
                    continue  # untagged is the VLAN of the port itself
                if m[3] == "all":
                    c["all"] = m[2] != "remove"
                elif m[2] == "remove":
                    c["tagged"] -= _powerconnect_vlans(m[3])
                else:
                    c["tagged"] |= _powerconnect_vlans(m[3])
    for p in ports:
        c = by_key.get(powerconnect_port_key(p["name"]))
        if c is None:
            continue
        trunk = c["mode"] == "trunk" or (c["mode"] == "general" and bool(c["tagged"] or c["all"]))
        p["port_type"] = "trunk" if trunk else "access"
        p["is_uplink"] = trunk
        p["native_vlan"] = c["access"] if c["mode"] == "access" else c["native"]
        p["allowed_vlans"] = ("all" if c["all"] else _vlan_text(c["tagged"])) if trunk else None


def _vlan_text(vlans: set[int]) -> Optional[str]:
    parts: list[list[int]] = []
    for v in sorted(vlans):
        if parts and v == parts[-1][1] + 1:
            parts[-1][1] = v
        else:
            parts.append([v, v])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in parts) or None


def parse_powerconnect_vlans(output: str) -> list[dict[str, Any]]:
    """`show vlan`. The columns change with the model: number and name come
    first in all of them, and long lists of ports go on in the next lines."""
    vlans: list[dict[str, Any]] = []
    in_table = False
    for line in output.splitlines():
        if re.match(r"^\s*vlan\b.*\bname\b", line, re.IGNORECASE):
            in_table = True
            continue
        m = re.match(r"^\s*(\d{1,4})\s+(\S.*?)(?:\s{2,}(.*))?$", line)
        if not in_table or not m or not 1 <= int(m[1]) <= 4094:
            continue
        name, rest = m[2], m[3] or ""
        # A single space before the ports: keep only the name.
        name = re.sub(rf"\s+(?:{_PC_PORT})\b.*$", "", name, flags=re.IGNORECASE)
        kind = re.search(r"\b(default|static|dynamic|permanent|other)\b", rest, re.IGNORECASE)
        vlans.append({"vlan_id": int(m[1]), "name": name, "status": kind[1].lower() if kind else "active"})
    return vlans


def parse_powerconnect_mac_table(output: str) -> list[dict[str, Any]]:
    """`show bridge address-table` or `show mac address-table`: the port comes
    before or after the type, depending on the model."""
    entries: list[dict[str, Any]] = []
    for line in output.splitlines():
        m = re.match(r"^\s*(\d+)\s+((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(?:[0-9a-f]{4}\.){2}[0-9a-f]{4})\s+(.+)$", line, re.IGNORECASE)
        if not m:
            continue
        words = m[3].split()
        port = next((w for w in words if re.fullmatch(_PC_PORT, w, re.IGNORECASE)), None)
        if port:
            kind = next((w.lower() for w in words if w.isalpha() and w != port), "dynamic")
            entries.append({"vlan_id": int(m[1]), "mac_address": m[2].lower(), "entry_type": kind, "port_name": port})
    return entries


def parse_powerconnect_lldp(output: str) -> list[dict[str, Any]]:
    """`show lldp neighbors`, cut by the columns of its own header."""
    neighbors: list[dict[str, Any]] = []
    header, spans = "", []
    for line in output.splitlines():
        if re.match(r"^\s*-{2,}(\s+-{2,})+\s*$", line):
            spans = _dell_column_spans(line)
            continue
        if not spans:
            header = line if re.search(r"\bport\b.*\bdevice", line, re.IGNORECASE) else header
            continue
        # By order, since the titles are not always above their dashes.
        titles = re.split(r"\s{2,}", header.strip().lower())
        row = {t: line[a:(spans[i + 1][0] if i + 1 < len(spans) else None)].strip() for i, (t, (a, _)) in enumerate(zip(titles, spans))}
        local = next(iter(row.values()), "")
        if not re.fullmatch(_PC_PORT, local, re.IGNORECASE):
            continue
        device, remote = row.get("device id", ""), row.get("port id", "")
        codes = {x.strip().upper() for x in row.get("capabilities", "").split(",")}
        kind = "Phone" if "T" in codes else "AP" if "W" in codes else "Switch" if codes & {"B", "R"} else "Host"
        neighbors.append({
            "local_port": local, "remote_device": row.get("system name") or device or "Desconhecido", "remote_port": remote or "-", "chassis_id": device or None,
            "remote_ip": None, "platform": None, "capabilities": [kind],
        })
    return neighbors


_ARP_IP = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
_ARP_MAC = re.compile(r"(?<![0-9a-fA-F:.-])((?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}|(?:[0-9a-fA-F]{4}\.){2}[0-9a-fA-F]{4})(?![0-9a-fA-F:.-])")


def parse_arp(output: str) -> list[dict[str, Any]]:
    """IP, MAC and interface of any vendor: each has its own columns, but one
    line always carries one address and one MAC."""
    out: dict[str, dict[str, Any]] = {}
    for line in output.splitlines():
        ip, mac = _ARP_IP.search(line), _ARP_MAC.search(line)
        if not ip or not mac or any(int(n) > 255 for n in ip[1].split(".")):
            continue
        digits = re.sub(r"[^0-9a-f]", "", mac[1].lower())
        if digits == "0" * 12 or int(digits[1], 16) & 1:  # incomplete or multicast
            continue
        rest = line[mac.end():]
        vlan = re.search(r"\bvl(?:an)?[\s-]*(\d{1,4})\b", rest, re.IGNORECASE)
        port = re.search(r"\b(?!ARPA\b)([A-Za-z][A-Za-z-]*\s?\d[\w/.:-]*)", rest)
        out[ip[1]] = {"ip_address": ip[1], "mac": digits, "interface": vlan[0] if vlan else port[1] if port else None, "vlan_id": int(vlan[1]) if vlan else None}
    return list(out.values())
