"""Which addresses are alive, from everything that is already collected. Nothing
is sent to the network for this.

Only who speaks counts: the destination of a flow may be an address nobody has,
as in a scan."""

import ipaddress
from datetime import datetime, timedelta
from typing import Any, Iterator, Optional

from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import ArpEntry, Firewall, FlowRecord, IpamSettings, IpMac, IpSighting, KnownNetwork, Machine, PingSample, PingTarget, ServerSource, Switch, SwitchNeighbor, SwitchPort, WifiAp, WifiClient, WifiController

FIRST_RUN = timedelta(hours=24)
OVERLAP = timedelta(minutes=15)  # flows may arrive late
BATCH = 1000
# HSRP, VRRP and GLBP: the same address moves between two switches on purpose.
VIRTUAL_MACS = ("00000c07ac", "00000c9ff", "00005e0001", "00005e0002", "0007b4")
_PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")]


def get_settings(db: Session) -> IpamSettings:
    if db.get(IpamSettings, 1) is None:
        db.execute(insert(IpamSettings).values(id=1, active_days=30, warning_pct=80, critical_pct=95, min_hosts=14, conflict_hours=24, history_days=365).on_conflict_do_nothing())
        db.commit()
    return db.get(IpamSettings, 1)


def host(text: Optional[str]) -> Optional[Any]:
    """The address, when it can belong to one device."""
    try:
        ip = ipaddress.ip_address((text or "").strip())
    except ValueError:
        return None
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_multicast or ip.is_loopback or ip.is_unspecified or ip.is_link_local or int(ip) == 2**32 - 1:
        return None
    return ip


def _evidence(db: Session, since: datetime, now: datetime) -> Iterator[tuple[Optional[str], datetime, str, Optional[str], Optional[int]]]:
    """(ip, when, source, MAC, VLAN)"""
    for ip, at, mac, vlan in db.query(ArpEntry.ip_address, ArpEntry.read_at, ArpEntry.mac, ArpEntry.vlan_id).filter(ArpEntry.read_at.isnot(None)):
        yield ip, at, "arp", mac, vlan
    read = WifiController.last_ok_at
    for ip, at, mac, vlan in db.query(WifiClient.ip, read, WifiClient.mac, WifiClient.vlan).join(WifiAp, WifiAp.id == WifiClient.ap_id).join(WifiController, WifiController.id == WifiAp.controller_id).filter(read.isnot(None)):
        yield ip, at, "wifi", mac, vlan
    for ip, at, mac in db.query(WifiAp.ip, read, WifiAp.mac).join(WifiController, WifiController.id == WifiAp.controller_id).filter(read.isnot(None), WifiAp.state == "online"):
        yield ip, at, "wifi", mac, None
    for ips, macs, at in db.query(Machine.ips, Machine.macs, ServerSource.last_ok_at).join(ServerSource, ServerSource.id == Machine.source_id).filter(ServerSource.last_ok_at.isnot(None), Machine.state == "on", Machine.gone_at.is_(None)):
        for ip in ips:
            yield ip, at, "server", macs[0] if len(macs) == 1 else None, None
    for ip, at in db.query(SwitchNeighbor.remote_ip, Switch.neighbors_at).join(Switch).filter(Switch.neighbors_at.isnot(None)):
        yield ip, at, "neighbor", None, None
    for ip, at in db.query(SwitchPort.connected_device_ip, Switch.last_collected_at).join(Switch).filter(Switch.last_collected_at.isnot(None), SwitchPort.connected_device_ip.isnot(None)):
        yield ip, at, "neighbor", None, None
    for (ip,) in db.query(Switch.ip_address).filter(Switch.status == "online"):
        yield ip, now, "switch", None, None
    for ip, at in db.query(Firewall.source_ip, Firewall.last_seen).filter(Firewall.last_seen.isnot(None)):
        yield ip, at, "firewall", None, None
    for ip, at in db.query(PingTarget.address, func.max(PingSample.recorded_at)).join(PingSample).filter(PingSample.latency_ms.isnot(None), PingSample.recorded_at >= since).group_by(PingTarget.address):
        yield ip, at, "ping", None, None
    for ip, at in db.query(FlowRecord.src_ip, func.max(FlowRecord.bucket)).filter(FlowRecord.bucket >= since).group_by(FlowRecord.src_ip):
        yield ip, at, "flow", None, None


