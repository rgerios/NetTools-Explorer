"""Networks, gateways and DHCP pools written in the switches themselves: in the
configuration saved every day and, when there is SNMP, in their address table."""

import ipaddress
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.ipam.space import Interval, clip, gaps, merge, usable
from app.models import Switch, SwitchConfigSnapshot, SwitchHardware

_V4 = r"\d{1,3}(?:\.\d{1,3}){3}"
_ADDRESS = re.compile(rf"ip address ({_V4})(?:\s+({_V4})|\s*/(\d{{1,2}}))(\s+secondary)?", re.IGNORECASE)
_ADDRESS6 = re.compile(r"ipv6 address ([0-9a-f:]+)/(\d{1,3})", re.IGNORECASE)
_VIRTUAL = re.compile(rf"(?:(?:standby|vrrp)\s+\d+\s+ip|ip virtual-router address|virtual-address)\s+({_V4})", re.IGNORECASE)
_NETWORK = re.compile(rf"network ({_V4})(?:\s+({_V4})|\s*/(\d{{1,2}}))", re.IGNORECASE)
_RANGE = re.compile(rf"(?:address\s+)?range ({_V4})\s+({_V4})", re.IGNORECASE)
_EXCLUDED = re.compile(rf"ip dhcp excluded-address ({_V4})(?:\s+({_V4}))?", re.IGNORECASE)
_VLAN = re.compile(r"^vl(?:an)?[\s-]*(\d{1,4})$", re.IGNORECASE)


@dataclass
class Found:
    # (address, network, interface, vrf, is virtual)
    addresses: list[tuple[str, str, str, Optional[str], bool]] = field(default_factory=list)
    pools: list[tuple[str, str, tuple[Interval, ...]]] = field(default_factory=list)  # name, network, addresses given out


def vlan_of(interface: Optional[str]) -> Optional[int]:
    m = _VLAN.match((interface or "").strip())
    return int(m[1]) if m else None


def _number(text: str) -> int:
    return int(ipaddress.ip_address(text))


@lru_cache(maxsize=256)
def read_config(text: str) -> Found:
    """Cisco, OS6, OS10 and PowerConnect. OS6 does not indent and closes each
    block with `exit`; the others indent."""
    out, excluded = Found(), []
    interface = pool = None
    nets: list[tuple[str, ipaddress.IPv4Network, list[Interval]]] = []
    indented = in_server = False
    vrf: Optional[str] = None
    pending: list[tuple[str, str]] = []  # virtual addresses, before or after the real one

    def close() -> None:
        nonlocal interface, pool, vrf, indented
        own = [ipaddress.ip_network(n) for _, n, i, _, _ in out.addresses if i == interface] if interface else []
        for where, ip in pending:
            net = next((n for n in own if ipaddress.ip_address(ip) in n), None)
            if net:
                out.addresses.append((ip, str(net), where, vrf, True))
        pending.clear()
        interface = pool = vrf = None
        indented = False

    for raw in text.splitlines():
        line = raw.strip()
        try:
            if m := re.match(r"interface\s+(?!range\b)(.+)$", raw.rstrip(), re.IGNORECASE):
                close()
                interface, in_server = m[1].strip('" '), False
            elif re.match(r"ip dhcp server\s*$", line, re.IGNORECASE):
                close()
                in_server = True
            elif m := re.match(r"ip dhcp pool\s+(.+)$", line, re.IGNORECASE) or (in_server and re.match(r"pool\s+(.+)$", line, re.IGNORECASE)):
                close()
                pool = m[1].strip('" ')
            elif m := _EXCLUDED.match(line):
                excluded.append((_number(m[1]), _number(m[2] or m[1])))
            elif line.lower() == "exit" or (line.startswith("!") and not raw[0].isspace()):
                close()
                in_server = in_server and line.lower() == "exit"
            elif line and not raw[0].isspace() and indented:
                close()
                in_server = False
            elif line and interface is not None:
                indented = indented or raw[0].isspace()
                if m := _ADDRESS.match(line) or _ADDRESS6.match(line):
                    mask = (m[2] or m[3]) if m.re is _ADDRESS else m[2]
                    net = ipaddress.ip_interface(f"{m[1]}/{mask}")
                    if not (net.ip.is_link_local or net.ip.is_loopback):
                        out.addresses.append((str(net.ip), str(net.network), interface, vrf, False))
                elif m := re.match(r"(?:ip )?vrf (?:forwarding |member )(\S+)", line, re.IGNORECASE):
                    vrf = m[1]
                elif m := _VIRTUAL.match(line):
                    pending.append((interface, m[1]))
            elif line and pool is not None:
                indented = indented or raw[0].isspace()
                if m := _NETWORK.match(line):
                    nets.append((pool, ipaddress.ip_network(f"{m[1]}/{m[2] or m[3]}", strict=False), []))
                elif (m := _RANGE.match(line)) and nets and nets[-1][0] == pool:
                    nets[-1][2].append((_number(m[1]), _number(m[2])))
        except ValueError:
            continue  # an address that does not exist
    close()
    for name, net, ranges in nets:
        given = clip(ranges or [usable(net)], usable(net))
        left = [g for part in given for g in gaps(excluded, part)]
        out.pools.append((name, str(net), tuple(merge(left))))
    return out


def discover(db: Session) -> dict[str, Any]:
    """{"addresses": [...], "pools": [...]} of every switch, from its last configuration."""
    last = db.execute(select(SwitchConfigSnapshot.switch_id, SwitchConfigSnapshot.raw_config).ext(distinct_on(SwitchConfigSnapshot.switch_id)).order_by(SwitchConfigSnapshot.switch_id, SwitchConfigSnapshot.snapshot_date.desc()))
    names = dict(db.query(Switch.id, Switch.name))
    addresses, pools, seen = [], [], set()

    def add(switch_id: int, ip: str, net: str, interface: Optional[str], vrf: Optional[str], virtual: bool, source: str) -> None:
        if (switch_id, ip) in seen or ipaddress.ip_address(ip).is_loopback or ipaddress.ip_address(ip).is_unspecified:
            return
        seen.add((switch_id, ip))
        addresses.append({"switch_id": switch_id, "switch": names[switch_id], "ip": ip, "network": net, "interface": interface, "vlan": vlan_of(interface), "vrf": vrf, "virtual": virtual, "source": source})

    for switch_id, text in last:
        found = read_config(text)
        for ip, net, interface, vrf, virtual in found.addresses:
            add(switch_id, ip, net, interface, vrf, virtual, "configuração")
        pools += [{"switch_id": switch_id, "switch": names[switch_id], "name": n, "network": net, "ranges": list(ranges)} for n, net, ranges in found.pools]
    for row in db.query(SwitchHardware):
        for a in (row.data or {}).get("addresses", []):
            try:
                net = ipaddress.ip_network(f"{a['address']}/{a['mask']}", strict=False)
            except ValueError:
                continue
            add(row.switch_id, a["address"], str(net), a["interface"], None, False, "SNMP")
    return {"addresses": addresses, "pools": pools}
