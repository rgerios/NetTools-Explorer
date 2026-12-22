"""Traffic analysis over the per-minute and hourly sFlow aggregates."""

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import distinct, func, literal, or_
from sqlalchemy.orm import Session

from app.analytics.environment import _bucket_col, _bucket_range, bucket_seconds_for
from app.flows.inventory import NetworkNames, norm_mac
from app.flows.monitoring import sflow_findings
from app.models import FlowRecord, FlowRollup, MacEntry, Switch, SwitchPort

SERVICES = {
    20: "FTP", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 67: "DHCP", 68: "DHCP",
    80: "HTTP", 88: "Kerberos", 104: "DICOM", 110: "POP3", 123: "NTP", 135: "RPC", 137: "NetBIOS",
    138: "NetBIOS", 139: "NetBIOS", 143: "IMAP", 161: "SNMP", 162: "SNMP", 389: "LDAP", 443: "HTTPS",
    445: "SMB", 514: "Syslog", 587: "SMTP", 636: "LDAPS", 993: "IMAPS", 1433: "SQL Server",
    1521: "Oracle", 1812: "RADIUS", 3268: "LDAP GC", 3306: "MySQL", 3389: "RDP", 5060: "SIP",
    5061: "SIP TLS", 5432: "PostgreSQL", 5900: "VNC", 6343: "sFlow", 8080: "HTTP alt", 8443: "HTTPS alt",
    9100: "Impressão",
}
PROTOCOLS = {1: "ICMP", 2: "IGMP", 6: "TCP", 17: "UDP", 47: "GRE", 50: "ESP", 58: "ICMPv6", 89: "OSPF", 112: "VRRP"}
WEB_PORTS = {53, 80, 123, 443, 8080, 8443}
TOP = 10
RADAR_HOSTS = 45
TIMELINE_SERIES = 5
SCAN_PORTS = 25
SWEEP_HOSTS = 40
# Longer periods read the hourly aggregates.
MAX_RAW_HOURS = 168


def service_label(protocol: Optional[int], port: Optional[int]) -> str:
    if port is not None and protocol in (6, 17):
        name = SERVICES.get(port)
        proto = PROTOCOLS[protocol]
        return f"{name} ({proto} {port})" if name else f"{proto} {port}"
    if protocol is None:
        return "Não IP"
    return PROTOCOLS.get(protocol, f"Protocolo {protocol}")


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


def _filtered(db: Session, flow, since: datetime, until: datetime, switch_id: Optional[int], ip: Optional[str]):
    """Flows of the period, each packet once: across the network, or within
    one switch when it is selected."""
    q = db.query(flow).filter(flow.bucket >= since, flow.bucket < until)
    if flow is FlowRollup:
        q = q.filter(flow.resolution == 3600)
    if switch_id:
        q = q.filter(flow.switch_id == switch_id, flow.counted_switch.is_(True))
    else:
        q = q.filter(flow.counted.is_(True))
    if ip:
        q = q.filter(or_(flow.src_ip == ip, flow.dst_ip == ip))
    return q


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
            detail = f"Contatou {s['count']} hosts em {service_label(6, s['port'])} na última hora."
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


