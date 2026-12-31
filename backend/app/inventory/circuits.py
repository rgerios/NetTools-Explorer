"""Links bought from operators, next to what was measured on them."""

from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.capacity.links import links_usage
from app.inventory.assets import _deadline, get_settings
from app.models import Circuit, PingSample, PingTarget, SflowInterface, Site

FIELDS = ("id", "provider", "cid", "kind", "status", "site_id", "down_mbps", "up_mbps", "monthly_cost", "contract_until", "public_ips", "support", "notes", "interface_id", "ping_target_id")
DAYS = 30


def _pings(db: Session, ids: set[int], now: datetime) -> dict[int, dict[str, Any]]:
    out = {}
    rows = db.query(PingSample.target_id, func.count(), func.count(PingSample.latency_ms), func.avg(PingSample.latency_ms), func.min(PingSample.recorded_at)).filter(
        PingSample.target_id.in_(ids), PingSample.recorded_at >= now - timedelta(days=DAYS)).group_by(PingSample.target_id)
    names = dict(db.query(PingTarget.id, PingTarget.name).filter(PingTarget.id.in_(ids)).all())
    for target, total, answered, latency, since in rows:
        last = db.query(PingSample).filter_by(target_id=target).order_by(PingSample.recorded_at.desc()).first()
        out[target] = {"name": names[target], "answered_pct": 100 * answered / total, "avg_ms": latency, "since": since, "last_at": last.recorded_at, "last_ms": last.latency_ms}
    return out


def circuits(db: Session, now: Optional[datetime] = None, today: Optional[date] = None) -> dict[str, Any]:
    now, today = now or datetime.utcnow(), today or date.today()
    days = get_settings(db).expiry_days
    rows = db.query(Circuit).order_by(Circuit.status, Circuit.provider, Circuit.cid).all()
    measured = links_usage(db, DAYS, now)
    links = {x["id"]: x for x in measured["links"]}
    pings = _pings(db, {c.ping_target_id for c in rows if c.ping_target_id}, now)
    out = []
    for c in rows:
        link, usage = links.get(c.interface_id), None
        if link:
            sides = {}
            # What enters the interface comes from the operator.
            for side, label, bought in (("in", "down", c.down_mbps), ("out", "up", c.up_mbps)):
                p95 = link["sides"][side]["p95_bps"]
                sides[label] = {"p95_bps": p95, "peak_bps": link["sides"][side]["peak_bps"], "pct": 100 * p95 / (bought * 1e6) if bought else None}
            usage = {"interface": f"{link['switch_name']} {link['name']}", "since": link["since"], **sides}
        out.append({f: getattr(c, f) for f in FIELDS} | {"contract": _deadline(c.contract_until, today, days), "usage": usage, "ping": pings.get(c.ping_target_id)})
    active = [c for c in rows if c.status == "active"]
    return {
        "circuits": out, "days": DAYS, "limit_pct": measured["limit_pct"], "monthly_cost": sum(c.monthly_cost or 0 for c in active), "without_cost": sum(c.monthly_cost is None for c in active),
        "sites": {i: n for i, n in db.query(Site.id, Site.name).order_by(Site.name)},
        "interfaces": [{"id": x["id"], "name": f"{x['switch_name']} {x['name']}"} for x in links.values()] + [
            {"id": i.id, "name": f"{i.agent_ip} {i.name or i.if_index}"} for i in db.query(SflowInterface).filter(SflowInterface.id.in_({c.interface_id for c in rows if c.interface_id} - links.keys()))],
        "targets": [{"id": i, "name": n} for i, n in db.query(PingTarget.id, PingTarget.name).order_by(PingTarget.name)],
    }
