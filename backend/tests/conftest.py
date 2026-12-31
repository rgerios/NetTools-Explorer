"""Database tests need PostgreSQL: set TEST_DATABASE_URL to an empty database
whose name ends in _test (its tables are dropped)."""

import os

import pytest


@pytest.fixture
def db(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url.endswith("_test"):
        pytest.skip("TEST_DATABASE_URL not set")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.ai import service as ai
    from app import applog, reset_admin, schema
    from app.database import Base
    from app.detection import anomaly, security
    from app.capacity import cloud, days
    from app.dependencies import days as dependencies
    from app.firewall import collector as firewall
    from app.flows import collector, names, rollup
    from app.inventory import assets
    from app.ipam import sightings
    from app.notify import service as notify
    from app.servers import scan, sync as servers
    from app.syslog import server as syslog
    from app.wifi import sync as wifi

    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    monkeypatch.setattr(schema, "engine", engine)
    schema.prepare_database()
    schema.prepare_database()  # runs at every start
    make = sessionmaker(bind=engine, autoflush=False)
    for module in (collector, rollup, anomaly, names, security, firewall, cloud, days, dependencies, notify, applog, reset_admin, syslog, ai, wifi, sightings, assets, servers, scan):
        monkeypatch.setattr(module, "SessionLocal", make)
    session = make()
    yield session
    session.close()
    engine.dispose()
