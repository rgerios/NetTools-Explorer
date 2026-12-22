"""What the firewalls did with the traffic of an alert, and who was behind it."""

import ctypes
import platform
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.automation import get_settings as get_automation
from app.firewall.collector import get_settings
from app.models import Alert, Firewall

MAX_CONVERSATIONS = 500
MAX_ROWS = 20
MAX_USERS = 10
SERVER_SIDE = ("ddos", "syn-flood", "external-dns")  # rules whose subject receives the traffic


def server_clock_synced() -> Optional[bool]:
    """What the kernel says about NTP, the same inside a container. None when unknown."""
    if platform.system() != "Linux":
        return None
    try:
        timex = (ctypes.c_long * 64)()  # larger than struct timex; modes = 0 only reads
        state = ctypes.CDLL(None, use_errno=True).adjtimex(timex)
        status = ctypes.c_int.from_buffer(timex, 5 * ctypes.sizeof(ctypes.c_long)).value
    except (AttributeError, OSError):
        return None
    return None if state < 0 else not status & 0x40  # STA_UNSYNC


def clock_status(offset: Optional[float], max_skew: int) -> str:
    if offset is None:
        return "unknown"
    if abs(offset) <= max_skew:
        return "ok"
    # Time zones differ by multiples of 15 minutes.
    rest = abs(offset) % 900
    return "timezone" if abs(offset) > 1700 and min(rest, 900 - rest) <= max_skew else "skew"


def _conversations(db: Session, alert: Alert, until: datetime) -> list:
    """Largest ones of the alert, always from client to server."""
    where, params = [], {"since": alert.started_at, "until": until, "limit": MAX_CONVERSATIONS}
    if alert.kind == "traffic":
        for n, link in enumerate(alert.links):
            column = "input_if" if link.metric.startswith("in_") else "output_if"
            where.append(f"(agent_ip = :agent{n} AND {column} = :port{n})")
            params |= {f"agent{n}": link.interface.agent_ip, f"port{n}": link.interface.if_index}
        condition = " OR ".join(where) or "FALSE"
    else:
        scope = alert.evidence.get("scope") or {}
        side, other = ("dst_ip", "src_ip") if alert.kind in SERVER_SIDE else ("src_ip", "dst_ip")
        where = [f"{side} = :subject"]
        params["subject"] = alert.subject
        if scope.get("ports"):
            where.append("service_port = ANY(:ports)")
            params["ports"] = scope["ports"]
        if scope.get("peers"):
            where.append(f"{other} = ANY(:peers)")
            params["peers"] = scope["peers"]
        condition = " AND ".join(where)
    return db.execute(
        text(
            f"""SELECT CASE WHEN to_service IS FALSE THEN dst_ip ELSE src_ip END AS client, CASE WHEN to_service IS FALSE THEN src_ip ELSE dst_ip END AS server,
                protocol, service_port, bool_or(to_service IS NULL), min(bucket), max(bucket) + interval '1 minute', count(*) OVER ()
            FROM flow_records WHERE bucket >= :since AND bucket < :until AND protocol IS NOT NULL AND src_ip <> 'outros' AND ({condition})
            GROUP BY 1, 2, 3, 4 ORDER BY sum(packets) DESC LIMIT :limit"""
        ),
        params,
    ).all()


# Each side of the conversation is compared to the address before and after NAT,
# since the switch may be on either side of the firewall.
_MATCH = """
WITH conv AS (
    SELECT * FROM unnest(CAST(:ids AS int[]), CAST(:clients AS text[]), CAST(:servers AS text[]), CAST(:protocols AS int[]), CAST(:ports AS int[]),
        CAST(:firsts AS timestamp[]), CAST(:lasts AS timestamp[])) AS c(id, client, server, protocol, port, first_at, last_at)
), logs AS MATERIALIZED (
    SELECT c.id AS conv, c.protocol AS conv_protocol, c.port AS conv_port, FALSE AS by_nat_src, l.dst_ip <> c.server AS by_nat_dst, l.*
    FROM conv c JOIN firewall_logs l ON l.src_ip = c.client AND (l.dst_ip = c.server OR l.nat_dst_ip = c.server)
        AND (l.protocol = c.protocol OR l.protocol IS NULL)
    WHERE l.bucket >= :since AND l.started_at <= c.last_at + :tolerance AND l.last_at >= c.first_at - :tolerance
    UNION ALL
    SELECT c.id, c.protocol, c.port, TRUE, l.dst_ip <> c.server, l.*
    FROM conv c JOIN firewall_logs l ON l.nat_src_ip = c.client AND (l.dst_ip = c.server OR l.nat_dst_ip = c.server)
        AND (l.protocol = c.protocol OR l.protocol IS NULL)
    WHERE l.bucket >= :since AND l.started_at <= c.last_at + :tolerance AND l.last_at >= c.first_at - :tolerance
), shared AS (
    SELECT nat_src_ip, count(DISTINCT src_ip) AS hosts FROM logs WHERE by_nat_src GROUP BY nat_src_ip
), ports AS (
    SELECT *, conv_protocol NOT IN (6, 17) OR conv_port IS NOT DISTINCT FROM dst_port OR conv_port IS NOT DISTINCT FROM nat_dst_port AS same_port
    FROM logs
), best AS (
    SELECT *, bool_or(same_port) OVER (PARTITION BY conv) AS exact FROM ports
)
SELECT firewall_id, action, rule, "user", app, same_port, coalesce(clock_ok, FALSE) AS clock_ok, coalesce(s.hosts, 1) AS hosts,
    count(DISTINCT conv) AS conversations, sum(records) AS records, min(started_at) AS first_at, max(last_at) AS last_at,
    count(DISTINCT src_ip) AS sources, min(src_ip) AS src_ip, count(DISTINCT dst_ip) AS targets, min(dst_ip) AS dst_ip,
    min(b.nat_src_ip) AS nat_src_ip, min(nat_dst_ip) AS nat_dst_ip, array_agg(DISTINCT conv) AS convs
FROM best b LEFT JOIN shared s ON b.by_nat_src AND s.nat_src_ip = b.nat_src_ip
WHERE same_port = exact
GROUP BY firewall_id, action, rule, "user", app, same_port, coalesce(clock_ok, FALSE), coalesce(s.hosts, 1)
"""

