import json
from datetime import date, datetime, timedelta

import pytest

from app.models import (AutomationSettings, CapacitySettings, FlowRollup, InterfaceDay, InterfaceTraffic, KnownNetwork, RollupState, SflowInterface, Site,
                        TransferPrice)

NOW = datetime(2026, 12, 15, 13, 0)
TODAY = date(2026, 12, 15)
GIGA = 1e9


def settings(**kw):
    values = dict(limit_pct=80, idle_pct=5, min_history_days=56, trend_days=180, horizon_days=365, horizon_factor=2, min_day_coverage_pct=50)
    return CapacitySettings(**{**values, **kw})


def history(days, start, per_day, weekend=0.3, noise=0.02):
    """p95 of each day: grows on working days, low on weekends."""
    out = []
    for n in range(days):
        day = TODAY - timedelta(days=days - n)
        value = (start + per_day * n) * (1 + noise * (-1) ** n)
        out.append((day, value * weekend if day.weekday() >= 5 else value))
    return out


# --- projection ---


def project(days, limit=0.8 * GIGA, **kw):
    from app.capacity.links import project

    return project(days, limit, settings(**kw), TODAY)


def test_projection_needs_history():
    p = project(history(55, 4e8, 2e6))
    assert (p["status"], p["needed_days"]) == ("learning", 56) and p["history_days"] <= 56 and "date" not in p
    assert project([])["status"] == "learning"
    assert project(history(56, 4e8, 2e6), horizon_factor=3)["status"] == "growing"
    assert project(history(56, 4e8, 2e6))["status"] == "beyond"  # over twice the history away
    assert project(history(56, 4e8, 2e6), min_history_days=90)["status"] == "learning"


def test_projection_date_and_range():
    """From 400 to 640 Mbit/s in 120 days; 800 comes about 80 days later."""
    p = project(history(120, 4e8, 2e6))
    assert p["status"] == "growing"
    assert abs((p["date"] - (TODAY + timedelta(days=80))).days) <= 14
    assert p["earliest"] <= p["date"] <= p["latest"]
    assert abs(p["monthly_growth"] - 6e7) < 6e6
    assert p["used_until"] == TODAY - timedelta(days=1) and (p["used_until"] - p["used_from"]).days + 1 == p["history_days"]