def run_sightings(now: Optional[datetime] = None) -> int:
    now = now or datetime.utcnow()
    db = SessionLocal()
    try:
        s = get_settings(db)
        since = s.last_run_at - OVERLAP if s.last_run_at else now - FIRST_RUN
        inside = _PRIVATE + [ipaddress.ip_network(c) for (c,) in db.query(KnownNetwork.cidr)]
        seen: dict[str, dict[str, Any]] = {}
        macs: dict[tuple[str, str], tuple[datetime, datetime]] = {}
        for text, at, source, mac, vlan in _evidence(db, since, now):
            ip = host(text)
            if ip is None or (source == "flow" and not any(ip.version == n.version and ip in n for n in inside)):
                continue
            key, at = str(ip), min(at, now)
            if mac:
                first, last = macs.get((key, mac), (at, at))
                macs[key, mac] = min(first, at), max(last, at)
            old = seen.get(key)
            if old is None:
                seen[key] = {"ip": key, "first_seen": at, "last_seen": at, "source": source, "mac": mac, "vlan": vlan, "_mac_at": at if mac else None}
                continue
            old["first_seen"] = min(old["first_seen"], at)
            if at > old["last_seen"]:
                old["last_seen"], old["source"] = at, source
            if mac and (old["_mac_at"] is None or at > old["_mac_at"]):
                old["mac"], old["vlan"], old["_mac_at"] = mac, vlan or old["vlan"], at
        rows = [{k: v for k, v in r.items() if k != "_mac_at"} for r in sorted(seen.values(), key=lambda r: r["ip"])]
        for n in range(0, len(rows), BATCH):
            new = insert(IpSighting).values(rows[n : n + BATCH])
            newer = new.excluded.last_seen >= IpSighting.last_seen
            db.execute(new.on_conflict_do_update(index_elements=["ip"], set_={
                "first_seen": func.least(IpSighting.first_seen, new.excluded.first_seen), "last_seen": func.greatest(IpSighting.last_seen, new.excluded.last_seen),
                "source": case((newer, new.excluded.source), else_=IpSighting.source),
                "mac": func.coalesce(new.excluded.mac, IpSighting.mac), "vlan": func.coalesce(new.excluded.vlan, IpSighting.vlan),
            }))
        pairs = [{"ip": ip, "mac": mac, "first_seen": first, "last_seen": last} for (ip, mac), (first, last) in sorted(macs.items())]
        for n in range(0, len(pairs), BATCH):
            new = insert(IpMac).values(pairs[n : n + BATCH])
            db.execute(new.on_conflict_do_update(index_elements=["ip", "mac"], set_={"first_seen": func.least(IpMac.first_seen, new.excluded.first_seen), "last_seen": func.greatest(IpMac.last_seen, new.excluded.last_seen)}))
        limit = now - timedelta(days=s.history_days)
        for model in (IpSighting, IpMac):
            db.query(model).filter(model.last_seen < limit).delete(synchronize_session=False)
        s.last_run_at = now
        db.commit()
        return len(rows)
    finally:
        db.close()


def conflicts(db: Session, s: IpamSettings, now: datetime) -> dict[str, list[IpMac]]:
    """Addresses that two devices used in turns: each one was still seen after
    the other appeared. One that simply replaced the other is not a conflict."""
    by_ip: dict[str, list[IpMac]] = {}
    for row in db.query(IpMac).filter(IpMac.last_seen >= now - timedelta(hours=s.conflict_hours)).order_by(IpMac.ip, IpMac.last_seen.desc()):
        if not row.mac.startswith(VIRTUAL_MACS):
            by_ip.setdefault(row.ip, []).append(row)
    out = {}
    for ip, rows in by_ip.items():
        both = [a for a in rows if any(a is not b and a.first_seen < b.last_seen and b.first_seen < a.last_seen for b in rows)]
        if both:
            out[ip] = both
    return out
