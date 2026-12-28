"""The UniFi reading, against a small controller that speaks HTTPS here."""

import json
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.wifi.unifi import CertificateChanged, Controller, LoginError, TooManyLogins, UnifiError, parse_ap, parse_radios, parse_station


def ap(n, name, state=1, **more):
    return {
        "type": "uap", "mac": f"0c:11:22:33:44:{n:02x}", "name": name, "model": "U6-Pro", "version": "6.7.1", "ip": f"10.9.0.{n}", "adopted": True, "state": state,
        "uptime": 5000, "last_seen": int(time.time()) - 1200 * (state != 1), "num_sta": 2, "satisfaction": 95, "system-stats": {"cpu": "7.5", "mem": "40.1"}, "uplink": {"type": "wire"},
        "radio_table": [{"name": "wifi0", "radio": "ng", "ht": "20"}, {"name": "wifi1", "radio": "na", "ht": 80}],
        "radio_table_stats": [
            {"name": "wifi0", "radio": "ng", "channel": 6, "cu_total": 81, "num_sta": 1, "tx_packets": "700", "tx_retries": "300", "satisfaction": -1},
            {"name": "wifi1", "radio": "na", "channel": 36, "cu_total": 10, "num_sta": 1, "tx_packets": 0, "tx_retries": 0},
        ],
    } | more


def station(n, ap_n, **more):
    return {"mac": f"aa:bb:cc:00:00:{n:02x}", "ap_mac": f"0c:11:22:33:44:{ap_n:02x}", "hostname": f"celular-{n}", "ip": f"10.9.1.{n}", "essid": "Rede-Corporativa", "radio": "na", "channel": 36, "signal": -50, "rssi": 45, "is_wired": False} | more


def certificate(folder, name):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key, who, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]), datetime.now(timezone.utc)
    cert = x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=9)).sign(key, hashes.SHA256())
    path = folder / f"{name}.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))
    return str(path)


class Fake:
    def __init__(self, folder):
        self.folder, self.os, self.password, self.role = folder, False, "certa", "readonly"
        self.devices, self.stations, self.logins, self.seen, self.valid = [ap(1, "AP-Sala")], [station(1, 1)], 0, [], set()
        self.login_reply = self.broken = None
        self.server = None
        self.start("um")

    def start(self, cert, port=0):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, status, body, headers=()):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.seen.append(("POST", self.path, body))
                if self.path == ("/api/auth/login" if fake.os else "/api/login"):
                    fake.logins += 1
                    if fake.login_reply:
                        return self.reply(*fake.login_reply)
                    if body["password"] != fake.password:
                        return self.reply(403, {"code": "x"}) if fake.os else self.reply(400, {"meta": {"rc": "error", "msg": "api.err.Invalid"}, "data": []})
                    token = f"s{fake.logins}"
                    fake.valid = {token}
                    return self.reply(200, {"meta": {"rc": "ok"}, "data": []}, [("Set-Cookie", f"unifises={token}; Path=/; Secure; HttpOnly"), ("Set-Cookie", "csrf_token=abc; Path=/")])
                self.reply(200 if self.path.endswith("logout") else 404, {})

            def do_GET(self):
                fake.seen.append(("GET", self.path, None))
                if self.path == "/":
                    return self.reply(200, b"<html>UniFi OS</html>") if fake.os else self.reply(302, b"", [("Location", "/manage")])
                path = self.path.removeprefix("/proxy/network") if fake.os else self.path
                if fake.os and path == self.path:
                    return self.reply(404, {})
                if not any(f"unifises={v}" in (self.headers["Cookie"] or "") for v in fake.valid):
                    return self.reply(401, {"meta": {"rc": "error", "msg": "api.err.LoginRequired"}, "data": []})
                if fake.broken and path.endswith(fake.broken):
                    return self.reply(500, b"<html>")
                data = {
                    "/api/self/sites": [{"name": "default", "desc": "Matriz", "role": fake.role}], "/api/s/default/stat/device": fake.devices,
                    "/api/s/default/stat/sta": fake.stations, "/api/s/default/stat/sysinfo": [{"version": "9.4.19"}],
                }.get(path)
                self.reply(200 if data is not None else 404, {"meta": {"rc": "ok"}, "data": data or []})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate(self.folder, cert))
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def unifi(tmp_path):
    fake = Fake(tmp_path)
    yield fake
    fake.stop()