def build_flow_overview(db: Session, hours: int, switch_id: Optional[int] = None, ip: Optional[str] = None) -> dict[str, Any]:
    now = datetime.utcnow()
    since = now - timedelta(hours=hours)
    size = 60 if hours <= 1 else bucket_seconds_for(hours)
    flow = FlowRecord if hours <= MAX_RAW_HOURS else FlowRollup
    q = _filtered(db, flow, since, now, switch_id, ip)
    total_bytes = func.coalesce(func.sum(flow.bytes), 0)
    total_packets = func.coalesce(func.sum(flow.packets), 0)

    bytes_, packets, samples = q.with_entities(total_bytes, total_packets, func.coalesce(func.sum(flow.samples), 0)).one()
    previous = _filtered(db, flow, since - timedelta(hours=hours), since, switch_id, ip).with_entities(total_bytes).scalar()
    hosts = q.filter(flow.src_ip != "outros").with_entities(func.count(distinct(flow.src_ip))).scalar()

    by_mac, by_ip = locate(db)
    networks = NetworkNames(db)

    def where(ip_value: str, mac: Optional[str]) -> Optional[dict]:
        place = by_ip.get(ip_value) or (by_mac.get(mac) if mac else None)
        return None if place is None or place["uplink"] else place

    services = q.with_entities(flow.protocol, flow.service_port, total_bytes, total_packets).group_by(
        flow.protocol, flow.service_port
    ).order_by(total_bytes.desc()).all()
    service_rows = [
        {"key": f"{p}-{port}", "label": "Outros e não IP" if p is None and flow is FlowRollup else service_label(p, port), "bytes": int(b), "packets": int(n)} for p, port, b, n in services
    ]
    top_services = service_rows[:TIMELINE_SERIES]
    top_keys = {(r["key"]) for r in top_services}

    timeline_rows = (
        q.with_entities(_bucket_col(flow.bucket, size).label("t"), flow.protocol, flow.service_port, total_bytes)
        .group_by("t", flow.protocol, flow.service_port)
        .all()
    )
    to_mbps = 8 / size / 1e6
    timeline = {t: {"t": t, **{k: 0.0 for k in top_keys}, "other": 0.0} for t in _bucket_range(since, now, size)}
    for t, p, port, b in timeline_rows:
        row = timeline.get(int(t))
        if row is not None:
            key = f"{p}-{port}"
            row[key if key in top_keys else "other"] += float(b) * to_mbps

    def ranked(column, mac_column):
        rows = (
            q.filter(column != "outros")
            .with_entities(column, func.max(mac_column), total_bytes, total_packets, func.count(distinct(flow.dst_ip if column is flow.src_ip else flow.src_ip)))
            .group_by(column)
            .order_by(total_bytes.desc())
            .limit(TOP)
            .all()
        )
        return [
            {"ip": value, "bytes": int(b), "packets": int(n), "peers": peers, "location": where(value, mac), "network": networks.find(value)}
            for value, mac, b, n, peers in rows
        ]

    def radar_hosts():
        """Busiest hosts with both directions added up, for the bubble chart."""
        out = q.with_entities(
            flow.src_ip.label("ip"), flow.src_mac.label("mac"), flow.bytes.label("sent"), literal(0).label("received")
        )
        into = q.with_entities(flow.dst_ip, flow.dst_mac, literal(0), flow.bytes)
        both = out.union_all(into).subquery()
        host, mac_col, sent, received = both.c
        total = func.sum(sent + received)
        rows = (
            db.query(host, func.max(mac_col), total, func.sum(sent))
            .filter(host != "outros")
            .group_by(host)
            .order_by(total.desc())
            .limit(RADAR_HOSTS)
            .all()
        )
        return [
            {"ip": value, "bytes": int(b), "sent": int(s), "received": int(b) - int(s), "location": where(value, mac), "network": networks.find(value)}
            for value, mac, b, s in rows
        ]

    pair = (
        func.least(flow.src_ip, flow.dst_ip).label("a"),
        func.greatest(flow.src_ip, flow.dst_ip).label("b"),
    )
    conversations = (
        q.filter(flow.src_ip != "outros")
        .with_entities(*pair, flow.protocol, flow.service_port, total_bytes)
        .group_by("a", "b", flow.protocol, flow.service_port)
        .order_by(total_bytes.desc())
        .limit(TOP)
        .all()
    )
    vlans = q.with_entities(flow.vlan, total_bytes).group_by(flow.vlan).order_by(total_bytes.desc()).limit(TOP).all()

    names = dict(db.query(Switch.id, Switch.name))
    exporters = (
        db.query(
            flow.agent_ip,
            flow.switch_id,
            func.max(flow.bucket),
            func.max(flow.sampling_rate),
            total_bytes,
        )
        .filter(flow.bucket >= since, flow.counted_switch.is_(True), *([flow.resolution == 3600] if flow is FlowRollup else []))
        .group_by(flow.agent_ip, flow.switch_id)
        .order_by(total_bytes.desc())
        .all()
    )

    return {
        "hours": hours,
        "bucket_seconds": size,
        "generated_at": now,
        "totals": {"bytes": int(bytes_), "packets": int(packets), "samples": int(samples), "hosts": hosts, "previous_bytes": int(previous or 0)},
        "services": service_rows[:TOP],
        "timeline_series": [{"key": r["key"], "label": r["label"]} for r in top_services],
        "timeline": list(timeline.values()),
        "top_sources": ranked(flow.src_ip, flow.src_mac),
        "top_destinations": ranked(flow.dst_ip, flow.dst_mac),
        "hosts": radar_hosts(),
        "conversations": [
            {"a": a, "b": b, "service": service_label(p, port), "bytes": int(n)} for a, b, p, port, n in conversations
        ],
        "vlans": [{"vlan": v, "bytes": int(b)} for v, b in vlans],
        "exporters": [
            {
                "agent_ip": agent,
                "switch_id": sid,
                "switch_name": names.get(sid),
                "last_seen": last,
                "sampling_rate": rate,
                "bytes": int(b),
            }
            for agent, sid, last, rate, b in exporters
        ],
        "suspects": scan_suspects(db, max(since, now - timedelta(hours=24)), now),
        "aggregated": flow is FlowRollup,
        "network": networks.find(ip) if ip else None,
        "location": where(ip, _mac_of(q, flow, ip)) if ip else None,
    }
