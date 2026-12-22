"""Who depends on whom, one row per conversation and local day. Built from the
per-minute data, before the rollups drop the small conversations."""

import ipaddress
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.capacity.days import _start, local_day
from app.database import SessionLocal
from app.detection.baseline import get_settings as detection_settings
from app.models import DependencySettings, FlowRecord, KnownNetwork, RollupState

STATE = 86400  # row of rollup_state; the collector moves it back on late minutes
SETTLE = timedelta(minutes=2)
INTERNET = "internet"
DYNAMIC = 49152  # ports from here on change at every connection
MAX_ATTEMPTS = 100  # unanswered tries kept per client and day, so a scan stays small

_PRIVATE = [
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "127.0.0.0/8", "192.0.2.0/24",
    "198.51.100.0/24", "203.0.113.0/24", "fc00::/7", "fe80::/10",
]
_IGNORED = ["224.0.0.0/4", "255.255.255.255/32", "0.0.0.0/8", "ff00::/8", "::/128"]  # multicast and broadcast

# ACK without RST, or data: the service answered. Only SYN or refusals: a try.
_DAY = f"""
WITH base AS MATERIALIZED (
    SELECT f.*, CASE WHEN f.service_port IS NULL THEN f.src_ip <= f.dst_ip ELSE f.to_service END AS forward,
        coalesce(i.role_manual, i.role_auto) = 'access' AS at_port,
        CASE WHEN f.service_port >= {DYNAMIC} AND NOT EXISTS (
            SELECT 1 FROM app_rules r WHERE f.service_port BETWEEN r.port_from AND r.port_to AND coalesce(r.protocol, f.protocol) = f.protocol
        ) THEN {DYNAMIC} ELSE f.service_port END AS port
    FROM flow_records f LEFT JOIN sflow_interfaces i ON i.agent_ip = f.agent_ip AND i.if_index = f.input_if
    WHERE f.bucket >= :since AND f.bucket < :until AND f.counted AND f.protocol IS NOT NULL
        AND f.src_ip <> 'outros' AND f.dst_ip <> 'outros' AND (f.service_port IS NULL OR f.to_service IS NOT NULL)
), ips AS MATERIALIZED (
    SELECT ip, NOT ip::inet <<= ANY(CAST(:inside AS cidr[])) AS public, ip::inet <<= ANY(CAST(:ignored AS cidr[])) AS ignored
    FROM (SELECT src_ip AS ip FROM base UNION SELECT dst_ip FROM base) x
), pairs AS (
    SELECT CASE WHEN c.public THEN '{INTERNET}' ELSE c.ip END AS client, s.ip AS server, s.public AS far,
        b.protocol, b.port, sum(b.bytes) AS bytes, sum(b.packets) AS packets, sum(b.samples) AS samples, max(b.sampling_rate) AS rate,
        b.protocol = 6 AND NOT coalesce(bool_or(b.tcp_flags IS NULL OR b.tcp_flags & 20 = 16 OR b.tcp_flags & 8 = 8), FALSE) AS attempt,
        max(b.vlan) FILTER (WHERE b.at_port AND b.forward AND NOT c.public) AS client_vlan,
        max(b.vlan) FILTER (WHERE b.at_port AND NOT b.forward AND NOT s.public) AS server_vlan,
        max(CASE WHEN b.forward THEN b.src_mac ELSE b.dst_mac END) FILTER (WHERE NOT c.public) AS client_mac,
        max(CASE WHEN b.forward THEN b.dst_mac ELSE b.src_mac END) FILTER (WHERE NOT s.public) AS server_mac,
        min(b.bucket) AS first_seen, max(b.bucket) AS last_seen
    FROM base b
    JOIN ips c ON c.ip = CASE WHEN b.forward THEN b.src_ip ELSE b.dst_ip END
    JOIN ips s ON s.ip = CASE WHEN b.forward THEN b.dst_ip ELSE b.src_ip END
    WHERE NOT c.ignored AND NOT s.ignored AND NOT (c.public AND s.public)
    GROUP BY 1, 2, 3, 4, 5
), ranked AS (
    SELECT *, row_number() OVER (PARTITION BY client, far, attempt ORDER BY samples DESC, bytes DESC, server, port) AS place FROM pairs
)
INSERT INTO dependency_days (day, client, server, protocol, service_port, bytes, packets, samples, rate, attempt,
    client_vlan, server_vlan, client_mac, server_mac, first_seen, last_seen)
SELECT :day, client, CASE WHEN far AND place > :detail THEN '{INTERNET}' ELSE server END AS target, protocol, port,
    sum(bytes), sum(packets), sum(samples), max(rate), attempt, max(client_vlan), max(server_vlan), max(client_mac), max(server_mac),
    min(first_seen), max(last_seen)
FROM ranked WHERE NOT attempt OR place <= {MAX_ATTEMPTS}
GROUP BY client, target, protocol, port, attempt
"""


def get_settings(db: Session) -> DependencySettings:
    row = db.get(DependencySettings, 1)
    if row is None:
        row = DependencySettings(id=1)
        db.add(row)
        db.commit()
    return row


def _networks(db: Session) -> tuple[list[str], list[str]]:
    known = [ipaddress.ip_network(cidr) for (cidr,) in db.query(KnownNetwork.cidr)]
    broadcast = [f"{n.broadcast_address}/32" for n in known if n.version == 4 and n.prefixlen < 31]
    return _PRIVATE + [str(n) for n in known], _IGNORED + broadcast


def run_dependencies(now: Optional[datetime] = None) -> None:
    """Redo the days touched since the last run, up to the last full hour."""
    end = (now or datetime.utcnow()) - SETTLE
    end = end.replace(minute=0, second=0, microsecond=0)
    db = SessionLocal()
    try:
        detail = get_settings(db).internet_detail
        zone = ZoneInfo(detection_settings(db).timezone)
        while True:
            # Locked so late minutes from the collector are never missed.
            state = db.get(RollupState, STATE, with_for_update=True, populate_existing=True)
            if state is None:
                first = db.query(FlowRecord.bucket).order_by(FlowRecord.bucket).limit(1).scalar()
                if first is None:
                    return
                state = RollupState(resolution=STATE, done_until=first)
                db.add(state)
            if state.done_until >= end:
                return
            day = local_day(state.done_until, zone)
            until = min(end, _start(day + timedelta(days=1), zone))
            inside, ignored = _networks(db)
            db.execute(text("DELETE FROM dependency_days WHERE day = :day"), {"day": day})
            db.execute(text(_DAY), {"day": day, "since": _start(day, zone), "until": until, "inside": inside, "ignored": ignored, "detail": detail})
            state.done_until = until
            db.commit()
    finally:
        db.close()
