"""Traffic analysis over the per-minute and hourly sFlow aggregates."""

import ipaddress
from calendar import timegm
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil
from typing import Any, Optional

from sqlalchemy import and_, distinct, func, or_
from sqlalchemy.orm import Session

from app.analytics.environment import _bucket_col, _bucket_range, bucket_seconds_for
from app.flows.inventory import NetworkNames, norm_mac
from app.flows.monitoring import sflow_findings
from app.flows.names import AppNames, host_names
from app.models import AutomationSettings, FlowRecord, FlowRollup, InterfaceTraffic, MacEntry, SflowInterface, Site, Switch, SwitchPort

WEB_PORTS = {53, 80, 123, 443, 8080, 8443}
TOP = 10
RADAR_HOSTS = 45
TIMELINE_SERIES = 5
SCAN_PORTS = 25
SWEEP_HOSTS = 40
# Longer periods read the hourly aggregates.
MAX_RAW_HOURS = 168


def locate(db: Session) -> tuple[dict[str, dict], dict[str, dict]]:
    """Where each MAC and IP is plugged in: access ports win over uplinks,
    where a MAC is only seen in transit."""
    uplinks = {(p.switch_id, p.name) for p in db.query(SwitchPort).filter(SwitchPort.is_uplink.is_(True))}
    ports = {(p.switch_id, p.name): p for p in db.query(SwitchPort)}
    names = dict(db.query(Switch.id, Switch.name))
    by_mac: dict[str, dict] = {}
    for m in db.query(MacEntry):
        key = (m.switch_id, m.port_name)
        port = ports.get(key)
        place = {
            "switch_id": m.switch_id,
            "switch_name": names.get(m.switch_id),
            "port": m.port_name,
            "description": port.description if port else None,
            "device": port.connected_device_name if port else None,
            "uplink": key in uplinks,
        }
        mac = norm_mac(m.mac_address)
        if mac not in by_mac or (by_mac[mac]["uplink"] and not place["uplink"]):
            by_mac[mac] = place
    by_ip = {
        p.connected_device_ip: {
            "switch_id": p.switch_id,
            "switch_name": names.get(p.switch_id),
            "port": p.name,
            "description": p.description,
            "device": p.connected_device_name,
            "uplink": False,
        }
        for p in ports.values()
        if p.connected_device_ip and not p.is_uplink
    }
    return by_mac, by_ip


@dataclass
class Scope:
    """What part of the traffic to look at. Empty fields mean everything."""

    switch_id: Optional[int] = None
    interface: Optional[SflowInterface] = None
    direction: str = "both"  # of the interface: in | out | both
    site_id: Optional[int] = None
    vlan: Optional[int] = None  # 0 = untagged
    service: Optional[str] = None  # AppNames.key()
    ip: Optional[str] = None
    peer: Optional[str] = None  # the other end of a conversation with ip


@dataclass
class Period:
    """Time range and the aggregates that still have it."""

    since: datetime
    until: datetime
    flow: Any
    resolution: int
    size: int  # seconds of each chart bucket

    @classmethod
    def of(cls, db: Session, since: datetime, until: datetime, now: datetime, size: Optional[int] = None) -> "Period":
        s = db.get(AutomationSettings, 1)
        hours = (until - since).total_seconds() / 3600

        def kept(days: Optional[int]) -> bool:
            return not days or since >= now - timedelta(days=days)

        if hours <= MAX_RAW_HOURS and kept(s and s.flow_retention_days):
            flow, resolution = FlowRecord, 60
        elif hours <= MAX_RAW_HOURS and kept(s and s.flow_5m_retention_days):
            flow, resolution = FlowRollup, 300
        else:
            flow, resolution = FlowRollup, 3600
        size = size or (60 if hours <= 1 else bucket_seconds_for(ceil(hours)))
        return cls(since, until, flow, resolution, max(size, resolution))

    def rows(self, db: Session):
        q = db.query(self.flow).filter(self.flow.bucket >= self.since, self.flow.bucket < self.until)
        return q if self.flow is FlowRecord else q.filter(FlowRollup.resolution == self.resolution)


