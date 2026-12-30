"""One instance per client: a user of one gets nothing from another, in the API
and in the reports, even with the same user name, password and .env."""

import os
import re
from datetime import datetime, timedelta

import pytest

from app.models import Alert, ManualTopology, NotificationSettings, Switch, SwitchMetric, User

PUBLIC = {("POST", "/api/auth/login"), ("GET", "/api/health")}
PASSWORD = "mesma-senha-1"


def fill(session, client):
    from app.auth import hash_password

    now = datetime.utcnow()
    sw = Switch(name=f"SW-{client}", ip_address="10.0.0.1", vendor="cisco_ios", username="a", password="b")
    session.add_all([
        User(username="admin", password_hash=hash_password(PASSWORD), role="admin"), User(username="leitura", password_hash=hash_password(PASSWORD), role="analyst"),
        User(username=f"so-{client}".lower(), password_hash=hash_password(PASSWORD), role="admin"), sw, NotificationSettings(id=1, client_name=f"Cliente {client}"),
        Alert(kind="port-scan", subject="10.0.0.9", severity="critical", started_at=now - timedelta(minutes=5), hypothesis=f"visto em {client}",
              evidence={"subject_name": f"PC-{client}", "facts": [], "lists": [], "samples": 3}),
    ])
    session.flush()
    session.add(SwitchMetric(switch_id=sw.id, recorded_at=now - timedelta(minutes=9), reachable=True, packet_loss_pct=0))
    session.commit()


@pytest.fixture
def clients(db, monkeypatch, tmp_path):
    """Two instances of the application, each with its own database."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app import auth, schema
    from app.database import get_db
    from app.main import app
    from app.routers import reports

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(reports, "log_event", lambda **kw: None)
    monkeypatch.setattr(auth, "_login_attempts", {})
    url = os.environ["TEST_DATABASE_URL"]
    with db.get_bind().begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS other CASCADE"))
        conn.execute(text("CREATE SCHEMA other"))
    engine = create_engine(url, connect_args={"options": "-csearch_path=other"})
    monkeypatch.setattr(schema, "engine", engine)
    schema.prepare_database()
    other = sessionmaker(bind=engine, autoflush=False)()
    fill(db, "ALFA")
    fill(other, "BETA")
    http = TestClient(app, raise_server_exceptions=False)

    def call(where, method, path, token=None, **kw):
        app.dependency_overrides[get_db] = lambda: {"ALFA": db, "BETA": other}[where]
        return http.request(method, path, headers={"Authorization": f"Bearer {token}"} if token else {}, **kw)

    call.login = lambda where, user="admin": call(where, "POST", "/api/auth/login", json={"username": user, "password": PASSWORD})
    call.sessions = {"ALFA": db, "BETA": other}
    yield call
    app.dependency_overrides.clear()
    other.close()
    engine.dispose()


def routes():
    from app.main import app

    found = [(m.upper(), re.sub(r"\{[^}]+\}", "1", path)) for path, methods in app.openapi()["paths"].items() for m in methods]
    assert len(found) > 100
    return [r for r in found if r not in PUBLIC]


def test_no_route_accepts_a_session_of_another_client(clients):
    token = clients.login("ALFA").json()["access_token"]
    assert clients("ALFA", "GET", "/api/switches", token).status_code == 200
    paths = routes()
    assert ("GET", "/api/reports/month.pdf") in paths
    for method, path in paths:
        assert clients("BETA", method, path, token).status_code == 401, (method, path)
        assert clients("BETA", method, path).status_code == 401, (method, path)


def test_users_belong_to_one_client(clients):
    assert clients.login("ALFA", "so-alfa").status_code == 200
    assert clients.login("BETA", "so-alfa").status_code == 401


def test_nothing_is_served_outside_the_api():
    from app.main import app

    paths = {getattr(r, "path", "/api/") for r in app.routes}  # an included router has no path of its own
    assert {p for p in paths if not p.startswith("/api/")} == {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    assert all(path.startswith("/api/") for _, path in routes())


def test_each_client_sees_only_its_own_data_in_reports(clients, monkeypatch):
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    month = f"{datetime.utcnow() - timedelta(hours=3):%Y-%m}"
    for mine, theirs in (("ALFA", "BETA"), ("BETA", "ALFA")):
        token = clients.login(mine).json()["access_token"]
        alert = clients.sessions[mine].query(Alert).one().id
        for path in ("/api/reports/summary", f"/api/reports/month.pdf?month={month}", f"/api/reports/incidents/{alert}", "/api/switches", "/api/alerts"):
            reply = clients(mine, "GET", path, token)
            text = reply.content.decode("latin-1")
            assert reply.status_code == 200 and mine in text and theirs not in text, path


def test_reader_changes_nothing(clients):
    token = clients.login("ALFA", "leitura").json()["access_token"]
    allowed = [(m, p) for m, p in routes() if m != "GET" and clients("ALFA", m, p, token).status_code != 403]
    # Their own password and questions, and a test from the server that stores nothing
    # of the network. Asking needs the permission of the administrator (test_ai.py).
    assert sorted(allowed) == [("DELETE", "/api/ai/questions"), ("POST", "/api/ai/ask"), ("POST", "/api/ai/preview"), ("POST", "/api/auth/password"), ("POST", "/api/tools/connect"), ("POST", "/api/tools/traceroute")]


def test_diagram_image_needs_a_session(clients):
    db = clients.sessions["ALFA"]
    d = ManualTopology(name="x", background_image_url="/uploads/topology/a.png")
    db.add(d)
    db.commit()
    os.makedirs("uploads/topology")
    open("uploads/topology/a.png", "wb").write(b"img")
    token = clients.login("ALFA").json()["access_token"]
    path = f"/api/manual-topology/{d.id}/background"
    assert clients("ALFA", "GET", path, token).content == b"img" and clients("ALFA", "GET", path).status_code == 401
    assert clients("ALFA", "GET", d.background_image_url).status_code == 404
