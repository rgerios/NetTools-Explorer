"""The short periods of Desempenho and Ping."""

from datetime import datetime, timedelta

import pytest

from app.diagnostics.ping import ping_overview
from app.models import Switch, SwitchMetric
from app.routers.switches import network_insights


@pytest.mark.parametrize("hours, size", [(6, 600), (12, 900), (24, 1800)])
def test_short_periods_only_bring_their_hours(db, hours, size):
    sw = Switch(name="SW-1", ip_address="10.0.0.1", username="x", password="x")
    db.add(sw)
    db.flush()
    now = datetime.utcnow()
    for back, latency in ((1, 2.0), (hours + 1, 90.0)):
        db.add(SwitchMetric(switch_id=sw.id, recorded_at=now - timedelta(hours=back), latency_ms=latency, packet_loss_pct=0, reachable=True))
    db.commit()
    [ping] = ping_overview(db, hours)["items"]
    data = network_insights(hours, None, db, None)
    assert data["bucket_seconds"] == size and data["hours"] == hours
    for series in (data["series"], ping["series"]):
        assert len(series) in (hours * 3600 // size, hours * 3600 // size + 1)
        assert [p["latency_ms"] for p in series if p["latency_ms"] is not None] == [2.0]
