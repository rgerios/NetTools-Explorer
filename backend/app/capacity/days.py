"""One row per interface and local day, kept long after the detailed data, for
the growth trend."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.detection.baseline import get_settings as detection_settings
from app.models import CapacitySettings, RollupState

_DAY = """
INSERT INTO interface_days (interface_id, day, seconds, in_avg, out_avg, in_p95, out_p95, in_max, out_max)
SELECT interface_id, :day, sum(counter_seconds), sum(in_bytes) * 8 / sum(counter_seconds), sum(out_bytes) * 8 / sum(counter_seconds),
    percentile_cont(0.95) WITHIN GROUP (ORDER BY in_bytes * 8 / counter_seconds),
    percentile_cont(0.95) WITHIN GROUP (ORDER BY out_bytes * 8 / counter_seconds), max(max_in_bps), max(max_out_bps)
FROM interface_traffic WHERE resolution = 300 AND bucket >= :since AND bucket < :until AND counter_seconds > 0
GROUP BY interface_id
"""


def get_settings(db: Session) -> CapacitySettings:
    row = db.get(CapacitySettings, 1)
    if row is None:
        row = CapacitySettings(id=1)
        db.add(row)
        db.commit()
    return row


def local_day(moment: datetime, zone: ZoneInfo) -> date:
    return moment.replace(tzinfo=timezone.utc).astimezone(zone).date()


def _start(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(), zone).astimezone(timezone.utc).replace(tzinfo=None)


def run_days(now: Optional[datetime] = None) -> None:
    db = SessionLocal()
    try:
        s = get_settings(db)
        zone = ZoneInfo(detection_settings(db).timezone)
        state = db.get(RollupState, 300)
        if state is None:
            return
        if s.days_until is None:
            first = db.execute(text("SELECT min(bucket) FROM interface_traffic WHERE resolution = 300")).scalar()
            if first is None:
                return
            day = local_day(first, zone)
        else:
            day = s.days_until + timedelta(days=1)
        # Only days that ended and whose five minute data is ready.
        while _start(day + timedelta(days=1), zone) <= min(state.done_until, now or datetime.utcnow()):
            db.execute(text("DELETE FROM interface_days WHERE day = :day"), {"day": day})
            db.execute(text(_DAY), {"day": day, "since": _start(day, zone), "until": _start(day + timedelta(days=1), zone)})
            s.days_until = day
            db.commit()
            day += timedelta(days=1)
    finally:
        db.close()
