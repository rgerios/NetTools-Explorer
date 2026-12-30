"""Who is plugged into each port, as announced by LLDP or CDP."""

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.analytics.environment import short_name, switch_ids_by_name
from app.analytics.paths import Network
from app.applog import log_event
from app.collectors import parsers
from app.collectors.parsers import classify_neighbor_capabilities, normalize_port_name
from app.collectors.vendor_profiles import VendorProfile
from app.models import Switch, SwitchNeighbor

DEVICES_SHOWN = 3  # of each port without LLDP
# Commands of each kind of switch, all read only.
_SOURCES = {
    "cdp_lldp": (("show cdp neighbors detail", parsers.parse_cdp_neighbors_detail, "CDP"), ("show lldp neighbors detail", parsers.parse_lldp_neighbors_detail, "LLDP")),
    "lldp_summary": (("show lldp remote-device all", parsers.parse_dell_lldp_remote_device_summary, "LLDP"),),
    # The table comes on every version; the details add address, model and kind.
    "os10": (("show lldp neighbors", parsers.parse_dell_os10_lldp, "LLDP"), ("show lldp neighbors detail", parsers.parse_dell_os10_lldp_detail, "LLDP")),
}


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if normalize_port_name(a["local_port"]) != normalize_port_name(b["local_port"]):
        return False
    if a.get("chassis_id") and b.get("chassis_id"):
        return a["chassis_id"].lower() == b["chassis_id"].lower()
    if a.get("remote_ip") and a.get("remote_ip") == b.get("remote_ip"):
        return True
    return short_name(a["remote_device"]) == short_name(b["remote_device"])


def _merge(found: list[dict[str, Any]], new: dict[str, Any]) -> None:
    """The same device seen twice (CDP and LLDP, table and details) is one."""
    old = next((n for n in found if _same(n, new)), None)
    if old is None:
        found.append(new)
        return
    if new["protocol"] not in old["protocol"]:
        old["protocol"] += f" e {new['protocol']}"
    named = old["remote_device"].lower() != (old.get("chassis_id") or "").lower()
    for k, v in new.items():
        if k in ("protocol", "local_port") or not v or v == "-":
            continue
        # The details are more complete: the table cuts long names.
        richer = new.get("detailed") and (k != "remote_device" or v.lower() != (new.get("chassis_id") or "").lower())
        if not old.get(k) or old[k] == "-" or richer or (k == "remote_device" and not named):
            old[k] = v


def read(conn, profile: VendorProfile, switch: Switch) -> list[dict[str, Any]]:
    if profile.neighbors_kind == "powerconnect":
        outputs = [("show lldp remote-device all", parsers.parse_dell_lldp_remote_device_summary, "LLDP"), ("show lldp neighbors", parsers.parse_powerconnect_lldp, "LLDP")]
    else:
        outputs = _SOURCES[profile.neighbors_kind]
    found: list[dict[str, Any]] = []
    replies = []
    for command, parse, protocol in outputs:
        if profile.neighbors_kind == "powerconnect" and found:
            break  # the second command is for the models without the first
        reply = conn.send_command(command)
        replies.append(f"{command}: {reply.strip()[:200] or 'vazia'}")
        for n in parse(reply):
            _merge(found, {**n, "protocol": protocol})
    if not found:
        log_event(level="info", source="collector", switch_id=switch.id, message=f"Nenhum vizinho LLDP/CDP reconhecido em {switch.name}. Início das respostas: {' | '.join(replies)}")
    return found


def store(db: Session, switch: Switch, found: list[dict[str, Any]], fit) -> None:
    """Without commit."""
    db.query(SwitchNeighbor).filter(SwitchNeighbor.switch_id == switch.id).delete()
    for n in found:
        values = {k: n.get(k) for k in ("local_port", "protocol", "remote_device", "remote_port", "remote_port_description", "remote_ip", "chassis_id")}
        db.add(SwitchNeighbor(switch_id=switch.id, kind=classify_neighbor_capabilities(n.get("capabilities", [])), description=n.get("platform") or n.get("description"), **fit(SwitchNeighbor, values)))
    switch.neighbors_at = datetime.utcnow()


def _order(name: str) -> list:
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", normalize_port_name(name))]


def shown(db: Session, switch: Switch) -> dict[str, Any]:
    """Announced neighbors and, for the other ports, the devices of the MAC table."""
    net = Network(db)
    by_name = switch_ids_by_name(list(net.switches.values()))
    by_ip = {s.ip_address: s.id for s in net.switches.values()}
    rows, announced = [], set()
    for n in db.query(SwitchNeighbor).filter(SwitchNeighbor.switch_id == switch.id):
        key = normalize_port_name(n.local_port)
        announced.add(key)
        port = net.ports.get((switch.id, key))
        peer = net.switches.get(by_name.get(short_name(n.remote_device)) or by_ip.get(n.remote_ip))
        rows.append({
            "id": n.id, "local_port": port.name if port else n.local_port, "port_id": port.id if port else None, "port_status": port.status if port else None,
            "port_speed": port.speed if port else None, "port_description": port.description if port else None,
            "protocol": n.protocol, "remote_device": n.remote_device, "remote_port": n.remote_port, "remote_port_description": n.remote_port_description,
            "remote_ip": n.remote_ip or (peer.ip_address if peer else None), "chassis_id": n.chassis_id, "description": n.description, "kind": n.kind,
            "switch_id": peer.id if peer and peer.id != switch.id else None,
        })
    behind: dict[str, dict[str, dict]] = {}
    for h in net.hosts:
        if h["entry"].switch_id == switch.id and h["key"][1] not in announced:
            behind.setdefault(h["key"][1], {}).setdefault(h["digits"], h)
    others = []
    for key, hosts in behind.items():
        first = next(iter(hosts.values()))
        port = first["port"]
        best = sorted(hosts.values(), key=lambda h: (not h["name"], not h["ip"], h["digits"]))
        others.append({
            "local_port": port.name if port else first["entry"].port_name, "port_id": port.id if port else None, "port_status": port.status if port else None,
            "port_description": port.description if port else None, "count": len(hosts),
            "devices": [{"mac_address": h["entry"].mac_address, "ip_address": h["ip"], "hostname": h["name"], "vlan_id": h["entry"].vlan_id} for h in best[:DEVICES_SHOWN]],
        })
    return {
        "read_at": switch.neighbors_at,
        "neighbors": sorted(rows, key=lambda r: _order(r["local_port"])),
        "others": sorted(others, key=lambda r: _order(r["local_port"])),
    }
