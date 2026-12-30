"""Real names for the interfaces that sFlow only numbers."""

from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.flows.collector import Directory
from app.flows.exporters import switches_by_agent
from app.flows.inventory import names_by_order, sync_interfaces
from app.flows.monitoring import build_health
from app.models import FlowRecord, MacEntry, SflowExporter, SflowInterface, Switch, SwitchConfigSnapshot, SwitchHardware, SwitchPort
from app.routers.sflow import ExporterIn, update_exporter

AGENT = "172.16.0.2"


def setup(db, indexes=range(1, 9)):
    core, other = (Switch(name=n, ip_address=ip, username="x", password="x") for n, ip in (("SW-CORE", "10.0.0.1"), ("SW-2", "10.0.0.2")))
    db.add_all([core, other])
    db.flush()
    for n in range(1, 7):
        db.add(SwitchPort(switch_id=core.id, name=f"Gi1/0/{n}"))
    e = SflowExporter(agent_ip=AGENT)
    db.add_all([e, *(SflowInterface(agent_ip=AGENT, if_index=i) for i in indexes)])
    db.commit()
    return core, other, e


def config(db, switch, text, day=date(2026, 1, 2)):
    db.add(SwitchConfigSnapshot(switch_id=switch.id, snapshot_date=day, raw_config=text, config_hash="x"))
    db.commit()


def flow(db, index, mac):
    db.add(FlowRecord(bucket=datetime.utcnow() - timedelta(hours=1), agent_ip=AGENT, src_ip="a", dst_ip="b", bytes=1, packets=1, samples=1, sampling_rate=1, input_if=index, src_mac=mac))


def names(db):
    return {i.if_index: (i.name, i.name_source) for i in db.query(SflowInterface).order_by(SflowInterface.if_index)}


def test_configuration_and_macs_name_the_interfaces(db):
    core, other, e = setup(db)
    config(db, core, "interface vlan 1\nip address 172.16.0.20 255.255.255.0\nip address 172.16.0.2 255.255.255.0\nexit\n")
    config(db, other, "ip address 172.16.0.2 255.255.255.0\n", date(2025, 1, 1))  # it had this address before
    config(db, other, "ip address 172.16.0.3 255.255.255.0\nip default-gateway 172.16.0.2\n")
    for n in (2, 5):
        db.add(MacEntry(switch_id=core.id, mac_address=f"0200.0000.000{n}", port_name=f"Gi1/0/{n}"))
        flow(db, n, f"02000000000{n}")
    db.commit()
    assert not Directory.load(db).accepts(AGENT)
    sync_interfaces(db)
    assert e.switch_id == core.id and switches_by_agent(db)[AGENT].name == "SW-CORE"
    assert Directory.load(db).accepts(AGENT) and Directory.load(db).switch_by_ip[AGENT] == core.id
    assert {f.switch_id for f in db.query(FlowRecord)} == {core.id}
    got = names(db)
    assert got[2] == ("Gi1/0/2", "mac") and got[1] == ("Gi1/0/1", "order") and got[6] == ("Gi1/0/6", "order")
    assert got[7] == got[8] == (None, None)  # the switch has no such port
    health = build_health(db, 1)
    assert health["exporters"][0]["switch_name"] == "SW-CORE" and health["exporters"][0]["registered"] is False
    assert {i["switch_name"] for i in health["interfaces"]} == {"SW-CORE"}


def test_an_address_in_two_switches_says_nothing(db):
    core, other, e = setup(db)
    for sw in (core, other):
        config(db, sw, "ip address 172.16.0.2/24\n")
    sync_interfaces(db)
    assert e.switch_id is None and names(db)[1] == (None, None)


def test_person_chooses_and_snmp_names(db):
    core, other, e = setup(db, (1, 2, 50))
    db.add(SwitchHardware(switch_id=core.id, data={"if_names": {"1": "Gi1/0/1", "50": "Po1"}}))
    manual = db.query(SflowInterface).filter(SflowInterface.if_index == 1).one()
    manual.name, manual.name_source = "Internet", "manual"
    db.commit()
    update_exporter(e.id, ExporterIn(switch_id=core.id), db, None)
    assert names(db) == {1: ("Internet", "manual"), 2: (None, None), 50: ("Po1", "snmp")}
    assert e.authorized is None  # choosing the switch does not touch the rest
    update_exporter(e.id, ExporterIn(authorized=False), db, None)
    assert e.switch_id == core.id and not Directory.load(db).accepts(AGENT)
    config(db, core, "ip address 172.16.0.2 255.255.255.0\n")
    update_exporter(e.id, ExporterIn(switch_id=None), db, None)
    sync_interfaces(db)
    assert e.switch_id is None and names(db)[50] == (None, None)  # the person's choice stays
    with pytest.raises(HTTPException):
        update_exporter(e.id, ExporterIn(switch_id=999), db, None)
    db.add(SflowExporter(agent_ip=core.ip_address))
    db.commit()
    with pytest.raises(HTTPException, match="já é o de um switch"):
        update_exporter(db.query(SflowExporter).filter(SflowExporter.agent_ip == core.ip_address).one().id, ExporterIn(switch_id=other.id), db, None)


def test_sequence_needs_agreement():
    row = lambda index, name=None: SflowInterface(agent_ip=AGENT, if_index=index, name=name, name_source="mac" if name else None)  # noqa: E731
    ports = [f"Gi{u}/0/{n}" for u in (1, 2) for n in range(1, 5)] + ["Te1/0/1"]
    assert names_by_order([row(1, "Gi1/0/1"), row(2)], ports) == {}  # one is not enough
    assert names_by_order([row(1, "Gi1/0/1"), row(9, "Gi1/0/3"), row(2)], ports) == {}  # they disagree
    # Each unit of the stack has its own distance.
    found = names_by_order([row(1, "Gi1/0/1"), row(3, "Gi1/0/3"), row(55, "Gi2/0/1"), row(56, "Gi2/0/2")], ports)
    assert found == {2: "Gi1/0/2", 4: "Gi1/0/4", 57: "Gi2/0/3", 58: "Gi2/0/4"}
