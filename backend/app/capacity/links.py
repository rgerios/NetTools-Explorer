"""How full each link is, and when it reaches the planning limit."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from math import sqrt
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.capacity.days import get_settings, local_day
from app.demo_data import is_demo_address
from app.detection.baseline import get_settings as detection_settings
from app.flows.exporters import switches_by_agent
from app.models import CapacitySettings, InterfaceDay, SflowInterface

SIDES = ("in", "out")
WEEK = 7
BUSY_DAYS = 5  # of a week, so that weekends do not hide the growth
MIN_WEEKS = 4
# The 95th percentile is usually taken from samples of 5 minutes; for longer
# periods that is too much data and the hourly averages are used.
FINE_DAYS = 31
# Two-sided 95% of Student's t, by degrees of freedom.
_T95 = (12.71, 4.30, 3.18, 2.78, 2.57, 2.45, 2.36, 2.31, 2.26, 2.23, 2.20, 2.18, 2.16, 2.14, 2.13, 2.12, 2.11, 2.10, 2.09, 2.09)

_USAGE = """
SELECT t.interface_id, sum(counter_seconds), sum(in_bytes) * 8 / sum(counter_seconds), sum(out_bytes) * 8 / sum(counter_seconds),
    percentile_cont(0.95) WITHIN GROUP (ORDER BY in_bytes * 8 / counter_seconds),
    percentile_cont(0.95) WITHIN GROUP (ORDER BY out_bytes * 8 / counter_seconds),
    max(max_in_bps), max(max_out_bps),
    coalesce(sum(counter_seconds) FILTER (WHERE in_bytes * 8 / counter_seconds >= :limit * coalesce(i.capacity_bps, i.speed_bps)), 0),
    coalesce(sum(counter_seconds) FILTER (WHERE out_bytes * 8 / counter_seconds >= :limit * coalesce(i.capacity_bps, i.speed_bps)), 0),
    min(bucket)
