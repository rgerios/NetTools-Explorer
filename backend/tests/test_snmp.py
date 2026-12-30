from datetime import datetime, timedelta

import pytest

from app.collectors import hardware, snmp
from tests.snmp_sample import raw


def test_build():
    d, arp = hardware.build(raw())
    assert (d["model"], d["serial_number"], d["firmware_version"], d["uptime_seconds"]) == ("C9300-24P", "FOC0000TEST", "17.9.4", 86405)
    assert (d["temperature_c"], d["temp_status"], len(d["temperatures"])) == (34, "ok", 1)  # the one of the SFP is not of the switch
    assert d["fans"] == [{"name": "Fan 1", "status": "ok", "rpm": None}]
    assert [p["status"] for p in d["power_supplies"]] == ["ok", "fault"]
    ports = {p["names"][0]: p for p in d["ports"]}
    assert set(ports) == {"gigabitethernet1/0/1", "gigabitethernet1/0/2", "tengigabitethernet1/1/1", "tengigabitethernet1/1/2"}
    assert ports["gigabitethernet1/0/1"]["poe"] == {"supported": True, "status": "delivering", "watts": 6.4, "max_watts": 30.0, "pd_class": "Classe 3"}
    assert ports["gigabitethernet1/0/2"]["poe"]["status"] == "off"  # placed by its number
    assert ports["tengigabitethernet1/1/1"]["sfp"] == {"present": True, "model": "SFP-10G-LR", "serial": "SFP00001", "tx_dbm": -2.2, "rx_dbm": -27.1, "temp_c": 41.5, "status": "warn"}
    assert ports["gigabitethernet1/0/1"]["changed_seconds"] == 80400
    lag = d["lags"][0]
    assert (lag["name"], lag["protocol"], lag["mode"], lag["status"], lag["aggregate_mbps"]) == ("Po1", "LACP", "passive", "degraded", 10000)
    assert [m["status"] for m in lag["members"]] == ["bundled", "suspended"]
    assert (d["poe"]["budget_watts"], d["poe"]["used_watts"], d["poe"]["fault"]) == (370, 320, False)
    assert arp[0] == {"ip_address": "10.1.10.5", "mac": "00aabbccdd01", "interface": "Vl10", "vlan_id": 10}


def test_build_with_almost_nothing():
    d, arp = hardware.build({"system": {"descr": None, "uptime": None, "name": None, "engine_time": None}, "failed": []})
    assert (d["temperature_c"], d["temp_status"], d["fans"], d["ports"], arp, d["poe"]["supported"]) == (None, "unknown", [], [], [], False)
    # No opinion from the switch is not the same as good.
    r = raw()
    r["climit_reached"] = {}
    d = hardware.build(r)[0]
    assert d["temp_status"] == "unknown" and next(p["sfp"] for p in d["ports"] if "sfp" in p)["status"] == "unknown"


def test_dell(monkeypatch):
    base = {"system": {"descr": b"Dell EMC Networking N1524P, 6.6.3.10, Linux", "uptime": 100, "name": b"d", "engine_time": None}, "failed": []}
    d = hardware.build({**base, "dfan_descr": {(1,): b"Fan 1"}, "dfan_state": {(1,): 1}, "dfan_speed": {(1,): 5200}, "dpsu_state": {(1,): 1, (2,): 5}, "dtemp_value": {(1,): 41}, "dtemp_state": {(1,): 2}})[0]
    assert (d["fans"], d["temperature_c"], d["temp_status"]) == ([{"name": "Fan 1", "status": "ok", "rpm": 5200}], 41, "warn")
    assert [p["status"] for p in d["power_supplies"]] == ["ok", "absent"]
    d = hardware.build({**base, "ochassis_tag": {(1,): b"ABC1234"}, "ochassis_temp": {(1,): 38}, "opsu_state": {(1,): 1, (2,): 2}, "ofan_state": {(1,): 8}})[0]
    assert (d["serial_number"], d["temperature_c"], [p["status"] for p in d["power_supplies"]], d["fans"][0]["status"]) == ("ABC1234", 38, ["ok", "fault"], "fault")


