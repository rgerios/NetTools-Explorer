"""Failures found in the general review: access, collection, syslog and volume."""

import asyncio
import os
from datetime import datetime, timedelta

import pytest

from app.models import AppLog, Firewall, FirewallLog, MacEntry, ManualTopology, Switch, SwitchConfigSnapshot, SwitchMetric, SwitchPort, SyslogMessage, User

PASSWORD = "senha-de-teste"


@pytest.fixture
def api(db, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import auth
    from app.database import get_db
    from app.main import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_login_attempts", {})
    db.add_all(User(username=name, password_hash=auth.hash_password(PASSWORD), role=role) for name, role in (("admin", "admin"), ("ana", "analyst")))
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    http = TestClient(app, raise_server_exceptions=False)

    def call(method, path, token=None, **kw):
        headers = {**({"Authorization": f"Bearer {token}"} if token else {}), **kw.pop("headers", {})}
        return http.request(method, path, headers=headers, **kw)

    call.login = lambda user="admin", password=PASSWORD, ip="10.0.0.1": call("POST", "/api/auth/login", json={"username": user, "password": password}, headers={"X-Real-IP": ip})
    call.token = lambda user="admin", password=PASSWORD: call.login(user, password).json()["access_token"]
    yield call
    app.dependency_overrides.clear()


def add_switch(db, name="SW-1", ip="10.0.0.1", **kw):
    from app.crypto import encrypt_secret

    sw = Switch(name=name, ip_address=ip, username="u", password=encrypt_secret("p"), **{"vendor": "cisco_ios", **kw})
    db.add(sw)
    db.commit()
    return sw


# --- access ---


def test_wrong_passwords_block_who_tries_and_not_the_user(api, db):
    assert [api.login(password="x", ip="10.9.9.9").status_code for _ in range(6)] == [401] * 5 + [429]
    assert api.login(ip="10.9.9.9").status_code == 429
    assert api.login(ip="10.0.0.2").status_code == 200
    log = db.query(AppLog).filter(AppLog.source == "auth").one()
    assert "admin" in log.message and "10.9.9.9" in log.message


def test_many_names_from_one_address_are_blocked_and_forgotten_later(api, monkeypatch):
    from app import auth

    codes = [api.login(user=f"nome{i}", password="x", ip="10.9.9.9").status_code for i in range(21)]
    assert codes == [401] * 20 + [429]
    now = auth.time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 301)
    assert api.login().status_code == 200
    assert not auth._login_attempts


def test_impossible_passwords_are_wrong_and_not_an_error(api):
    for password in ("a" * 100, "ã" * 60, "a\x00b"):
        assert api.login(password=password).status_code == 401
    reply = api("POST", "/api/users", api.token(), json={"username": "nova", "password": "ã" * 40})
    assert reply.status_code == 422 and "72 bytes" in reply.json()["detail"][0]["msg"]


def test_changing_the_password_ends_the_other_sessions(api, db):
    old, other = api.token("ana"), api.token("ana")
    wrong = api("POST", "/api/auth/password", old, json={"current": "errada", "new": "senha-nova-1"})
    assert wrong.status_code == 400 and api("GET", "/api/auth/me", old).status_code == 200
    reply = api("POST", "/api/auth/password", old, json={"current": PASSWORD, "new": "senha-nova-1"})
    assert api("GET", "/api/auth/me", reply.json()["access_token"]).status_code == 200
    assert api("GET", "/api/auth/me", old).status_code == api("GET", "/api/auth/me", other).status_code == 401
    assert api.login("ana").status_code == 401 and api.login("ana", "senha-nova-1").status_code == 200


def test_admin_resets_a_forgotten_password(api, db):
    from app.reset_admin import reset_admin

    admin, ana = api.token(), api.token("ana")
    ids = {u.username: u.id for u in db.query(User)}
    assert api("PUT", f"/api/users/{ids['ana']}/password", ana, json={"password": "senha-nova-1"}).status_code == 403
    assert api("PUT", f"/api/users/{ids['admin']}/password", admin, json={"password": "senha-nova-1"}).status_code == 400
    assert api("PUT", f"/api/users/{ids['ana']}/password", admin, json={"password": "senha-nova-1"}).status_code == 204
    assert api("GET", "/api/auth/me", ana).status_code == 401 and api.login("ana", "senha-nova-1").status_code == 200
    db.rollback()
    password = reset_admin()
    db.expire_all()
    assert api("GET", "/api/auth/me", admin).status_code == 401 and api.login(password=password).status_code == 200