def connect(fake, password="certa", fingerprint=None):
    return Controller("127.0.0.1", fake.port, "leitura", password, fingerprint)


@pytest.mark.parametrize("on_os", [False, True])
def test_reads_both_kinds_of_controller(unifi, on_os):
    unifi.os = on_os
    c = connect(unifi)
    snap = c.read()
    assert (snap.version, snap.read_only, len(snap.fingerprint)) == ("9.4.19", True, 64)
    a = snap.aps[0]
    assert (a.name, a.state, a.site, a.cpu_pct, a.mesh) == ("AP-Sala", "online", "Matriz", 7.5, False)
    assert [(r.band, r.channel, r.width, r.busy_pct, r.retries_pct, r.satisfaction) for r in a.radios] == [("2.4", 6, 20, 81, 30.0, None), ("5", 36, 80, 10, None, None)]
    assert (snap.stations[0].name, snap.stations[0].signal) == ("celular-1", -50)
    c.read()
    assert unifi.logins == 1  # the same session
    unifi.valid.clear()
    assert c.read().aps and unifi.logins == 2  # ended there: logs in again
    c.close()
    posts = {p for m, p, _ in unifi.seen if m == "POST"}
    assert posts == ({"/api/auth/login", "/api/auth/logout"} if on_os else {"/api/login", "/api/logout"})  # nothing that changes it


def test_what_can_go_wrong(unifi):
    for on_os in (False, True):
        unifi.os = on_os
        with pytest.raises(LoginError, match="recusados"):
            connect(unifi, "errada").read()
    unifi.login_reply = (499, {"code": "MFA_AUTH_REQUIRED"})
    with pytest.raises(LoginError, match="duas etapas"):
        connect(unifi).read()
    unifi.login_reply = (429, {"code": "AUTHENTICATION_FAILED_LIMIT_REACHED"})
    with pytest.raises(TooManyLogins):
        connect(unifi).read()
    unifi.login_reply = None
    unifi.broken = "/stat/device"
    with pytest.raises(UnifiError, match="inesperada"):
        connect(unifi).read()
    unifi.broken = "/stat/sta"
    snap = connect(unifi).read()
    assert snap.aps and snap.stations is None and snap.version  # the access points still count
    with pytest.raises(UnifiError, match="recusou a conexão"):
        Controller("127.0.0.1", 1, "u", "p").read()


def test_password_does_not_go_to_another_certificate(unifi):
    first = connect(unifi).read().fingerprint
    unifi.stop()
    unifi.start("dois", unifi.port)
    unifi.seen.clear()
    with pytest.raises(CertificateChanged):
        connect(unifi, fingerprint=first).read()
    assert unifi.seen == []


def test_strange_answers_do_not_break():
    assert parse_ap({"type": "usw", "mac": "0c:11:22:33:44:55"}, "x") is None
    assert parse_ap({"type": "uap", "mac": None}, "x") is None
    odd = parse_ap({"type": "uap", "mac": "0C-11-22-33-44-55", "name": "a\x00b", "state": "zz", "system-stats": "no", "uplink": [], "radio_table_stats": [None, {"radio": "??"}, {"radio": "ng", "channel": "auto", "cu_total": "nan", "tx_packets": {}}], "num_sta": True}, "x")
    assert (odd.name, odd.state, odd.clients, odd.radios[0].channel, odd.radios[0].busy_pct) == ("ab", "other", None, None, None)
    assert parse_radios({}) == [] and parse_station({"mac": "aa:bb:cc:dd:ee:ff", "is_wired": True}) is None
    assert parse_station(station(1, 1, signal=45)).signal is None  # a positive number is not dBm