class Sites:
    """Site of a host: the one of its registered network, or else of the
    switch where it is plugged in."""

    def __init__(self, db: Session, networks: NetworkNames, places: tuple[dict, dict]):
        self.networks, (self.by_mac, self.by_ip) = networks, places
        self.of_switch = dict(db.query(Switch.id, Switch.site_id))
        self.names = dict(db.query(Site.id, Site.name))

    def find(self, ip: str, mac: Optional[str]) -> Optional[int]:
        network = self.networks.find(ip)
        if network and network["site_id"]:
            return network["site_id"]
        place = self.by_ip.get(ip) or self.by_mac.get(mac or "")
        return self.of_switch.get(place["switch_id"]) if place and not place["uplink"] else None

    def group(self, ip: str, mac: Optional[str]) -> tuple[str, str]:
        site_id = self.find(ip, mac)
        if site_id:
            return str(site_id), self.names[site_id]
        try:
            public = ipaddress.ip_address(ip).is_global
        except ValueError:
            return "unknown", "Não identificado"
        return ("internet", "Internet") if public else ("unknown", "Não identificado")


def _host_totals(q, flow) -> list[tuple[str, Optional[str], int, int]]:
    """(ip, mac, sent, received) of every host."""
    totals: dict[str, list] = {}
    for n, (ip, mac) in enumerate(((flow.src_ip, flow.src_mac), (flow.dst_ip, flow.dst_mac))):
        for value, seen_mac, size in q.with_entities(ip, func.max(mac), func.sum(flow.bytes)).group_by(ip):
            row = totals.setdefault(value, [None, 0, 0])
            row[0] = row[0] or seen_mac
            row[1 + n] += int(size)
    return [(ip, *row) for ip, row in totals.items()]


def _scoped(db: Session, period: Period, scope: Scope, apps: AppNames, sites: Sites):
    """Flows of the period, each packet once: across the network, or within
    one switch when it or one of its links is selected."""
    flow, q = period.flow, period.rows(db)
    if scope.interface:
        i = scope.interface
        sides = {"in": [flow.input_if], "out": [flow.output_if]}.get(scope.direction, [flow.input_if, flow.output_if])
        q = q.filter(flow.agent_ip == i.agent_ip, or_(*(side == i.if_index for side in sides)), flow.counted_switch.is_(True))
    elif scope.switch_id:
        q = q.filter(flow.switch_id == scope.switch_id, flow.counted_switch.is_(True))
    else:
        q = q.filter(flow.counted.is_(True))
    if scope.vlan is not None:
        q = q.filter(flow.vlan == scope.vlan if scope.vlan else flow.vlan.is_(None))
    if scope.service:
        q = q.filter(apps.condition(flow, scope.service))
    if scope.ip and scope.peer:
        q = q.filter(or_(and_(flow.src_ip == scope.ip, flow.dst_ip == scope.peer), and_(flow.src_ip == scope.peer, flow.dst_ip == scope.ip)))
    elif scope.ip:
        q = q.filter(or_(flow.src_ip == scope.ip, flow.dst_ip == scope.ip))
    if scope.site_id:
        members = [ip for ip, mac, _, _ in _host_totals(q, flow) if sites.find(ip, mac) == scope.site_id]
        q = q.filter(or_(flow.src_ip.in_(members), flow.dst_ip.in_(members)))
    return q


def _measured(db: Session, period: Period, scope: Scope) -> Optional[int]:
    """Volume of the selected link by its counters, which are not sampled."""
    t = InterfaceTraffic
    column = {"in": t.in_bytes, "out": t.out_bytes}.get(scope.direction, t.in_bytes + t.out_bytes)
    total = (
        db.query(func.sum(column))
        .filter(t.interface_id == scope.interface.id, t.resolution == period.resolution, t.bucket >= period.since, t.bucket < period.until)
        .scalar()
    )
    return int(total) if total is not None else None


