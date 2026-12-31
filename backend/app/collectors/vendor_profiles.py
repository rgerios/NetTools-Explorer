import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Optional

from app.collectors import parsers


@dataclass
class VendorProfile:
    interfaces_status_cmd: str
    vlan_cmd: str
    mac_table_cmd: str
    # "cdp_lldp": send both `show cdp neighbors detail` and
    #   `show lldp neighbors detail`, each parsed with its own function.
    # "lldp_summary": send a single neighbor-summary command with no
    #   capability codes (e.g. Dell's `show lldp remote-device all`).
    # "os10", "powerconnect": their own `show lldp neighbors`.
    neighbors_kind: str
    parse_interfaces_status: Callable[[str], list[dict[str, Any]]]
    parse_vlans: Callable[[str], list[dict[str, Any]]]
    parse_mac_table: Callable[[str], list[dict[str, Any]]]
    # Builds the single-interface detail command (full counters/errors/etc,
    # like Cisco's/Dell's `show interface(s) <name>`) for a given port name.
    # More than one command goes one per line.
    interface_detail_cmd: Callable[[str], str]
    # CPU/resource usage, periodically sampled for Network Insights. None for
    # vendors whose exact output format hasn't been verified against a real
    # device yet (better to show no data than a wrong parser silently).
    resource_usage_cmd: Optional[str] = None
    parse_resource_usage: Optional[Callable[[str], dict[str, Any]]] = None
    # Spanning-Tree status per VLAN instance. Same "None means unverified for
    # this vendor" policy as resource_usage_cmd above.
    stp_cmd: Optional[str] = None
    parse_stp: Optional[Callable[[str], list[dict[str, Any]]]] = None
    # Extra command only for the topology change counters, when stp_cmd has none.
    stp_detail_cmd: Optional[str] = None
    # Tried when mac_table_cmd brings nothing: it changes with the model.
    mac_table_alt_cmd: Optional[str] = None
    # Which IP each MAC uses, for the switches read without SNMP.
    arp_cmd: Optional[str] = None
    # Commands that complete the ports; without them the ports are still kept.
    port_extras: tuple[tuple[str, Callable[[list[dict[str, Any]], str], None]], ...] = ()


_CISCO_PROFILE = VendorProfile(
    interfaces_status_cmd="show interfaces status",
    vlan_cmd="show vlan brief",
    mac_table_cmd="show mac address-table",
    neighbors_kind="cdp_lldp",
    parse_interfaces_status=parsers.parse_cisco_interfaces_status,
    parse_vlans=parsers.parse_cisco_vlans,
    parse_mac_table=parsers.parse_cisco_mac_table,
    interface_detail_cmd=lambda name: f"show interfaces {name}",
    resource_usage_cmd="show processes cpu",
    parse_resource_usage=parsers.parse_cisco_cpu_usage,
    stp_cmd="show spanning-tree",
    parse_stp=parsers.parse_cisco_spanning_tree,
    stp_detail_cmd="show spanning-tree detail",
    arp_cmd="show ip arp",
)

_DELL_OS6_PROFILE = VendorProfile(
    interfaces_status_cmd="show interfaces status",
    vlan_cmd="show vlan",
    mac_table_cmd="show mac address-table",
    neighbors_kind="lldp_summary",
    parse_interfaces_status=parsers.parse_dell_os6_interfaces_status,
    parse_vlans=parsers.parse_dell_os6_vlans,
    parse_mac_table=parsers.parse_cisco_mac_table,  # Dell's MAC table output matches Cisco's format
    interface_detail_cmd=lambda name: f"show interfaces {name}",
    stp_cmd="show spanning-tree",
    parse_stp=parsers.parse_dell_spanning_tree,
    stp_detail_cmd="show spanning-tree detail",
    arp_cmd="show arp",
)

# The spanning-tree format of OS10 was not checked against a real device: a
# reply that is not recognized goes to the application log, never to the screen.
_DELL_OS10_PROFILE = replace(
    _CISCO_PROFILE,
    interfaces_status_cmd="show interface status",
    parse_interfaces_status=parsers.parse_dell_os10_interfaces_status,
    neighbors_kind="os10",
    interface_detail_cmd=lambda name: "show interface " + re.sub(r"^([a-z-]+)(\d)", r"\1 \2", name),
    stp_cmd="show spanning-tree active",
    parse_stp=parsers.parse_dell_spanning_tree,
    stp_detail_cmd=None,
)


def _powerconnect_detail(name: str) -> str:
    if m := re.match(r"^(?:ch|po)(\d+)$", name, re.IGNORECASE):
        port = f"port-channel {m.group(1)}"
    else:
        port = f"ethernet {name}" if re.match(r"^(?:\d+/)?(?:xg|xe|g|e)\d+$", name, re.IGNORECASE) else name
    return f"show interfaces status {port}\nshow interfaces counters {port}"


# Several generations, with ports and tables written in different ways.
_DELL_POWERCONNECT_PROFILE = replace(
    _DELL_OS6_PROFILE,
    mac_table_cmd="show bridge address-table",
    mac_table_alt_cmd="show mac address-table",
    neighbors_kind="powerconnect",
    parse_interfaces_status=parsers.parse_powerconnect_interfaces_status,
    parse_vlans=parsers.parse_powerconnect_vlans,
    parse_mac_table=parsers.parse_powerconnect_mac_table,
    interface_detail_cmd=_powerconnect_detail,
    port_extras=(
        ("show interfaces description", parsers.apply_powerconnect_descriptions),
        ("show running-config", parsers.apply_powerconnect_config),
    ),
)

VENDOR_PROFILES: dict[str, VendorProfile] = {
    "cisco_ios": _CISCO_PROFILE,
    "cisco_nxos": _CISCO_PROFILE,
    "dell_os6": _DELL_OS6_PROFILE,
    "dell_os10": _DELL_OS10_PROFILE,
    "dell_powerconnect": _DELL_POWERCONNECT_PROFILE,
}


def get_vendor_profile(vendor: str) -> VendorProfile:
    """Vendors without a dedicated profile fall back to Cisco-style commands
    and parsing (the historical default), so behavior for them is unchanged."""
    return VENDOR_PROFILES.get(vendor, _CISCO_PROFILE)