# --- with the database ---


@pytest.fixture
def net(db, unifi):
    from app.crypto import encrypt_secret
    from app.models import MacEntry, Switch, SwitchPort, WifiController
    from app.wifi import sync

    sync._open.clear()
    core, access = (Switch(name=n, ip_address=ip, username="u", password="x", status="online", last_collected_at=datetime.utcnow()) for n, ip in (("CORE", "10.9.9.1"), ("ACESSO", "10.9.9.2")))
    db.add_all([core, access])
    db.flush()
    db.add_all([
        SwitchPort(switch_id=core.id, name="Te1/0/1", status="up", port_type="trunk", is_uplink=True, uplink_remote_device="ACESSO"),
        SwitchPort(switch_id=access.id, name="Gi1/0/8", status="up", port_type="access"),
        MacEntry(switch_id=core.id, mac_address="0C11.2233.4401", port_name="TenGigabitEthernet1/0/1"),
        MacEntry(switch_id=access.id, mac_address="0c:11:22:33:44:01", port_name="GigabitEthernet1/0/8"),
    ])
    c = WifiController(name="Principal", host="127.0.0.1", port=unifi.port, username="leitura", password=encrypt_secret("certa"))
    db.add(c)
    db.commit()

    class Net:
        controller, access_id = c.id, access.id

        def read(self):
            sync.collect(c.id)
            db.expire_all()

        def ap(self):
            from app.models import WifiAp

            return db.query(WifiAp).order_by(WifiAp.mac).first()

        def alerts(self):
            from app.models import Alert

            return db.query(Alert).order_by(Alert.id).all()

    return Net()


def test_finds_the_port_and_not_the_uplink(net, db):
    net.read()
    assert (net.ap().switch_id, net.ap().switch_port) == (net.access_id, "Gi1/0/8")


def test_port_of_ap_that_announces_as_bridge(net, db):
    from app.models import SwitchPort

    port = db.query(SwitchPort).filter_by(name="Gi1/0/8").one()
    port.is_uplink, port.uplink_remote_device = True, "ap-sala"
    db.commit()
    net.read()
    assert net.ap().switch_port == "Gi1/0/8"


def test_ap_down_opens_and_closes_one_alert(net, db, unifi):
    from app.models import MacEntry, Switch, SwitchPort

    net.read()
    assert net.alerts() == []
    db.query(MacEntry).delete()  # the switch forgets who is down
    db.query(SwitchPort).filter_by(name="Gi1/0/8").one().status = "down"
    db.commit()
    unifi.devices = [ap(1, "AP-Sala", state=0, last_seen=int(time.time()) - 60)]
    net.read()
    assert net.ap().state == "offline" and net.ap().radios == [] and net.alerts() == []  # not long enough
    unifi.devices = [ap(1, "AP-Sala", state=0)]
    net.ap().offline_since = datetime.utcnow() - timedelta(minutes=20)
    db.commit()
    net.read()
    net.read()
    (alert,) = net.alerts()
    assert alert.subject == "0c:11:22:33:44:01" and alert.ended_at is None and "sem link" in alert.hypothesis and "ACESSO" in alert.hypothesis
    db.get(Switch, net.access_id).last_collected_at = datetime.utcnow() - timedelta(hours=1)
    db.commit()
    net.read()
    assert "não é conhecido" in net.alerts()[0].hypothesis  # what is known is older than the fall
    db.get(Switch, net.access_id).status = "offline"
    db.commit()
    net.read()
    assert "também não responde" in net.alerts()[0].hypothesis
    unifi.devices = [ap(1, "AP-Sala")]
    net.read()
    assert net.alerts()[0].ended_at and net.ap().offline_since is None