def test_a_new_user_with_the_same_name_does_not_inherit_the_session(api, db):
    admin, ana = api.token(), api.token("ana")
    api("DELETE", f"/api/users/{db.query(User).filter_by(username='ana').one().id}", admin)
    api("POST", "/api/users", admin, json={"username": "ana", "password": PASSWORD, "role": "admin"})
    assert api("GET", "/api/auth/me", ana).status_code == 401


@pytest.mark.parametrize("field, value", [("ip_address", "-f"), ("ip_address", "10.0.0.999"), ("ip_address", "a b"), ("ip_address", ""), ("port", 0), ("port", 70000), ("protocol", "ftp"), ("name", "")])
def test_switch_with_impossible_data_is_refused(api, field, value):
    data = {"name": "SW", "ip_address": "10.0.0.5", "username": "u", "password": "p", field: value}
    assert api("POST", "/api/switches", api.token(), json=data).status_code == 422


def test_null_does_not_erase_what_a_switch_needs(api, db):
    token = api.token()
    sw = api("POST", "/api/switches", token, json={"name": "SW", "ip_address": " 10.0.0.5 ", "username": "u", "password": "p", "model": "x"}).json()
    assert sw["ip_address"] == "10.0.0.5"
    reply = api("PATCH", f"/api/switches/{sw['id']}", token, json={"name": None, "password": None, "model": None, "port": 2222})
    assert reply.status_code == 200 and (reply.json()["name"], reply.json()["model"], reply.json()["port"]) == ("SW", None, 2222)
    assert db.query(Switch).one().password


# --- collection ---


def test_telnet_uses_drivers_that_exist():
    from netmiko.ssh_dispatcher import CLASS_MAPPER

    from app.collectors.switch_collector import _resolve_netmiko_device_type as resolve

    for vendor in ("cisco_ios", "cisco_nxos", "dell_os6", "dell_powerconnect", "extreme_exos", "juniper_junos"):
        assert resolve(vendor, "telnet") in CLASS_MAPPER and resolve(vendor, "ssh") in CLASS_MAPPER
    with pytest.raises(RuntimeError, match="SSH"):
        resolve("dell_os10", "telnet")


def test_changed_key_is_explained():
    from app.collectors.switch_collector import _build_conn_params

    with pytest.raises(RuntimeError, match="SWITCH_CREDENTIALS_KEY"):
        _build_conn_params(Switch(name="x", ip_address="10.0.0.1", vendor="cisco_ios", protocol="ssh", port=22, username="u", password="de outra chave"))


class FakeSwitch:
    base_prompt = "SW-1"

    def __init__(self, replies):
        self.replies = replies

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def send_command(self, command, **_):
        return self.replies.get(command, "")


def test_long_names_do_not_lose_the_collection(db, monkeypatch):
    from app.collectors import switch_collector as c

    name = "vizinho-" + "x" * 200
    cdp = f"-----\nDevice ID: {name}\n  IP address: 10.0.0.9\nPlatform: cisco,  Capabilities: Switch\nInterface: GigabitEthernet1/0/1,  Port ID (outgoing port): Gi0/1\n"
    status = f"Gi1/0/1   {'d' * 300}  connected    trunk      a-full a-1000 10/100/1000BaseTX"
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: FakeSwitch({"show interfaces status": status, "show cdp neighbors detail": cdp}))
    assert c.collect_switch_data(add_switch(db), db)["ports_collected"] == 1
    port = db.query(SwitchPort).one()
    assert len(port.uplink_remote_device) == 120 and len(port.description) == 255


def test_refused_command_is_not_saved_as_configuration(db, monkeypatch):
    from app.collectors import config_collector as c

    sw = add_switch(db)
    for reply in ("% Invalid input detected at '^' marker.", "", "% Authorization failed.", "Error: Unrecognized command found"):
        monkeypatch.setattr(c, "ConnectHandler", lambda **_: FakeSwitch({"show running-config": reply}))
        with pytest.raises(RuntimeError, match="não devolveu"):
            c.capture_switch_config(sw, db)
    assert db.query(SwitchConfigSnapshot).count() == 0
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: FakeSwitch({"show running-config": "hostname a\ninterface Gi1/0/1\n description unknown\n"}))
    assert c.capture_switch_config(sw, db).id


