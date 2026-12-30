"""The usual traffic of each interface, by hour of the local week.

Median and MAD instead of mean and standard deviation: a few spikes in four
weeks barely move them.
"""

from datetime import datetime, timedelta
from math import ceil
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.models import DetectionSettings, InterfaceBaseline, InterfaceTraffic, SflowInterface

METRICS = ("in_bps", "out_bps", "in_pps", "out_pps")
WINDOW = timedelta(minutes=5)
REFRESH = timedelta(hours=6)
BATCH = 25  # interfaces per transaction
MAD_TO_SIGMA = 1.4826  # makes the MAD comparable to a standard deviation

_LEARN = text(
    """
WITH points AS (
    SELECT t.interface_id, v.metric, v.value, l.local::date AS day,
        ((extract(isodow FROM l.local) - 1) * 24 + extract(hour FROM l.local))::int AS slot
    FROM interface_traffic t
    JOIN sflow_interfaces i ON i.id = t.interface_id
    LEFT JOIN sflow_exporters e ON e.agent_ip = i.agent_ip
    LEFT JOIN switches s ON s.id = coalesce((SELECT r.id FROM switches r WHERE r.ip_address = i.agent_ip), e.switch_id)
    CROSS JOIN LATERAL (SELECT (t.bucket AT TIME ZONE 'UTC') AT TIME ZONE :tz AS local) l
    CROSS JOIN LATERAL (VALUES
        ('in_bps', t.in_bytes * 8 / t.counter_seconds), ('out_bps', t.out_bytes * 8 / t.counter_seconds),
        ('in_pps', t.in_packets / t.counter_seconds), ('out_pps', t.out_packets / t.counter_seconds)
    ) v(metric, value)
    WHERE t.interface_id = ANY(:ids) AND t.resolution = 300 AND t.bucket >= :since AND t.counter_seconds > 0
        AND NOT EXISTS (
            SELECT 1 FROM calendar_exceptions c
            WHERE t.bucket < c.ends_at AND t.bucket + interval '5 minutes' > c.starts_at
                AND (c.switch_id IS NULL OR c.switch_id = s.id)
        )
        AND NOT EXISTS (
            SELECT 1 FROM alert_links k JOIN alerts a ON a.id = k.alert_id
            WHERE k.interface_id = t.interface_id AND a.verdict = 'anomaly'
                AND t.bucket >= k.started_at AND t.bucket < coalesce(k.ended_at, 'infinity')
        )
), medians AS (
    SELECT interface_id, metric, slot, percentile_cont(0.5) WITHIN GROUP (ORDER BY value) AS median, count(DISTINCT day) AS days
    FROM points GROUP BY interface_id, metric, slot
)
INSERT INTO interface_baselines (interface_id, metric, slot, median, mad, days)
SELECT p.interface_id, p.metric, p.slot, m.median, percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(p.value - m.median)), m.days
FROM points p JOIN medians m USING (interface_id, metric, slot)
GROUP BY p.interface_id, p.metric, p.slot, m.median, m.days
"""
)


def get_settings(db: Session) -> DetectionSettings:
    row = db.get(DetectionSettings, 1)
    if row is None:
        row = DetectionSettings(id=1)
        db.add(row)
        db.commit()
    return row


def slot_of(moment: datetime, timezone: str) -> int:
    local = moment.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(timezone))
    return local.weekday() * 24 + local.hour


def limit_of(baseline: InterfaceBaseline, s: DetectionSettings) -> float:
    """Above this the traffic is out of the ordinary."""
    spread = max(MAD_TO_SIGMA * baseline.mad, baseline.median * s.mad_floor_pct / 100)
    least = s.min_excess_mbps * 1e6 if baseline.metric.endswith("bps") else s.min_excess_pps
    return baseline.median + max(s.deviations * spread, least)


def learned(interface: SflowInterface, s: DetectionSettings, now: datetime) -> bool:
    return interface.data_since is not None and interface.data_since + timedelta(days=s.learning_days) <= now


def enough_days(baseline: InterfaceBaseline, s: DetectionSettings) -> bool:
    """Each hour of the week shows up once a week; ask for half of them, so a
    holiday does not switch the detection off."""
    return baseline.days >= ceil(max(1, s.learning_days // 7) / 2)


def refresh_baselines(db: Session, now: datetime) -> bool:
    s = get_settings(db)
    if s.baseline_at and now - s.baseline_at < REFRESH:
        return False
    # Taken before the work: a change made meanwhile asks for another run.
    s.baseline_at = now
    db.commit()
    since = now - timedelta(days=s.learning_days)
    params = {"tz": s.timezone, "since": since}
    ids = list(db.scalars(select(SflowInterface.id).order_by(SflowInterface.id)))
    try:
        for i in range(0, len(ids), BATCH):
            batch = ids[i : i + BATCH]
            first = (
                select(func.min(InterfaceTraffic.bucket))
                .where(InterfaceTraffic.interface_id == SflowInterface.id, InterfaceTraffic.resolution == 300, InterfaceTraffic.counter_seconds > 0)
                .scalar_subquery()
            )
            db.execute(update(SflowInterface).where(SflowInterface.id.in_(batch)).values(data_since=first).execution_options(synchronize_session=False))
            db.query(InterfaceBaseline).filter(InterfaceBaseline.interface_id.in_(batch)).delete(synchronize_session=False)
            db.execute(_LEARN, {**params, "ids": batch})
            db.commit()
    except Exception:
        db.rollback()
        db.query(DetectionSettings).update({"baseline_at": None})
        db.commit()
        raise
    db.expire_all()
    return True


def expected_series(db: Session, interface: SflowInterface, metric: str, buckets: list[int], size: int) -> list[Optional[dict[str, Any]]]:
    """Expected value and limit of each chart bucket, in Mbit/s."""
    s = get_settings(db)
    if not learned(interface, s, datetime.utcnow()):
        return [None] * len(buckets)
    slots = {
        b.slot: (b.median, limit_of(b, s))
        for b in db.query(InterfaceBaseline).filter(InterfaceBaseline.interface_id == interface.id, InterfaceBaseline.metric == metric)
        if enough_days(b, s)
    }
    out = []
    for t in buckets:
        hours = [slots.get(slot_of(datetime.utcfromtimestamp(h), s.timezone)) for h in range(t, t + max(size, 1), 3600)]
        hours = [h for h in hours if h]
        if not hours:
            out.append(None)
            continue
        out.append({"expected": sum(h[0] for h in hours) / len(hours) / 1e6, "limit": sum(h[1] for h in hours) / len(hours) / 1e6})
    return out


def learning_status(db: Session, now: datetime) -> dict[str, Any]:
    s = get_settings(db)
    since = [d for d in db.scalars(select(SflowInterface.data_since).where(SflowInterface.last_counter_at >= now - timedelta(days=1)))]
    known = [d for d in since if d]
    ready = [d for d in known if d + timedelta(days=s.learning_days) <= now]
    pending = [d for d in known if d not in ready]
    return {
        "interfaces": len(since),
        "learned": len(ready),
        "learning_days": s.learning_days,
        "first_ready_at": min(pending) + timedelta(days=s.learning_days) if pending else None,
    }