def test_syslog_of_the_port_is_the_evidence(net, db, unifi):
    from app.models import SyslogMessage

    now = datetime.utcnow()
    unifi.devices = [ap(1, "AP-Sala", state=0)]
    for port in ("GigabitEthernet1/0/80", "GigabitEthernet1/0/8"):
        db.add(SyslogMessage(switch_id=net.access_id, source_ip="10.9.9.2", severity=3, severity_label="ERR", message=f"Interface {port}, changed state to down", raw_message="x", received_at=now - timedelta(minutes=19)))
    db.commit()
    net.read()
    (alert,) = net.alerts()
    assert alert.evidence["facts"][-1]["text"].endswith("1/0/8, changed state to down") and "energia" in alert.hypothesis


def test_unreachable_controller_says_nothing_about_the_aps(net, db, unifi):
    from app.analytics.environment import build_environment_overview
    from app.models import WifiController

    net.read()
    unifi.stop()
    net.read()
    c = db.get(WifiController, net.controller)
    assert c.last_error and not c.paused and net.alerts() == [] and net.ap().state == "online"
    c.last_ok_at = datetime.utcnow() - timedelta(hours=1)
    db.commit()
    assert any(f["category"] == "wifi-controller" for f in build_environment_overview(db)["findings"])
    from app.models import User
    from app.routers.wifi import _overview

    out = _overview(db, User(username="a", role="analyst"))
    assert out["aps"][0]["state"] == "unknown" and out["totals"]["online"] == 0 and "username" not in out["controllers"][0]
    unifi.start("um", unifi.port)


def test_wrong_password_is_not_tried_again(net, db, unifi):
    from app.models import AppLog, WifiController
    from app.wifi import sync

    unifi.password = "outra"
    net.read()
    assert db.get(WifiController, net.controller).paused and sync._due() == []
    assert "certa" not in " ".join(m for (m,) in db.query(AppLog.message))
    unifi.password = "certa"
    net.read()
    assert not db.get(WifiController, net.controller).paused


def test_removed_ap_goes_away_with_its_alert(net, db, unifi):
    unifi.devices = [ap(1, "AP-Sala", state=0)]
    net.read()
    assert net.alerts()[0].ended_at is None
    unifi.devices = []
    net.read()
    assert net.ap() is None and net.alerts()[0].ended_at


def test_quality_needs_time_and_respects_the_limits(net, db, unifi):
    from app.models import WifiController, WifiSample
    from app.wifi.health import get_settings, problems

    unifi.stations = [station(n, 1, signal=-82) for n in range(1, 4)] + [station(9, 1, is_wired=True), station(8, 7)]
    net.read()
    assert [p.kind for p in problems(db)[net.ap().id]] == ["weak"]  # one sample is not a trend
    for _ in range(2):
        db.get(WifiController, net.controller).last_sample_at = None
        db.commit()
        net.read()
    assert db.query(WifiSample).count() == 6
    assert sorted(p.kind for p in problems(db)[net.ap().id]) == ["busy", "retries", "weak"]
    s = get_settings(db)
    s.busy_pct, s.retries_pct, s.weak_signal_dbm = 90, 50, -90
    db.commit()
    assert problems(db) == {}


def test_ap_port_is_not_a_rogue_switch(net, db):
    from app.analytics.environment import build_environment_overview
    from app.models import MacEntry

    for n in range(9):
        db.add(MacEntry(switch_id=net.access_id, mac_address=f"aabb.cc00.00{n:02x}", port_name="Gi1/0/8"))
    db.commit()
    assert any(f["category"] == "rogue" for f in build_environment_overview(db)["findings"])
    net.read()
    assert not any(f["category"] == "rogue" for f in build_environment_overview(db)["findings"])


@pytest.fixture
def api(net, db):
    from fastapi import Depends
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.main import app
    from app.models import User
    from app.wifi import sync

    db.add_all([User(username="chefe", password_hash="x", role="admin"), User(username="ana", password_hash="x", role="analyst")])
    db.commit()

    def sessions():
        s = sync.SessionLocal()
        try:
            yield s
        finally:
            s.close()

    who = {"name": "chefe"}
    app.dependency_overrides[get_db] = sessions
    app.dependency_overrides[get_current_user] = lambda s=Depends(get_db): s.query(User).filter_by(username=who["name"]).one()
    c = TestClient(app)
    c.who = who
    yield c
    app.dependency_overrides.clear()