_USERS = """
SELECT "user", firewall_id, sum(records), max(last_at) FROM firewall_logs
WHERE src_ip = :ip AND "user" IS NOT NULL AND bucket >= :since AND started_at <= :until
GROUP BY "user", firewall_id ORDER BY 3 DESC LIMIT :limit
"""


def _confidence(row) -> tuple[str, list[str]]:
    doubts = []
    if not row.same_port:
        doubts.append("mesmos IPs, mas a porta é outra")
    if row.hosts > 1:
        doubts.append(f"o endereço de NAT é dividido por {row.hosts} hosts")
    if not row.clock_ok:
        doubts.append("o relógio do firewall não é confiável")
    return ("high", "medium", "low")[min(len(doubts), 2)], doubts


def firewall_view(db: Session, alert: Alert, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    settings = get_settings(db)
    tolerance = timedelta(seconds=settings.tolerance_seconds)
    until = min((alert.ended_at or now) + timedelta(minutes=1), now)
    since = alert.started_at - tolerance - timedelta(minutes=1)
    out: dict[str, Any] = {"status": "matched", "rows": [], "users": [], "conversations": 0, "matched": 0, "confidence": None}
    firewalls = {f.id: f for f in db.query(Firewall).filter(Firewall.authorized)}
    if not firewalls:
        return out | {"status": "no-firewall"}
    keep = get_automation(db).firewall_retention_days
    if keep and until < now - timedelta(days=keep):
        return out | {"status": "expired"}
    collected = db.execute(
        text("SELECT EXISTS (SELECT 1 FROM firewall_logs WHERE bucket >= :since AND started_at <= :until)"), {"since": since, "until": until + tolerance}
    ).scalar()
    if not collected:
        return out | {"status": "no-logs"}

    found = _conversations(db, alert, until)
    # The direction is unknown in some records, so both ways are tried.
    tried = [(n, *c[:4], *c[5:7]) for n, c in enumerate(found)] + [(n, c[1], c[0], *c[2:4], *c[5:7]) for n, c in enumerate(found) if c[4]]
    rows = []
    if tried:
        ids, clients, servers, protocols, ports, firsts, lasts = map(list, zip(*tried))
        rows = db.execute(
            text(_MATCH),
            {"ids": ids, "clients": clients, "servers": servers, "protocols": protocols, "ports": ports, "firsts": firsts, "lasts": lasts,
             "since": since, "tolerance": tolerance},
        ).all()
    order = {"high": 0, "medium": 1, "low": 2}
    judged = sorted(((r, *_confidence(r)) for r in rows if r.firewall_id in firewalls), key=lambda j: (order[j[1]], -j[0].conversations, -j[0].records))
    out |= {
        "conversations": found[0][7] if found else 0,
        "checked": len(found),
        "matched": len({c for r, *_ in judged for c in r.convs}),
        "total_rows": len(judged),
        "rows": [
            {
                "firewall": firewalls[r.firewall_id].name,
                "action": r.action,
                "rule": r.rule,
                "user": r.user,
                "app": r.app,
                "confidence": level,
                "doubts": doubts,
                "conversations": r.conversations,
                "records": int(r.records),
                "first_at": r.first_at.isoformat(),
                "last_at": r.last_at.isoformat(),
                "src_ip": r.src_ip if r.sources == 1 else None,
                "sources": r.sources,
                "dst_ip": r.dst_ip if r.targets == 1 else None,
                "targets": r.targets,
                "nat_src_ip": r.nat_src_ip,
                "nat_dst_ip": r.nat_dst_ip,
            }
            for r, level, doubts in judged[:MAX_ROWS]
        ],
    }
    if judged:
        out["confidence"] = judged[0][1]
        return out
    out["status"] = "no-match"
    if alert.subject and alert.kind not in SERVER_SIDE:
        # Says who used the address, not what happened to this traffic.
        seen = db.execute(text(_USERS), {"ip": alert.subject, "since": since, "until": until + tolerance, "limit": MAX_USERS})
        out["users"] = [{"user": u, "firewall": firewalls[f].name, "records": int(n), "last_at": at.isoformat()} for u, f, n, at in seen if f in firewalls]
    return out