@pytest.fixture
def client(db):
    from fastapi.testclient import TestClient

    from app import auth, main
    from app.database import get_db
    from app.models import User

    user = User(username="a", password_hash="x", role="admin")
    main.app.dependency_overrides = {auth.get_current_user: lambda: user, get_db: lambda: db}
    yield TestClient(main.app), user
    main.app.dependency_overrides = {}


SWITCH = {"name": "SW-1", "ip_address": "10.1.0.1", "username": "u", "password": "p"}
V3 = {"snmp_version": "3", "snmp_username": "leitura", "snmp_auth_protocol": "sha", "snmp_auth_password": "autenticar1", "snmp_priv_protocol": "aes", "snmp_priv_password": "cifrar1234"}


def test_registration(client, db):
    from app.models import Switch

    http, user = client
    assert http.post("/api/switches", json={**SWITCH, "snmp_version": "2c"}).status_code == 422
    assert http.post("/api/switches", json={**SWITCH, **V3, "snmp_priv_password": None}).status_code == 422
    assert http.post("/api/switches", json={**SWITCH, **V3, "snmp_auth_protocol": None}).status_code == 422
    r = http.post("/api/switches", json={**SWITCH, **V3})
    assert r.status_code == 201 and "autenticar1" not in r.text and "password" not in r.text and r.json()["snmp_port"] == 161
    sw = db.get(Switch, r.json()["id"])
    assert "autenticar1" not in sw.snmp_auth_password
    assert snmp.access_of(sw).priv_password == "cifrar1234"

    # Not typed again: kept. Another field changed: SNMP stays as it was.
    url = f"/api/switches/{sw.id}"
    assert http.patch(url, json={"snmp_version": "3", "snmp_auth_password": None, "name": "SW-2"}).status_code == 200
    assert snmp.access_of(sw).auth_password == "autenticar1"
    # A saved password is not sent to another address.
    assert http.patch(url, json={"ip_address": "10.1.0.2"}).status_code == 422
    db.refresh(sw)
    assert sw.ip_address == "10.1.0.1"
    assert http.patch(url, json={"snmp_version": "2c"}).status_code == 422
    assert http.patch(url, json={"snmp_version": "2c", "snmp_community": "so-leitura"}).status_code == 200
    assert (sw.snmp_username, sw.snmp_auth_password, snmp.access_of(sw).community) == (None, None, "so-leitura")
    copy = http.post(f"{url}/clone", json={"name": "SW-3", "ip_address": "10.1.0.3"}).json()
    assert snmp.access_of(db.get(Switch, copy["id"])).community == "so-leitura"
    assert http.patch(url, json={"snmp_version": None}).status_code == 200
    assert (sw.snmp_community, sw.snmp_port) == (None, None)
    user.role = "analyst"
    assert http.post("/api/switches/snmp/test", json={"ip_address": "10.1.0.1", "snmp_version": "2c", "snmp_community": "x"}).status_code == 403


def test_connection_test_never_sends_a_saved_secret_elsewhere(client, db, monkeypatch):
    http, _ = client
    sid = http.post("/api/switches", json={**SWITCH, "snmp_version": "2c", "snmp_community": "so-leitura"}).json()["id"]
    used = []
    monkeypatch.setattr(hardware, "read", lambda access, vendor: used.append(access) or raw())
    body = {"switch_id": sid, "snmp_version": "2c"}
    r = http.post("/api/switches/snmp/test", json={**body, "ip_address": "10.1.0.1"})
    assert r.status_code == 200 and used[0].community == "so-leitura" and {"name": "Tabela ARP", "count": 2} in r.json()["found"]
    assert http.post("/api/switches/snmp/test", json={**body, "ip_address": "10.9.9.9"}).status_code == 422 and len(used) == 1