def test_screens(api, net, db, unifi):
    url = f"/api/wifi/controllers/{net.controller}"
    out = api.post(f"{url}/collect").json()
    assert out["totals"] == {"aps": 1, "online": 1, "offline": 0, "unknown": 0, "clients": 2, "with_problems": 0}
    assert (out["aps"][0]["switch_name"], out["aps"][0]["switch_port"], out["aps"][0]["port_status"]) == ("ACESSO", "Gi1/0/8", "up")
    assert "certa" not in json.dumps(out) and "password" not in json.dumps(out)
    for q, n in (("celular", 1), ("AA-BB-CC", 1), ("corporativa", 1), ("nada", 0), ("%", 0)):
        assert api.get("/api/wifi/clients", params={"q": q}).json()["total"] == n, q
    h = api.get(f"/api/wifi/aps/{net.ap().id}/history").json()
    assert h["bands"] == ["2.4", "5"] and h["series"][-1]["busy_2.4"] == 81
    topology = api.get("/api/switches/topology").json()
    assert next(n for n in topology["nodes"] if n["name"] == "ACESSO")["connected_devices"] == [{"port_name": "Gi1/0/8", "device_type": "ap", "device_name": "AP-Sala", "device_ip": "10.9.0.1"}]
    body = {"name": "Principal", "host": "localhost", "port": unifi.port, "username": "leitura", "enabled": True}
    assert api.put(url, json=body).status_code == 422  # a new address asks for the password
    assert api.put(url, json=body | {"host": "127.0.0.1"}).status_code == 200
    assert api.post("/api/wifi/controllers", json=body | {"host": "https://x:1", "password": "x"}).status_code == 422
    assert api.post("/api/wifi/controllers", json=body | {"host": "127.0.0.1", "password": "x"}).status_code == 409
    api.who["name"] = "ana"
    assert api.get("/api/wifi").status_code == 200 and api.post(f"{url}/collect").status_code == 403


def test_new_certificate_has_to_be_accepted(api, net, unifi):
    url = f"/api/wifi/controllers/{net.controller}"
    api.post(f"{url}/collect")
    unifi.stop()
    unifi.start("dois", unifi.port)
    assert "certificado" in api.post(f"{url}/collect").json()["controllers"][0]["last_error"]
    assert api.post(f"{url}/accept-certificate").json()["controllers"][0]["last_error"] is None


def test_alert_is_shown_notified_and_removed(api, net, db, unifi):
    from app.crypto import encrypt_secret
    from app.models import NotificationChannel, NotificationEvent
    from app.notify import service as notify

    db.add_all([NotificationChannel(name=g, kind="webhook", secret=encrypt_secret("{}"), group=g, last_report="") for g in ("wifi", "security", "all")])
    db.commit()
    unifi.devices = [ap(1, "AP-Sala", state=0)]
    net.read()
    notify.collect(db, datetime.utcnow())
    told = {db.get(NotificationChannel, e.channel_id).name for e in db.query(NotificationEvent)}
    assert told == {"wifi", "all"}
    (shown,) = api.get("/api/alerts", params={"group": "wifi"}).json()["alerts"]
    assert shown["title"] == "AP fora do ar" and shown["subject_name"] == "AP-Sala"
    assert api.get("/api/alerts", params={"group": "security"}).json()["alerts"] == []
    from app.models import Alert
    from app.reports.incident import timeline

    assert timeline(db, db.get(Alert, shown["id"]))["steps"][0]["title"] == "AP parou de responder"
    assert api.delete(f"/api/wifi/controllers/{net.controller}").json()["aps"] == []
    assert api.get("/api/alerts", params={"status": "closed", "group": "wifi"}).json()["open_count"] == 0