def test_daily_capture_tries_again_and_survives(monkeypatch):
    from app.collectors import config_monitor as m

    tried, naps = [], []

    async def nap(seconds):
        naps.append(seconds)

    monkeypatch.setattr(m.asyncio, "sleep", nap)
    monkeypatch.setattr(m, "_switch_ids", lambda: [1, 2])
    monkeypatch.setattr(m, "_capture_one", lambda i: tried.append(i) or (i == 1 or tried.count(2) == 2))
    assert asyncio.run(m.capture_all()) == [] and tried == [1, 2, 2] and naps == [3600]


def test_diff_of_a_configuration_that_changed_a_lot(api, db):
    sw = add_switch(db)
    old = [f"interface {i}\n description sala {i}" for i in range(1500)]
    new = [text.replace("sala", "ponto") for text in old]
    for day, lines in ((1, old), (2, new)):
        db.add(SwitchConfigSnapshot(switch_id=sw.id, snapshot_date=datetime(2026, 1, day).date(), raw_config="\n".join(lines), config_hash=str(day)))
    db.commit()
    start = datetime.utcnow()
    snap = db.query(SwitchConfigSnapshot).order_by(SwitchConfigSnapshot.id.desc()).first()
    lines = api("GET", f"/api/switches/{sw.id}/config/diff/{snap.id}", api.token()).json()["lines"]
    assert datetime.utcnow() - start < timedelta(seconds=5)
    assert [sum(x["op"] == op for x in lines) for op in ("context", "del", "add")] == [1500, 1500, 1500]
    assert [x["text"] for x in lines if x["op"] != "del"] == "\n".join(new).splitlines()


# --- syslog ---


def test_parser_edges():
    from app.syslog.parser import parse_syslog_line as parse

    assert parse("Dec  1 10:00:00 sw1 %LINK-3-UPDOWN: Interface Gi1/0/1, changed state to down")["severity_label"] == "ERR"
    assert parse("<189>1: %LINK-3-UPDOWN: x")["severity"] == 5  # what the switch sent wins
    assert parse("<187>linha um\nlinha dois")["severity"] == 3
    long = parse(f"%{'A' * 80}-5-{'B' * 80}: x\x00")
    assert len(long["mnemonic"]) == 64 and "\x00" not in long["raw_message"]


def test_tcp_messages_with_and_without_size():
    from app.syslog.server import split_messages as split

    assert split(b"<1>a\n<2>b\n<3>c") == ([b"<1>a", b"<2>b"], b"<3>c")
    assert split(b"4 <1>a7 <2>b\nxd<3>") == ([b"<1>a", b"<2>b\nxd"[:7]], b"<3>")
    assert split(b"10 <1>a") == ([], b"10 <1>a")
    assert split(b"x" * 70000)[1] == b""


def test_syslog_waits_for_the_database(db, monkeypatch):
    from app.syslog import server

    sw = add_switch(db, name="SW-A")
    w = server.SyslogWriter()
    w.add("<189>1: %SYS-5-CONFIG_I: um", "10.0.0.1", "udp")
    w.add("<189>SW-A 2: %SYS-5-CONFIG_I: dois", "10.0.0.77", "udp")
    works = server.SessionLocal
    monkeypatch.setattr(server, "SessionLocal", lambda: _Broken())
    with pytest.raises(ConnectionError):
        w.flush()
    w.add("<189>3: %SYS-5-CONFIG_I: três", "10.0.0.88", "udp")
    monkeypatch.setattr(server, "SessionLocal", works)
    assert w.flush() == 3 and w.flush() == 0
    rows = db.query(SyslogMessage).order_by(SyslogMessage.id).all()
    assert [(r.message, r.switch_id) for r in rows] == [("um", sw.id), ("dois", sw.id), ("três", None)]
    assert db.query(AppLog).filter_by(source="syslog_correlation").count() == 1


class _Broken:
    def query(self, *_):
        raise ConnectionError("banco fora do ar")

    def rollback(self):
        pass

    def close(self):
        pass


def test_firewall_logs_wait_for_the_database(db, monkeypatch):
    from app.firewall import collector as f

    db.add(Firewall(source_ip="10.0.0.1", vendor="sonicwall", name="FW", authorized=True, timezone="UTC"))
    db.commit()
    c = f.FirewallCollector()
    c.flush()
    raw = 'id=firewall sn=18B169000000 time="{:%Y-%m-%d %H:%M:%S} UTC" fw=1.1.1.1 pri=6 c=262144 m=98 src=10.1.1.5:5000:X0 dst=8.8.8.8:53:X1 proto=udp/dns'
    now = datetime.utcnow().replace(second=10, microsecond=0)
    works = f.SessionLocal
    assert c.handle(raw.format(now), "10.0.0.1", now)
    monkeypatch.setattr(f, "SessionLocal", lambda: _Broken())
    with pytest.raises(ConnectionError):
        c.flush()
    assert c.handle(raw.format(now), "10.0.0.1", now)
    monkeypatch.setattr(f, "SessionLocal", works)
    c.flush()
    assert db.query(FirewallLog).one().records == 2


