"""Five-minute and hourly aggregates, built from the per-minute data."""

import os
from datetime import datetime, timedelta

from sqlalchemy import text

from app.database import SessionLocal
from app.models import RollupState

RESOLUTIONS = (300, 3600)
# Conversations kept by exporter and bucket; the rest is added up as "outros".
TOP_FLOWS = int(os.environ.get("FLOW_ROLLUP_TOP", "300"))
# The collector stores a minute up to one minute after it ends.
SETTLE = timedelta(minutes=2)
# Work done per transaction, so a first run over weeks of data stays light.
CHUNK = timedelta(hours=6)

_BUCKET = "to_timestamp(floor(extract(epoch FROM bucket) / :size) * :size) AT TIME ZONE 'UTC'"

_INTERFACES = f"""
INSERT INTO interface_traffic (interface_id, resolution, bucket, counter_seconds, in_bytes, out_bytes, in_packets, out_packets,
    errors, discards, max_in_bps, max_out_bps, est_in_bytes, est_out_bytes, in_samples, out_samples, check_bytes, check_samples)
SELECT interface_id, :size, {_BUCKET} AS b, sum(counter_seconds), sum(in_bytes), sum(out_bytes), sum(in_packets), sum(out_packets),
    sum(errors), sum(discards), max(max_in_bps), max(max_out_bps), sum(est_in_bytes), sum(est_out_bytes), sum(in_samples), sum(out_samples),
    sum(check_bytes), sum(check_samples)
FROM interface_traffic
WHERE resolution = 60 AND bucket >= :since AND bucket < :until
GROUP BY interface_id, b
"""

_FLOWS = f"""
WITH grouped AS (
    SELECT {_BUCKET} AS b, max(switch_id) AS switch_id, agent_ip, src_ip, dst_ip, protocol, service_port, vlan, input_if, output_if,
        counted, counted_switch, max(src_mac) AS src_mac, max(dst_mac) AS dst_mac,
        sum(bytes) AS bytes, sum(packets) AS packets, sum(samples) AS samples, max(sampling_rate) AS sampling_rate
    FROM flow_records
    WHERE bucket >= :since AND bucket < :until
    GROUP BY b, agent_ip, src_ip, dst_ip, protocol, service_port, vlan, input_if, output_if, counted, counted_switch
), ranked AS (
    SELECT *, row_number() OVER (PARTITION BY b, agent_ip ORDER BY bytes DESC) <= :top AS keep FROM grouped
)
INSERT INTO flow_rollups (resolution, bucket, switch_id, agent_ip, src_ip, dst_ip, protocol, service_port, vlan, input_if, output_if,
    counted, counted_switch, src_mac, dst_mac, bytes, packets, samples, sampling_rate)
SELECT :size, b, switch_id, agent_ip, src_ip, dst_ip, protocol, service_port, vlan, input_if, output_if,
    counted, counted_switch, src_mac, dst_mac, bytes, packets, samples, sampling_rate
FROM ranked WHERE keep
UNION ALL
SELECT :size, b, max(switch_id), agent_ip, 'outros', 'outros', NULL, NULL, NULL, input_if, output_if,
    counted, counted_switch, NULL, NULL, sum(bytes), sum(packets), sum(samples), max(sampling_rate)
FROM ranked WHERE NOT keep
GROUP BY b, agent_ip, input_if, output_if, counted, counted_switch
"""


def _floor(moment: datetime, size: int) -> datetime:
    return datetime.utcfromtimestamp(int((moment - datetime(1970, 1, 1)).total_seconds()) // size * size)


def _step(size: int, now: datetime) -> bool:
    """Aggregate the next chunk of closed buckets. True while there is more."""
    db = SessionLocal()
    try:
        # Locked so late minutes from the collector are never missed.
        state = db.get(RollupState, size, with_for_update=True)
        if state is None:
            first = db.execute(text("SELECT least((SELECT min(bucket) FROM flow_records), (SELECT min(bucket) FROM interface_traffic))")).scalar()
            if first is None:
                return False
            state = RollupState(resolution=size, done_until=_floor(first, size))
            db.add(state)
        since, end = _floor(state.done_until, size), _floor(now - SETTLE, size)
        if since >= end:
            return False
        until = min(end, _floor(since + CHUNK, size))
        params = {"size": size, "since": since, "until": until}
        for table in ("flow_rollups", "interface_traffic"):
            db.execute(text(f"DELETE FROM {table} WHERE resolution = :size AND bucket >= :since AND bucket < :until"), params)
        db.execute(text(_INTERFACES), params)
        db.execute(text(_FLOWS), {**params, "top": TOP_FLOWS})
        state.done_until = until
        db.commit()
        return until < end
    finally:
        db.close()


def run_rollups(now: datetime | None = None) -> None:
    for size in RESOLUTIONS:
        while _step(size, now or datetime.utcnow()):
            pass
