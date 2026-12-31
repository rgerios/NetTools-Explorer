"""Equipment, racks, operators and the history of changes."""

from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.inventory.assets import inventory, inventory_findings, run_inventory, sync_assets
from app.inventory.circuits import circuits
from app.models import Asset, ChangeLog, Circuit, Contact, IpAddress, PingSample, PingTarget, Site, Switch, User
from app.routers import history as history_api
from app.routers import inventory as api
from app.routers import ipam as ipam_api

TODAY = date(2026, 6, 10)


@pytest.fixture
def sw(db):
    site = Site(name="Matriz")
    row = Switch(name="SW-1", ip_address="10.0.0.2", vendor="cisco_ios", username="x", password="cifrada", serial_number="AAA1", model="C9300", site=site)
    db.add(row)
    db.commit()
    return row


def asset(name="PDU", **more):
    return api.AssetIn(**{"kind": "other", "name": name, **more})


def refused(call, *args):
    with pytest.raises(HTTPException) as e:
        call(*args)
    return e.value.detail


def test_monitored_equipment_enters_by_itself(db, sw):
    assert run_inventory() == 1 and run_inventory() == 0
    db.expire_all()
    a = db.query(Asset).one()
    assert (a.name, a.manufacturer, a.model, a.serial, a.site_id, a.kind) == ("SW-1", "Cisco", "C9300", "AAA1", sw.site_id, "switch")
    # Typing does not win over the network, and it cannot be removed while it is there.
    api.update_asset(a.id, asset("Outro nome", serial="ZZZ", asset_tag="P-10", warranty_until="2027-01-01"), db, None)
    assert (a.name, a.serial, a.asset_tag, a.kind) == ("SW-1", "AAA1", "P-10", "switch")
    assert "monitorado" in refused(api.delete_asset, a.id, db, None)
    # The box was swapped: what was written about the old one has to be checked.
    sw.serial_number, sw.name = "BBB2", "SW-1-NOVO"
    db.commit()
    sync_assets(db)
    assert (a.name, a.serial, a.replaced_serial) == ("SW-1-NOVO", "BBB2", "AAA1")
    assert [f["category"] for f in inventory_findings(db, TODAY)] == ["asset-replaced"]
    log = db.query(ChangeLog).one()
    assert (log.username, log.changes) == (None, {"serial": ["AAA1", "BBB2"]})
    api.update_asset(a.id, asset(serial="BBB2"), db, None)
    assert a.replaced_serial is None
    # No reading this time: what was known stays.
    sw.serial_number = None
    db.commit()
    sync_assets(db)
    assert a.serial == "BBB2" and a.replaced_serial is None
    db.delete(sw)
    db.commit()
    db.expire_all()
    assert a.switch_id is None and sync_assets(db) == 0
    api.delete_asset(a.id, db, None)
    assert db.query(Asset).count() == 0


def test_rack_positions(db):
    site = Site(name="CPD")
    db.add(site)
    db.commit()
    rack = api.create_rack(api.RackIn(name="R1", u_height=10, site_id=site.id), db, None)["id"]
    first = api.create_asset(asset("Servidor", rack_id=rack, position=3, u_height=2), db, None)["id"]
    assert db.get(Asset, first).site_id == site.id
    assert "Servidor" in refused(api.create_asset, asset(rack_id=rack, position=4), db, None)
    assert "topo" in refused(api.create_asset, asset(rack_id=rack, position=10, u_height=2), db, None)
    assert "rack" in refused(api.create_asset, asset(position=1), db, None)
    assert "não está instalado" in refused(api.create_asset, asset(rack_id=rack, position=1, status="stock"), db, None)
    api.create_asset(asset("Frente", rack_id=rack, position=5, face="front"), db, None)
    api.create_asset(asset("Trás", rack_id=rack, position=5, face="rear"), db, None)
    assert "Frente" in refused(api.create_asset, asset(rack_id=rack, position=5, face="front"), db, None)
    api.update_asset(first, asset("Servidor", rack_id=rack, position=2, u_height=2), db, None)  # over its own old place
    r = inventory(db)["racks"][0]
    assert (r["used"], r["free"], r["longest"]) == (3, 7, 5)
    assert "posição 5" in refused(api.update_rack, rack, api.RackIn(name="R1", u_height=4), db, None)
    api.delete_rack(rack, db, None)
    assert {(a.rack_id, a.position) for a in db.query(Asset)} == {(None, None)}


