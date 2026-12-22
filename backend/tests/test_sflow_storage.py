"""Needs PostgreSQL: set TEST_DATABASE_URL to an empty database whose name
ends in _test (its tables are dropped)."""

import os
from datetime import datetime, timedelta

import pytest

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL.endswith("_test"), reason="TEST_DATABASE_URL not set")


@pytest.fixture
def db(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import schema
    from app.database import Base
    from app.flows import collector, rollup

    engine = create_engine(URL)
    Base.metadata.drop_all(engine)
    monkeypatch.setattr(schema, "engine", engine)
    schema.prepare_database()
    schema.prepare_database()  # runs at every start
    make = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(collector, "SessionLocal", make)
    monkeypatch.setattr(rollup, "SessionLocal", make)
    session = make()
    yield session
    session.close()
    engine.dispose()


def add_switches(db):
    from app.models import MacEntry, Switch, SwitchPort

    a = Switch(name="SW-A", ip_address="10.99.0.1", username="x", password="x")
    b = Switch(name="SW-B", hostname="sw-b.lab", ip_address="10.99.0.2", username="x", password="x")
    db.add_all([a, b])
    db.flush()
    for sw, remote, host, far in ((a, "SW-B.lab", "0200.0000.000a", "0200.0000.000b"), (b, "SW-A", "0200.0000.000b", "0200.0000.000a")):
        db.add(SwitchPort(switch_id=sw.id, name="Gi1/0/1"))
        db.add(SwitchPort(switch_id=sw.id, name="Te1/0/1", is_uplink=True, uplink_remote_device=remote))
        db.add(MacEntry(switch_id=sw.id, mac_address=host, port_name="Gi1/0/1"))
        db.add(MacEntry(switch_id=sw.id, mac_address=far, port_name="Te1/0/1"))
    db.commit()


def feed(agg, start, seconds, mbps=50):
    from app.flows.replay import synthetic

    for second, datagrams in synthetic("10.99.0.1", seconds, 256, mbps):
        for d in datagrams:
            agg.receive(d, "10.99.0.1", start.timestamp() + second)


def test_collection_to_overview(db):
    from datetime import timezone

    from app.analytics.flows import build_flow_overview
    from app.flows import rollup
    from app.flows.collector import FlowAggregator
    from app.flows.inventory import sync_interfaces
    from app.flows.monitoring import build_health, interface_series
    from app.models import FlowRollup, InterfaceTraffic, KnownNetwork, SflowInterface

    add_switches(db)
    db.add(KnownNetwork(cidr="10.60.0.0/24", name="Servidores"))
    db.add(KnownNetwork(cidr="10.60.0.10/32", name="PACS", critical=True))
    db.commit()
    agg = FlowAggregator()
    agg.load()
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    feed(agg, now - timedelta(minutes=30), 121)
    agg.flush()
    assert not agg.minutes

    # Interfaces get their name from the MAC table and their role from it.
    sync_interfaces(db)
    db.expire_all()
    found = {(i.agent_ip, i.if_index): (i.name, i.name_source, i.role) for i in db.query(SflowInterface)}
    assert found[("10.99.0.1", 1)] == ("Gi1/0/1", "mac", "access")
    assert found[("10.99.0.2", 49)] == ("Te1/0/1", "mac", "internal")

    # From now on the link between the two switches is left out of totals.
    agg.flush()
    before = build_flow_overview(db, 1)["totals"]["bytes"]
    feed(agg, now - timedelta(minutes=20), 121)
    agg.flush()
    db.rollback()
    data = build_flow_overview(db, 1)
    real = 121 * 6250 * 1000 * 3
    assert abs(before - 2 * real) / real < 0.1  # counted at both switches
    assert abs(data["totals"]["bytes"] - before - real) / real < 0.1
    assert {h["ip"]: h["network"] and h["network"]["name"] for h in data["hosts"]} == {"10.60.0.10": "PACS", "10.50.0.10": None}

    health = build_health(db, 1)
    checked = [i["check"]["result"] for i in health["interfaces"]]
    assert checked.count("ok") >= 3 and "no-counters" not in checked
    assert all(e["status"] == "silent" for e in health["exporters"])  # last data is 18 minutes old
    assert all(e["lost"] == 0 for e in health["exporters"])
    points = [p for p in interface_series(db, health["interfaces"][0]["id"], 1, 60) if p["in_mbps"]]
    assert points and all(abs(p["in_mbps"] - 50) < 0.5 for p in points)

    # Rollups keep the totals, also when a minute arrives late.
    def totals(model, resolution, column):
        from sqlalchemy import func

        db.rollback()
        return db.query(func.sum(column)).filter(model.resolution == resolution).scalar()

    from sqlalchemy import func

    from app.models import FlowRecord

    later = datetime.utcnow() + timedelta(hours=2)
    rollup.run_rollups(later)
    for _ in range(2):
        db.rollback()
        raw = db.query(func.sum(FlowRecord.bytes)).scalar()
        assert raw == totals(FlowRollup, 300, FlowRollup.bytes) == totals(FlowRollup, 3600, FlowRollup.bytes)
        octets = totals(InterfaceTraffic, 60, InterfaceTraffic.in_bytes)
        assert octets == totals(InterfaceTraffic, 300, InterfaceTraffic.in_bytes) == totals(InterfaceTraffic, 3600, InterfaceTraffic.in_bytes)
        feed(agg, now - timedelta(minutes=40), 61)
        agg.flush()
        rollup.run_rollups(later)


def test_small_conversations_are_folded_without_losing_volume(db, monkeypatch):
    from app.flows import rollup
    from app.models import FlowRecord, FlowRollup

    monkeypatch.setattr(rollup, "TOP_FLOWS", 2)
    stamp = datetime.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    for n in range(5):
        db.add(FlowRecord(bucket=stamp, agent_ip="10.0.0.1", src_ip=f"10.1.0.{n}", dst_ip="10.2.0.1", protocol=6, service_port=443,
                          bytes=100 * (n + 1), packets=1, samples=1, sampling_rate=1))
    db.commit()
    rollup.run_rollups()
    rows = db.query(FlowRollup).filter(FlowRollup.resolution == 3600).all()
    assert {r.src_ip: r.bytes for r in rows} == {"10.1.0.4": 500, "10.1.0.3": 400, "outros": 600}


def test_retention_by_resolution(db, monkeypatch):
    from app import automation
    from app.models import AutomationSettings, FlowRollup

    monkeypatch.setattr(automation, "SessionLocal", lambda: db)
    monkeypatch.setattr(automation, "log_event", lambda **_: None)
    db.add(AutomationSettings(id=1))
    old = datetime.utcnow() - timedelta(days=100)
    for size in (300, 3600):
        db.add(FlowRollup(resolution=size, bucket=old, agent_ip="a", src_ip="a", dst_ip="b", bytes=1, packets=1, samples=1,
                          sampling_rate=1, counted=True, counted_switch=True))
    db.commit()
    assert automation.run_cleanup() == 1
    assert [r.resolution for r in db.query(FlowRollup)] == [3600]


def test_upgrade_keeps_exporters_already_in_use(db):
    from sqlalchemy import text

    from app import schema
    from app.models import FlowRecord, SflowExporter

    db.add(FlowRecord(bucket=datetime.utcnow(), agent_ip="10.7.7.7", src_ip="a", dst_ip="b", bytes=1, packets=1, samples=1, sampling_rate=512))
    db.execute(text("DROP TABLE sflow_exporters"))
    db.commit()
    schema.prepare_database()
    (e,) = db.query(SflowExporter).all()
    assert (e.agent_ip, e.authorized, e.sampling_rate) == ("10.7.7.7", True, 512)