def scan_suspects(db: Session, since: datetime, until: datetime) -> list[dict[str, Any]]:
    """Hosts reaching many services (port scan) or many hosts on one service
    (sweep). Sampling hides small scans, so this only catches loud ones."""
    base = (FlowRecord.bucket >= since, FlowRecord.bucket < until, FlowRecord.protocol.in_((6, 17)))
    ports = (
        db.query(FlowRecord.src_ip, func.count(distinct(FlowRecord.service_port)))
        .filter(*base)
        .group_by(FlowRecord.src_ip)
        .having(func.count(distinct(FlowRecord.service_port)) >= SCAN_PORTS)
        .all()
    )
    sweeps = (
        db.query(FlowRecord.src_ip, FlowRecord.service_port, func.count(distinct(FlowRecord.dst_ip)))
        .filter(*base, FlowRecord.service_port.notin_(WEB_PORTS))
        .group_by(FlowRecord.src_ip, FlowRecord.service_port)
        .having(func.count(distinct(FlowRecord.dst_ip)) >= SWEEP_HOSTS)
        .all()
    )
    found = [{"ip": ip, "kind": "ports", "count": n, "port": None} for ip, n in ports]
    found += [{"ip": ip, "kind": "hosts", "count": n, "port": port} for ip, port, n in sweeps if ip not in {f["ip"] for f in found}]
    return [f for f in found if f["ip"] != "outros"]


def flow_findings(db: Session, now: datetime) -> list[dict[str, Any]]:
    findings = sflow_findings(db, now)
    for s in scan_suspects(db, now - timedelta(hours=1), now):
        if s["kind"] == "ports":
            title = f"Possível varredura de portas a partir de {s['ip']}"
            detail = f"Acessou {s['count']} serviços diferentes na última hora."
        else:
            title = f"Possível varredura de rede a partir de {s['ip']}"
            detail = f"Contatou {s['count']} hosts em {AppNames(db).label(6, s['port'])} na última hora."
        findings.append(
            {
                "severity": "warning",
                "category": "flow-scan",
                "title": title,
                "detail": detail,
                "action": "Confirme se é um scanner autorizado ou inventário; se não for, isole a porta do host.",
                "ip": s["ip"],
            }
        )
    return findings


def _mac_of(q, flow, ip: str) -> Optional[str]:
    """The MAC an IP was seen with, as sender or as receiver."""
    return (
        q.filter(flow.src_ip == ip).with_entities(func.max(flow.src_mac)).scalar()
        or q.filter(flow.dst_ip == ip).with_entities(func.max(flow.dst_mac)).scalar()
    )


COMPARE = {"day": timedelta(days=1), "week": timedelta(days=7)}