FROM interface_traffic t JOIN sflow_interfaces i ON i.id = t.interface_id
WHERE resolution = :size AND bucket >= :since AND bucket < :until AND counter_seconds > 0 GROUP BY t.interface_id
"""


def weekly(days: list[tuple[date, float]]) -> list[tuple[date, Optional[float]]]:
    """(last day, level) of each week, counted back from the last day. The
    level is the average of the busiest days; weeks with too few have none."""
    if not days:
        return []
    last, first = max(d for d, _ in days), min(d for d, _ in days)
    blocks: dict[int, list[float]] = defaultdict(list)
    for d, value in days:
        blocks[(last - d).days // WEEK].append(value)
    out = []
    for n in range((last - first).days // WEEK, -1, -1):
        values = sorted(blocks[n], reverse=True)[:BUSY_DAYS]
        out.append((last - timedelta(days=n * WEEK), sum(values) / BUSY_DAYS if len(values) == BUSY_DAYS else None))
    while out and out[0][1] is None:
        out.pop(0)
    return out


class Line:
    """Least squares line with the 95% range of where it really is."""

    def __init__(self, points: list[tuple[float, float]]):
        n = len(points)
        self.x0 = sum(x for x, _ in points) / n
        self.y0 = sum(y for _, y in points) / n
        self.sxx = sum((x - self.x0) ** 2 for x, _ in points)
        self.slope = sum((x - self.x0) * (y - self.y0) for x, y in points) / self.sxx
        rest = sum((y - self.at(x)) ** 2 for x, y in points)
        self.n, self.error = n, sqrt(rest / (n - 2))
        self.t = _T95[n - 3] if n - 3 < len(_T95) else 2.0

    def at(self, x: float) -> float:
        return self.y0 + self.slope * (x - self.x0)

    def margin(self, x: float) -> float:
        return self.t * self.error * sqrt(1 / self.n + (x - self.x0) ** 2 / self.sxx)

    @property
    def slope_margin(self) -> float:
        return self.t * self.error / sqrt(self.sxx)


def project(days: list[tuple[date, float]], limit: float, s: CapacitySettings, today: date) -> dict[str, Any]:
    """`days` are the p95 of each day. Dates only come out with enough history."""
    weeks = weekly(days)
    known = [(n, level) for n, (_, level) in enumerate(weeks) if level is not None]
    # The oldest week may be a partial one.
    begin = max(min(d for d, _ in days), weeks[0][0] - timedelta(days=WEEK - 1)) if weeks else today
    history = (weeks[-1][0] - begin).days + 1 if weeks else 0
    out: dict[str, Any] = {"history_days": history, "needed_days": max(s.min_history_days, MIN_WEEKS * WEEK), "weeks": weeks}
    if history < out["needed_days"] or len(known) < MIN_WEEKS or (today - weeks[-1][0]).days > WEEK:
        return out | {"status": "learning"}
    line = Line(known)
    end = len(weeks) - 1
    out |= {
        "used_from": begin,
        "used_until": weeks[-1][0],
        "monthly_growth": line.slope * 30 / WEEK,
        "monthly_margin": line.slope_margin * 30 / WEEK,
    }
    horizon = int(min(history * s.horizon_factor, s.horizon_days) // WEEK)
    out["horizon"] = weeks[-1][0] + timedelta(days=horizon * WEEK)
    out["forecast"] = [
        (weeks[-1][0] + timedelta(days=n * WEEK), max(line.at(end + n), 0.0), max(line.at(end + n) - line.margin(end + n), 0.0), line.at(end + n) + line.margin(end + n))
        for n in range(horizon + 1)
    ]
    if line.at(end) >= limit:
        return out | {"status": "reached"}
    if line.slope - line.slope_margin <= 0:
        return out | {"status": "falling" if line.slope + line.slope_margin < 0 else "stable"}

    def reach(column: int) -> Optional[date]:
        return next((f[0] for f in out["forecast"] if f[column] >= limit), None)

    expected, latest, earliest = reach(1), reach(2), reach(3)
    return out | {"status": "growing" if expected else "beyond", "date": expected, "earliest": earliest, "latest": latest}


def _state(s: CapacitySettings, seconds: float, capacity: Optional[int], p95: float, peak: float) -> str:
    if seconds < 86400:
        return "few-data"
    if not capacity:
        return "no-speed"
    if p95 >= capacity * s.limit_pct / 100:
        return "saturated"
    if peak >= capacity * s.limit_pct / 100:
        return "peaks"
    return "idle" if p95 < capacity * s.idle_pct / 100 else "ok"


def _daily(db: Session, s: CapacitySettings, today: date, interface_id: Optional[int] = None) -> dict[int, list[InterfaceDay]]:
    q = db.query(InterfaceDay).filter(InterfaceDay.day >= today - timedelta(days=s.trend_days), InterfaceDay.seconds >= 864 * s.min_day_coverage_pct)
    if interface_id:
        q = q.filter(InterfaceDay.interface_id == interface_id)
    out: dict[int, list[InterfaceDay]] = defaultdict(list)
    for row in q:
        out[row.interface_id].append(row)
    return out


def _projection(rows: list[InterfaceDay], side: str, capacity: Optional[int], s: CapacitySettings, today: date) -> dict[str, Any]:
    if not capacity:
        return {"status": "no-speed"}
    return project([(r.day, getattr(r, f"{side}_p95")) for r in rows], capacity * s.limit_pct / 100, s, today)


def _today(db: Session, now: datetime) -> date:
    return local_day(now, ZoneInfo(detection_settings(db).timezone))


def links_usage(db: Session, days: int, now: Optional[datetime] = None, fine: Optional[bool] = None) -> dict[str, Any]:
    """`fine` False reads the hourly data, the only one left of an old period."""
    now = now or datetime.utcnow()
    s = get_settings(db)
    today = _today(db, now)
    size = 300 if (days <= FINE_DAYS if fine is None else fine) else 3600
    usage = {r[0]: r[1:] for r in db.execute(text(_USAGE), {"limit": s.limit_pct / 100, "size": size, "since": now - timedelta(days=days), "until": now})}
    daily = _daily(db, s, today)
    switches = switches_by_agent(db)
    out = []
    for i in db.query(SflowInterface).order_by(SflowInterface.agent_ip, SflowInterface.if_index):
        if i.id not in usage or (i.agent_ip not in switches and is_demo_address(i.agent_ip)):
            continue
        seconds, *values, first = usage[i.id]
        capacity = i.capacity_bps or i.speed_bps
        sides = {}
        for n, side in enumerate(SIDES):
            avg, p95, peak, above = (float(values[k + n]) for k in (0, 2, 4, 6))
            sides[side] = {"avg_bps": avg, "p95_bps": p95, "peak_bps": peak, "above_pct": 100 * above / seconds, "state": _state(s, seconds, capacity, p95, peak)}
        worst = max(SIDES, key=lambda side: (sides[side]["p95_bps"], sides[side]["peak_bps"]))
        projections = {side: _projection(daily[i.id], side, capacity, s, today) for side in SIDES}
        # The side that gets there first is the one that matters.
        urgent = {"reached": 0, "growing": 1}
        side = min(SIDES, key=lambda k: (urgent.get(projections[k]["status"], 2), projections[k].get("date") or date.max, k != worst))
        sw = switches.get(i.agent_ip)
        out.append(
            {
                "id": i.id,
                "name": i.name or f"Interface {i.if_index}",
                "switch_name": sw.name if sw else i.agent_ip,
                "site_name": sw.site.name if sw and sw.site else None,
                "role": i.role,
                "speed_bps": i.speed_bps,
                "capacity_bps": i.capacity_bps,
                "covered_pct": min(100.0, 100 * seconds / max((now - first).total_seconds(), 1)),
                "since": first,
                "sides": sides,
                "worst": worst,
                "state": sides[worst]["state"],
                "projection": {k: v for k, v in projections[side].items() if k not in ("weeks", "forecast")} | {"side": side},
            }
        )
    return {"days": days, "p95_minutes": size // 60, "limit_pct": s.limit_pct, "idle_pct": s.idle_pct, "links": out}


def link_trend(db: Session, interface: SflowInterface, side: str, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    s = get_settings(db)
    today = _today(db, now)
    capacity = interface.capacity_bps or interface.speed_bps
    p = _projection(_daily(db, s, today, interface.id)[interface.id], side, capacity, s, today)
    weeks, forecast = p.pop("weeks", []), p.pop("forecast", [])
    points = {day: {"day": day, "level": level} for day, level in weeks}
    for day, expected, low, high in forecast:
        points.setdefault(day, {"day": day}).update(expected=expected, low=low, high=high)
    return p | {"side": side, "limit_bps": capacity and capacity * s.limit_pct / 100, "points": [points[d] for d in sorted(points)]}