def test_imported_file(api, db):
    sw = add_switch(db, name="SW-A")
    text = b"Dec  1 10:00:00 SW-A 1: %LINK-3-UPDOWN: Interface Gi1/0/1, changed state to down\x00\n\n\x00\noutra linha\n"
    reply = api("POST", "/api/syslogs/upload", api.token(), files={"file": ("a.log", text)})
    assert reply.json()["inserted"] == 2
    assert [(r.switch_id, r.severity) for r in db.query(SyslogMessage).order_by(SyslogMessage.id)] == [(sw.id, 3), (None, 6)]
    assert api("POST", "/api/syslogs/upload", api.token(), files={"file": ("a.log", b"x" * (20 * 1024 * 1024 + 1))}).status_code == 413


# --- volume ---


def test_removing_a_switch_leaves_its_history_to_the_database(db):
    from sqlalchemy import event

    sw = add_switch(db)
    db.add_all([SwitchMetric(switch_id=sw.id), MacEntry(switch_id=sw.id, mac_address="a", port_name="b"), SyslogMessage(switch_id=sw.id, source_ip="1", message="m", raw_message="m")])
    db.commit()
    read = []
    event.listen(db.get_bind(), "before_cursor_execute", lambda c, cur, sql, *a: read.append(sql))
    db.delete(db.get(Switch, sw.id))
    db.commit()
    assert not [s for s in read if "FROM switch_metrics" in s or "FROM syslog_messages" in s or s.startswith("UPDATE syslog")]
    assert (db.query(SwitchMetric).count(), db.query(MacEntry).count(), db.query(SyslogMessage.switch_id).all()) == (0, 0, [(None,)])


def test_screens_share_one_overview(api, db, monkeypatch):
    from app.routers import insights

    built = []
    monkeypatch.setattr(insights, "_answers", {})
    monkeypatch.setattr(insights, "build_environment_overview", lambda db, hours: built.append(hours) or {"n": len(built)})
    token = api.token()
    ask = lambda query: api("GET", f"/api/insights/overview?{query}", token).json()["n"]
    assert [ask("hours=24"), ask("hours=24"), ask("hours=168"), ask("hours=24&fresh=true"), ask("hours=24")] == [1, 1, 2, 3, 3]


def test_briefing_counts_every_message(db):
    from app.analytics.syslog_insights import build_syslog_briefing

    sw, now = add_switch(db), datetime.utcnow()
    for i in range(6):
        db.add(SyslogMessage(switch_id=sw.id, source_ip="10.0.0.2", severity=5, severity_label="NOTICE", mnemonic="LINK-5-X", message=f"Interface Gi1/0/1 changed state to {'up' if i % 2 else 'down'}", raw_message="r", received_at=now - timedelta(minutes=i)))
    db.add(SyslogMessage(source_ip="10.0.0.3", severity=2, severity_label="CRIT", message="backup", raw_message="r", received_at=now))
    db.commit()
    b = build_syslog_briefing(db, 24)
    assert (b["total_messages"], b["critical_count"], b["by_severity"]) == (7, 1, {"NOTICE": 6, "CRIT": 1})
    assert b["flapping_ports"][0]["occurrences"] == 6 and b["top_mnemonics"] == [{"mnemonic": "LINK-5-X", "count": 6}]
    assert b["ip_mismatches"][0]["seen_from_ips"] == ["10.0.0.2"] and b["top_switches"][0]["worst_severity_label"] == "NOTICE"


def test_failed_upload_keeps_the_previous_image(api, db, monkeypatch):
    diagram = ManualTopology(name="x")
    db.add(diagram)
    db.commit()
    path, token = f"/api/manual-topology/{diagram.id}/background", api.token()
    send = lambda content: api("POST", path, token, files={"file": ("a.png", content, "image/png")})
    assert send(b"um").status_code == 200
    assert send(b"x" * (8 * 1024 * 1024 + 1)).status_code == 400
    assert api("GET", path, token).content == b"um"
    assert send(b"dois").status_code == 200 and api("GET", path, token).content == b"dois"
    assert len(os.listdir("uploads/topology")) == 1