def _floor(moment: datetime, size: int) -> datetime:
    return datetime.utcfromtimestamp(timegm(moment.timetuple()) // size * size)


def build_flow_overview(
    db: Session,
    hours: int = 24,
    scope: Scope = Scope(),
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    compare: str = "previous",
) -> dict[str, Any]:
    now = datetime.utcnow()
    if start and end:
        # Whole chart buckets, so the first and last bars are not cut.
        size = Period.of(db, start, end, now).size
        period = Period.of(db, _floor(start, size), _floor(end + timedelta(seconds=size - 1), size), now, size)
    else:
        period = Period.of(db, now - timedelta(hours=hours), now, now)
    since, until, flow, size = period.since, period.until, period.flow, period.size
    span = until - since
    if COMPARE.get(compare, timedelta(0)) < span:
        compare = "previous"  # the days would overlap
    shift = COMPARE.get(compare) or timedelta(seconds=ceil(span.total_seconds() / size) * size)
    before = Period.of(db, since - shift, until - shift, now, size)

    apps, networks = AppNames(db), NetworkNames(db)
    by_mac, by_ip = locate(db)
    sites = Sites(db, networks, (by_mac, by_ip))
    q, ref = _scoped(db, period, scope, apps, sites), _scoped(db, before, scope, apps, sites)

    def size_of(f):
        return func.coalesce(func.sum(f.bytes), 0)

    old = before.flow
    total_bytes, old_bytes = size_of(flow), size_of(old)
    total_packets = func.coalesce(func.sum(flow.packets), 0)

    bytes_, packets, samples = q.with_entities(total_bytes, total_packets, func.coalesce(func.sum(flow.samples), 0)).one()
    previous = int(ref.with_entities(old_bytes).scalar())
    oldest = db.query(func.min(old.bucket)).filter(*([] if old is FlowRecord else [old.resolution == before.resolution])).scalar()
    hosts = q.filter(flow.src_ip != "outros").with_entities(func.count(distinct(flow.src_ip))).scalar()

    def where(ip_value: str, mac: Optional[str]) -> Optional[dict]:
        place = by_ip.get(ip_value) or (by_mac.get(mac) if mac else None)
        return None if place is None or place["uplink"] else place

    def by_app(query, f):
        """Volume and packets of each application: ports of one rule together."""
        out: dict[str, dict] = {}
        for p, port, b, n in query.with_entities(f.protocol, f.service_port, func.sum(f.bytes), func.sum(f.packets)).group_by(f.protocol, f.service_port):
            key = apps.key(p, port)
            label = "Outros e não IP" if p is None and f is FlowRollup else apps.label(p, port)
            row = out.setdefault(key, {"key": key, "label": label, "bytes": 0, "packets": 0})
            row["bytes"] += int(b)
            row["packets"] += int(n)
        return out

    old_apps = by_app(ref, old)
    service_rows = sorted(by_app(q, flow).values(), key=lambda r: -r["bytes"])
    for r in service_rows:
        r["previous"] = old_apps.get(r["key"], {}).get("bytes", 0)
    top_services = service_rows[:TIMELINE_SERIES]
    top_keys = {r["key"] for r in top_services}

    to_mbps = 8 / size / 1e6
    last = until - timedelta(microseconds=1)
    timeline = {t: {"t": t, **{k: 0.0 for k in top_keys}, "other": 0.0, "reference": 0.0} for t in _bucket_range(since, last, size)}
    for t, p, port, b in q.with_entities(_bucket_col(flow.bucket, size).label("t"), flow.protocol, flow.service_port, total_bytes).group_by(
        "t", flow.protocol, flow.service_port
    ):
        row = timeline.get(int(t))
        if row is not None:
            key = apps.key(p, port)
            row[key if key in top_keys else "other"] += float(b) * to_mbps
    for t, b in ref.with_entities(_bucket_col(old.bucket, size).label("t"), old_bytes).group_by("t"):
        row = timeline.get(int(t) + int(shift.total_seconds()))
        if row is not None:
            row["reference"] += float(b) * to_mbps

    def ranked(side: str):
        other = "dst" if side == "src" else "src"
        column = getattr(flow, f"{side}_ip")
        rows = (
            q.filter(column != "outros")
            .with_entities(column, func.max(getattr(flow, f"{side}_mac")), total_bytes, total_packets, func.count(distinct(getattr(flow, f"{other}_ip"))))
            .group_by(column)
            .order_by(total_bytes.desc())
            .limit(TOP)
            .all()
        )
        old_column = getattr(old, f"{side}_ip")
        past = dict(ref.filter(old_column.in_([r[0] for r in rows])).with_entities(old_column, old_bytes).group_by(old_column).all())
        return [
            {"ip": value, "bytes": int(b), "previous": int(past.get(value, 0)), "packets": int(n), "peers": peers,
             "location": where(value, mac), "network": networks.find(value)}
            for value, mac, b, n, peers in rows
        ]

    def by_site(totals) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for ip_value, mac, sent, received in totals:
            if ip_value == "outros":
                continue
            key, name = sites.group(ip_value, mac)
            row = out.setdefault(key, {"key": key, "name": name, "sent": 0, "received": 0})
            row["sent"] += sent
            row["received"] += received
        return out

    totals = _host_totals(q, flow)
    old_sites = by_site(_host_totals(ref, old))
    site_rows = sorted(by_site(totals).values(), key=lambda r: -(r["sent"] + r["received"]))
    for r in site_rows:
        past = old_sites.get(r["key"], {"sent": 0, "received": 0})
        r["previous"] = past["sent"] + past["received"]
    busiest = sorted((t for t in totals if t[0] != "outros"), key=lambda t: -(t[2] + t[3]))[:RADAR_HOSTS]
    radar = [
        {"ip": value, "bytes": sent + received, "sent": sent, "received": received, "location": where(value, mac), "network": networks.find(value)}
        for value, mac, sent, received in busiest
    ]

    def talks(query, f):
        pair = (func.least(f.src_ip, f.dst_ip).label("a"), func.greatest(f.src_ip, f.dst_ip).label("b"))
        return query.filter(f.src_ip != "outros").with_entities(*pair, f.protocol, f.service_port, size_of(f)).group_by("a", "b", f.protocol, f.service_port)

    conversations = [
        {"a": a, "b": b, "service": apps.label(p, port), "service_key": apps.key(p, port), "port": (p, port), "bytes": int(n)}
        for a, b, p, port, n in talks(q, flow).order_by(total_bytes.desc()).limit(TOP)
    ]
    ends = {c[side] for c in conversations for side in ("a", "b")}
    past_talks = {(a, b, p, port): int(n) for a, b, p, port, n in talks(ref.filter(old.src_ip.in_(ends), old.dst_ip.in_(ends)), old)}
    for c in conversations:
        c["previous"] = past_talks.get((c["a"], c["b"], *c.pop("port")), 0)

    old_vlans = dict(ref.with_entities(old.vlan, old_bytes).group_by(old.vlan).all())
    vlans = q.with_entities(flow.vlan, total_bytes).group_by(flow.vlan).order_by(total_bytes.desc()).limit(TOP).all()

    switch_names = dict(db.query(Switch.id, Switch.name))
    exporters = (
        period.rows(db)
        .filter(
            flow.counted_switch.is_(True),
            *([flow.agent_ip == scope.interface.agent_ip] if scope.interface else [flow.switch_id == scope.switch_id] if scope.switch_id else []),
        )
        .with_entities(flow.agent_ip, flow.switch_id, func.max(flow.bucket), func.max(flow.sampling_rate), total_bytes)
        .group_by(flow.agent_ip, flow.switch_id)
        .order_by(total_bytes.desc())
        .all()
    )

    sources, destinations = ranked("src"), ranked("dst")
    names = host_names(db, {h["ip"] for h in (*sources, *destinations, *radar)} | ends | {scope.ip, scope.peer})
    for h in (*sources, *destinations, *radar):
        h["name"] = names.get(h["ip"]) or (h["location"] or {}).get("device")
    for c in conversations:
        c["a_name"], c["b_name"] = names.get(c["a"]), names.get(c["b"])

    link = scope.interface
    return {
        "since": since,
        "until": until,
        "bucket_seconds": size,
        "generated_at": now,
        "compare": {
            "mode": compare,
            "since": before.since,
            "until": before.until,
            # The past may be older than the collection, or no longer kept.
            "complete": oldest is not None and oldest <= before.since + timedelta(seconds=max(size, 600)),
            "aggregated": old is FlowRollup,
        },
        "totals": {"bytes": int(bytes_), "packets": int(packets), "samples": int(samples), "hosts": hosts, "previous_bytes": previous},
        "services": service_rows[:TOP],
        "timeline_series": [{"key": r["key"], "label": r["label"]} for r in top_services],
        "timeline": list(timeline.values()),
        "top_sources": sources,
        "top_destinations": destinations,
        "hosts": radar,
        "sites": site_rows[:TOP],
        "conversations": conversations,
        "vlans": [{"vlan": v, "bytes": int(b), "previous": int(old_vlans.get(v, 0))} for v, b in vlans],
        "exporters": [
            {
                "agent_ip": agent,
                "switch_id": sid,
                "switch_name": switch_names.get(sid),
                "last_seen": last_seen,
                "sampling_rate": rate,
                "bytes": int(b),
            }
            for agent, sid, last_seen, rate, b in exporters
        ],
        "suspects": [] if start else scan_suspects(db, max(since, now - timedelta(hours=24)), now),
        "aggregated": flow is FlowRollup,
        "network": networks.find(scope.ip) if scope.ip else None,
        "location": where(scope.ip, _mac_of(q, flow, scope.ip)) if scope.ip else None,
        "ip_name": names.get(scope.ip),
        "peer_name": names.get(scope.peer),
        "service_label": next((r["label"] for r in service_rows if r["key"] == scope.service), scope.service),
        "link": link and {
            "id": link.id,
            "name": link.name or f"ifIndex {link.if_index}",
            "switch_name": next((s.name for s in db.query(Switch).filter(Switch.ip_address == link.agent_ip)), link.agent_ip),
            "speed_bps": link.speed_bps,
            "measured_bytes": _measured(db, period, scope),
        },
    }