def test_more_noise_widens_the_range():
    def width(noise):
        days = [(d, v * (1 + noise * (1 if (TODAY - d).days // 7 % 2 else -1))) for d, v in history(120, 4e8, 2e6)]
        p = project(days, horizon_days=1000, horizon_factor=5)
        return (p["latest"] - p["earliest"]).days

    assert width(0.08) > width(0.01)


def test_projection_without_clear_growth():
    assert project(history(120, 4e8, 0, noise=0.1))["status"] == "stable"
    assert project(history(120, 6e8, -2e6))["status"] == "falling"
    assert project(history(120, 9e8, 1e6))["status"] == "reached"


def test_projection_stops_at_the_horizon():
    p = project(history(120, 1e8, 5e5))
    assert (p["status"], p["date"]) == ("beyond", None)
    assert (p["horizon"] - p["used_until"]).days <= 240
    assert project(history(120, 4e8, 2e6), horizon_days=30)["status"] == "beyond"


def test_old_link_has_no_projection():
    assert project([(d - timedelta(days=20), v) for d, v in history(120, 4e8, 2e6)])["status"] == "learning"


# --- links ---


class Lab:
    def __init__(self, db):
        self.db = db
        self.count = 0

    def link(self, speed=GIGA, **kw):
        self.count += 1
        i = SflowInterface(agent_ip="10.99.0.1", if_index=self.count, name=f"Gi{self.count}", speed_bps=speed, **kw)
        self.db.add(i)
        self.db.flush()
        return i

    def traffic(self, i, values, out=0.0, end=NOW, size=300):
        for n, bps in enumerate(values):
            self.db.add(InterfaceTraffic(interface_id=i.id, resolution=size, bucket=end - timedelta(seconds=size * (n + 1)), counter_seconds=size,
                                         in_bytes=int(bps * size / 8), out_bytes=int(out * size / 8), max_in_bps=bps * 1.1, max_out_bps=out))

    def usage(self, days=30):
        from app.capacity.links import links_usage

        self.db.commit()
        return {link["name"]: link for link in links_usage(self.db, days, NOW)["links"]}


@pytest.fixture
def lab(db):
    return Lab(db)


def test_average_peak_and_p95(lab):
    i = lab.link()
    lab.traffic(i, [1e8] * 380 + [9e8] * 20)  # 5% of the time busy
    side = lab.usage()["Gi1"]["sides"]["in"]
    assert side["avg_bps"] == pytest.approx(1.4e8, rel=1e-3)
    assert side["peak_bps"] == pytest.approx(9.9e8)
    assert 1e8 <= side["p95_bps"] <= 9e8
    assert side["above_pct"] == pytest.approx(5)


def test_states(lab):
    for bps in (8.5e8, 1e7, 3e8):
        lab.traffic(lab.link(), [bps] * 300)
    lab.traffic(lab.link(), [3e8] * 295 + [9e8] * 5)
    lab.traffic(lab.link(), [9e8] * 100)
    lab.traffic(lab.link(speed=None), [9e8] * 300)
    lab.traffic(lab.link(), [1e6] * 300, out=9e8)
    assert [link["state"] for link in lab.usage().values()] == ["saturated", "idle", "ok", "peaks", "few-data", "no-speed", "saturated"]
    assert lab.usage()["Gi7"]["worst"] == "out"


def test_contracted_capacity(lab):
    i = lab.link(capacity_bps=300_000_000)
    lab.traffic(i, [2.8e8] * 300)
    assert lab.usage()["Gi1"]["state"] == "saturated"


def test_long_period_uses_hours(lab):
    lab.traffic(lab.link(), [3e8] * 48, size=3600)
    assert lab.usage(30) == {}
    assert lab.usage(90)["Gi1"]["sides"]["in"]["p95_bps"] == pytest.approx(3e8)


def test_days_follow_the_local_midnight(lab, db):
    from app.capacity.days import run_days

    i = lab.link()
    lab.traffic(i, [1e8] * 12 * 24 * 3)
    db.add(RollupState(resolution=300, done_until=NOW))
    db.commit()
    run_days(NOW)
    run_days(NOW)
    rows = db.query(InterfaceDay).order_by(InterfaceDay.day).all()
    assert [r.day for r in rows] == [date(2026, 12, d) for d in (12, 13, 14)]  # today is not over
    assert rows[1].seconds == 86400 and rows[1].in_p95 == pytest.approx(1e8)
    assert rows[0].seconds == 14 * 3600  # collected from 10:00, local time
    db.query(InterfaceTraffic).delete()
    db.query(RollupState).update({"done_until": NOW + timedelta(hours=10)})
    db.commit()
    run_days(NOW + timedelta(days=1))
    assert db.query(InterfaceDay).count() == 3  # waits for the data of the whole day


def test_link_projection_uses_the_first_side_to_fill(lab, db):
    from app.capacity.links import link_trend

    i = lab.link()
    lab.traffic(i, [6e8] * 300, out=1e8)
    for (day, inside), (_, outside) in zip(history(120, 6e8, 0, noise=0.1), history(120, 4e8, 2e6)):
        db.add(InterfaceDay(interface_id=i.id, day=day, seconds=86400, in_avg=0, out_avg=0, in_max=0, out_max=0, in_p95=inside, out_p95=outside))
    db.add(InterfaceDay(interface_id=i.id, day=TODAY - timedelta(days=130), seconds=600, in_avg=0, out_avg=0, in_max=0, out_max=0, in_p95=0, out_p95=0))
    p = lab.usage()["Gi1"]["projection"]
    assert (p["side"], p["status"]) == ("out", "growing")
    trend = link_trend(db, i, "out", NOW)
    assert trend["date"] == p["date"] and trend["limit_bps"] == 8e8
    assert "level" in trend["points"][0] and "expected" in trend["points"][-1]
    assert (p["used_until"] - p["used_from"]).days < 125  # the day barely collected is left out


# --- traffic between places ---

AWS = json.dumps({"createDate": "2026-12-01", "prefixes": [
    {"ip_prefix": "52.0.0.0/8", "region": "us-east-1", "service": "AMAZON"}, {"ip_prefix": "52.95.163.0/24", "region": "sa-east-1", "service": "S3"},
    {"ip_prefix": "52.95.163.0/24", "region": "sa-east-1", "service": "AMAZON"}], "ipv6_prefixes": [{"ipv6_prefix": "2600:1f00::/24", "region": "us-east-1"}]}).encode()
GB = 1024**3


def places(db, days=10):
    from app.capacity.cloud import store

    store(db, AWS)
    a, b = Site(name="A"), Site(name="B")
    db.add_all([a, b])
    db.flush()
    db.add_all([KnownNetwork(cidr="10.1.0.0/16", name="a", site_id=a.id), KnownNetwork(cidr="10.2.0.0/16", name="b", site_id=b.id)])

    def flow(src, dst, gb, counted=True, day=1):
        db.add(FlowRollup(resolution=3600, bucket=NOW - timedelta(days=day), agent_ip="x", src_ip=src, dst_ip=dst, protocol=6, service_port=443, bytes=int(gb * GB),
                          packets=1, samples=1, sampling_rate=1, counted=counted, counted_switch=True))

    flow("10.1.0.1", "10.2.0.1", 10)
    flow("10.1.0.1", "10.1.0.2", 5)
    flow("10.1.0.1", "52.95.163.9", 20)
    flow("52.95.163.9", "10.1.0.1", 40)
    flow("8.8.8.8", "10.2.0.1", 8)
    flow("172.20.0.1", "10.2.0.1", 3)
    flow("outros", "outros", 1, day=days)
    flow("10.1.0.1", "10.2.0.1", 99, counted=False)
    db.commit()
    return a, b


def test_matrix_by_place(db):
    from app.capacity.traffic import traffic_matrix

    places(db)
    m = traffic_matrix(db, 30, NOW)
    assert {k: v / GB for k, v in m["categories"].items()} == {"between": 10, "inside": 5, "aws": 60, "internet": 8, "unknown": 4}
    assert (m["pairs"][0]["src"], m["pairs"][0]["dst"]) == ("AWS sa-east-1", "A")
    assert m["total_bytes"] == sum(m["categories"].values()) == 87 * GB
    assert m["small_bytes"] == GB and m["costs"] == []


def test_costs_never_charge_twice(db):
    from app.capacity.traffic import traffic_matrix

    a, _ = places(db)
    db.add_all([TransferPrice(name="saida aws", src="aws", dst="any", price_per_gb=0.10, free_gb=20), TransferPrice(name="aws para A", src="aws:sa-east-1", dst=f"site:{a.id}", price_per_gb=0.15, free_gb=20),
                TransferPrice(name="internet", src="internet", dst="site", price_per_gb=1.0, free_gb=0)])
    db.commit()
    costs = {c["name"]: c for c in traffic_matrix(db, 30, NOW)["costs"]}
    assert costs["saida aws"]["cost_month"] == 0  # the specific one took the volume
    assert costs["aws para A"]["gb_month"] == pytest.approx(120)  # 40 in 10 days
    assert costs["aws para A"]["cost_month"] == pytest.approx(15)
    assert costs["internet"]["cost_month"] == pytest.approx(24)


def test_costs_need_a_day_of_data(db):
    from app.capacity.traffic import traffic_matrix

    db.add(TransferPrice(name="x", src="any", dst="any", price_per_gb=1, free_gb=0))
    db.add(FlowRollup(resolution=3600, bucket=NOW - timedelta(hours=2), agent_ip="x", src_ip="8.8.8.8", dst_ip="10.0.0.1", bytes=GB, packets=1, samples=1, sampling_rate=1, counted=True, counted_switch=True))
    db.commit()
    assert traffic_matrix(db, 7, NOW)["costs"] == []


def test_cloud_ranges(db):
    from app.capacity.cloud import CloudNames, parse, store

    assert CloudNames(db).region("52.1.1.1") is None
    store(db, AWS)
    names = CloudNames(db)
    assert [names.region(ip) for ip in ("52.95.163.9", "52.1.1.1", "8.8.8.8", "2600:1f00::5", "2001:db8::1")] == ["sa-east-1", "us-east-1", None, "us-east-1", None]
    for bad in (b"", b"[]", b"<html>", b'{"prefixes": []}', b'{"prefixes": [{"ip_prefix": "x", "region": "y"}]}'):
        with pytest.raises(ValueError):
            parse(bad)


def test_failed_download_keeps_the_ranges(db, monkeypatch):
    import httpx

    from app.capacity import cloud

    cloud.store(db, AWS)

    def offline(*a, **kw):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(cloud.httpx, "stream", offline)
    cloud.download(db)
    row = cloud.cloud_row(db)
    assert len(row.ranges) == 3 and "internet" in row.error
    row.auto_update, row.updated_at = True, datetime.utcnow() - timedelta(days=3)
    db.commit()
    tried = row.tried_at
    cloud.refresh_if_due()
    db.refresh(row)
    assert row.tried_at == tried  # waits before trying again


def test_routes(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import get_current_user, require_admin
    from app.database import get_db
    from app.routers import capacity

    app = FastAPI()
    app.include_router(capacity.router)
    app.dependency_overrides = {get_db: lambda: db, get_current_user: lambda: None, require_admin: lambda: None}
    api = TestClient(app)
    i = Lab(db).link()
    db.commit()
    for path in ("links?days=30", "links?days=90", f"links/{i.id}/trend?side=out", "traffic?days=7", "settings", "cloud", "prices"):
        assert api.get(f"/api/capacity/{path}").status_code == 200, path
    assert api.patch(f"/api/capacity/links/{i.id}", json={"capacity_mbps": 300}).status_code == 204
    assert i.capacity_bps == 300_000_000
    price = {"name": "x", "src": "aws:sa-east-1", "dst": "any", "price_per_gb": 0.1}
    assert api.post("/api/capacity/prices", json=price).status_code == 201
    assert api.post("/api/capacity/prices", json=price).status_code == 409
    assert api.post("/api/capacity/prices", json={**price, "src": "lua"}).status_code == 422
    assert api.post("/api/capacity/cloud/upload", files={"file": ("a.json", AWS)}).json()["regions"] == ["sa-east-1", "us-east-1"]
    assert api.post("/api/capacity/cloud/upload", files={"file": ("a.json", b"x")}).status_code == 422
    s = api.get("/api/capacity/settings").json()
    assert api.put("/api/capacity/settings", json={**s, "trend_days": 30}).status_code == 422