def test_what_is_about_to_end(db):
    day = lambda n: TODAY + timedelta(days=n)  # noqa: E731
    db.add_all([
        Asset(kind="server", name="A", status="active", warranty_until=day(60)), Asset(kind="server", name="B", status="active", warranty_until=day(61)), Asset(kind="server", name="C", status="active", warranty_until=day(-1)),
        Asset(kind="server", name="D", status="stock", warranty_until=day(5)), Asset(kind="switch", name="E", status="active", support_until=day(-1)),
        Circuit(provider="Op", cid="1", status="active", contract_until=day(0)), Circuit(provider="Op", cid="2", status="active", contract_until=day(-1)), Circuit(provider="Op", cid="3", status="cancelled", contract_until=day(1)),
    ])
    db.commit()
    assert {f["category"]: f["detail"] for f in inventory_findings(db, TODAY)} == {
        "circuit-contract": "Op 1 em 10/06/2026.", "circuit-ended": "Op 2 desde 09/06/2026.", "asset-warranty": "A em 09/08/2026.", "asset-support": "E desde 09/06/2026.",
    }
    # Reminders do not lower the health of the network.
    from app.analytics.environment import build_environment_overview

    db.add(Switch(name="SW-9", ip_address="10.0.0.9", vendor="cisco_ios", username="x", password="x", status="online"))
    db.commit()
    assert build_environment_overview(db, 24)["score_parts"]["shared_penalty"] == 0
    api.update_settings(api.SettingsIn(expiry_days=61, history_days=730), db, None)
    assert "B em" in next(f for f in inventory_findings(db, TODAY) if f["category"] == "asset-warranty")["detail"]


def test_circuit_with_its_measures(db):
    now = datetime.utcnow()
    t = PingTarget(name="Gateway", address="10.0.0.1")
    db.add(t)
    db.flush()
    db.add_all(PingSample(target_id=t.id, recorded_at=now - timedelta(minutes=n), latency_ms=None if n == 3 else 10, packet_loss_pct=0) for n in range(4))
    db.commit()
    api.create_circuit(api.CircuitIn(provider="Op", cid="X", monthly_cost=100, ping_target_id=t.id), db, None)
    api.create_circuit(api.CircuitIn(provider="Op", cid="Y", status="cancelled", monthly_cost=50), db, None)
    out = circuits(db, now)
    c = out["circuits"][0]
    assert out["monthly_cost"] == 100 and c["ping"]["answered_pct"] == 75 and c["ping"]["last_ms"] == 10 and c["usage"] is None
    with pytest.raises(HTTPException):
        api.create_circuit(api.CircuitIn(provider="Op", cid="Z", interface_id=99), db, None)


def test_history_says_who_and_what(db, sw):
    db.info["username"] = "maria"
    ipam_api.create_address(ipam_api.AddressIn(ip="10.0.0.9", name="PC"), db, None)
    row = db.query(IpAddress).one()
    ipam_api.update_address(row.id, ipam_api.AddressIn(ip="10.0.0.9", name="PC-2"), db, None)
    ipam_api.update_address(row.id, ipam_api.AddressIn(ip="10.0.0.9", name="PC-2"), db, None)  # nothing changed
    ipam_api.delete_address(row.id, db, None)
    db.refresh(sw)  # as every route does
    sw.password, sw.site_id, sw.status, sw.os_version = "outra-cifrada", None, "online", "17"
    db.commit()
    contact = api.create_contact(api.ContactIn(name="Plantão", phone="11 99999-0000"), db, None)["id"]
    api.delete_contact(contact, db, None)
    log = [(r.username, r.action, r.kind, r.changes) for r in db.query(ChangeLog).order_by(ChangeLog.id)]
    assert log == [
        ("maria", "create", "address", {"ip": [None, "10.0.0.9"], "name": [None, "PC"], "status": [None, "active"]}),
        ("maria", "update", "address", {"name": ["PC", "PC-2"]}),
        ("maria", "delete", "address", {"ip": ["10.0.0.9", None], "name": ["PC-2", None], "status": ["active", None]}),
        ("maria", "update", "switch", {"password": ["•••", "•••"], "site_id": ["Matriz", None]}),
        ("maria", "create", "contact", {"name": [None, "Plantão"], "phone": [None, "•••"]}),
        ("maria", "delete", "contact", {"name": ["Plantão", None], "phone": ["•••", None]}),
    ]
    assert "cifrada" not in str(log) and db.query(Contact).count() == 0


def test_history_is_read_with_care(db):
    db.info["username"] = "maria"
    admin, reader = User(username="maria", password_hash="h", role="admin"), User(username="joao", password_hash="segredo", role="analyst")
    db.add_all([admin, reader])
    db.commit()
    db.info.clear()
    history_api.add_note(history_api.NoteIn(note="Troquei o cabo 100% do uplink"), db, admin)
    read = lambda who, **k: history_api.read_history(**{"kind": None, "object_id": None, "action": None, "q": "", "before_id": None, "limit": 50, "db": db, "user": who, **k})  # noqa: E731
    assert [r["kind"] for r in read(admin)["rows"]] == ["note", "user", "user"] and "segredo" not in str(read(admin))
    assert [r["kind"] for r in read(reader)["rows"]] == ["note"]
    assert len(read(admin, q="100% do")["rows"]) == 1 and not read(admin, q="100_do")["rows"]
    page = read(admin, limit=1)
    assert page["more"] and read(admin, before_id=page["rows"][0]["id"], limit=2)["more"] is False