def test_collection_checks_and_search(client, db, monkeypatch):
    from app.analytics.paths import Network
    from app.crypto import encrypt_secret
    from app.diagnostics.checks import checklist, run_checks
    from app.diagnostics.settings import get_settings
    from app.models import ArpEntry, MacEntry, Switch, SwitchHardware, SwitchPort

    http, _ = client
    sw = Switch(name="SW-1", ip_address="10.1.0.1", username="u", password="x", snmp_version="2c", snmp_community=encrypt_secret("c"))
    db.add(sw)
    db.flush()
    db.add_all([SwitchPort(switch_id=sw.id, name=n, status=s) for n, s in (("Gi1/0/1", "up"), ("Te1/1/1", "up"), ("Te1/1/2", "down"))])
    db.add(MacEntry(switch_id=sw.id, mac_address="00aa.bbcc.dd01", vlan_id=10, port_name="Gi1/0/1"))
    db.commit()
    monkeypatch.setattr(hardware, "read", lambda access, vendor: raw(5))
    assert hardware.collect(sw, db)
    row = db.get(SwitchHardware, sw.id)
    row.read_at = datetime.utcnow() - timedelta(hours=2)
    db.commit()
    monkeypatch.setattr(hardware, "read", lambda access, vendor: raw(5000))
    assert hardware.collect(sw, db) and hardware.collect(sw, db)  # the second one right after keeps the growth
    assert (sw.serial_number, sw.os_version, sw.model, db.query(ArpEntry).count()) == ("FOC0000TEST", "17.9.4", "C9300-24P", 2)

    detail = http.get(f"/api/switches/{sw.id}").json()
    ports = {p["name"]: p for p in detail["ports"]}
    assert detail["hardware"]["source"] == "snmp" and detail["port_channels"][0]["aggregate_speed"] == "10 Gbit/s" and detail["snmp"]["error"] is None
    assert ports["Gi1/0/1"]["poe"]["watts"] == 6.4 and ports["Te1/1/1"]["growth"]["errors"] == 4995

    now = datetime.utcnow()
    findings, covered = run_checks(db, now, now - timedelta(hours=24), get_settings(db))
    found = {f["category"]: f for f in findings}
    assert {"hw-health", "hw-optics", "hw-poe", "hw-lag", "port-errors"} <= set(found) and covered["snmp"] == 1
    assert "PSU B" in found["hw-health"]["detail"] and "Te1/1/1 (recebe -27,1 dBm)" in found["hw-optics"]["detail"] and "Te1/1/2" in found["hw-lag"]["detail"]
    assert next(c for c in checklist(findings, covered) if c["id"] == "hw-poe")["status"] == "warning"

    assert Network(db).search("10.1.10.5", True, 10)[0]["port_name"] == "Gi1/0/1"

    def broken(access, vendor):
        raise snmp.SnmpError("o switch não respondeu")

    monkeypatch.setattr(hardware, "read", broken)
    assert not hardware.collect(sw, db)
    detail = http.get(f"/api/switches/{sw.id}").json()
    assert detail["snmp"]["error"] == "o switch não respondeu" and detail["hardware"]["model"] == "C9300-24P"  # the last reading stays
    http.patch(f"/api/switches/{sw.id}", json={"snmp_version": None})
    assert http.get(f"/api/switches/{sw.id}").json()["hardware"] is None


def test_ssh_and_snmp_do_not_depend_on_each_other(db, monkeypatch):
    from app.collectors import switch_collector
    from app.crypto import encrypt_secret
    from app.models import Switch, SwitchHardware

    sw = Switch(name="SW-1", ip_address="10.1.0.1", username="u", password=encrypt_secret("x"), snmp_version="2c", snmp_community=encrypt_secret("c"))
    db.add(sw)
    db.commit()

    def refused(**_):
        raise OSError("recusada")

    monkeypatch.setattr(switch_collector, "ConnectHandler", refused)
    monkeypatch.setattr(hardware, "read", lambda access, vendor: raw())
    with pytest.raises(RuntimeError, match="recusada"):
        switch_collector.collect_switch_data(sw, db)
    assert db.get(SwitchHardware, sw.id).data
