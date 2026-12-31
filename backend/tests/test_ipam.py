"""The plan of addresses. The numbers of the first test are the ones NetBox 4.7
gave for the same networks."""

import ipaddress
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from app.collectors import parsers, switch_collector as c
from app.ipam.discovery import read_config
from app.ipam.health import ipam_findings
from app.ipam.sightings import get_settings, run_sightings
from app.ipam.space import free_blocks
from app.ipam.view import Plan, network_detail, overview, search
from app.models import ArpEntry, FlowRecord, IpAddress, IpMac, IpRange, IpSighting, KnownNetwork, Switch, SwitchConfigSnapshot
from app.routers import ipam as api
from test_dell_legacy import OS10_STATUS, Fake, add_switch

NOW = datetime.utcnow().replace(microsecond=0)


def net(db, cidr, status="active", **more):
    row = KnownNetwork(cidr=cidr, name=more.pop("name", cidr), status=status, **more)
    db.add(row)
    db.commit()
    return row


def seen(db, ip, at=NOW, mac=None):
    db.add(IpSighting(ip=ip, first_seen=at, last_seen=at, source="arp", mac=mac))


def arp(db, sw, ip, mac, at):
    db.query(ArpEntry).filter_by(switch_id=sw.id, ip_address=ip).delete()
    db.add(ArpEntry(switch_id=sw.id, ip_address=ip, mac=mac, vlan_id=10, read_at=at))
    db.commit()


def test_same_answers_as_netbox(db):
    top = net(db, "10.20.0.0/16", "container")
    rows = [net(db, x) for x in ("10.20.0.0/24", "10.20.1.0/24", "10.20.2.0/28", "10.20.2.16/31")]
    db.add(IpRange(start_ip="10.20.1.100", end_ip="10.20.1.200", name="DHCP"))
    # Half written down, half seen: both count.
    ips = [f"10.20.0.{i}" for i in range(1, 41)] + [f"10.20.1.{i}" for i in (*range(1, 11), *range(100, 160))] + [f"10.20.2.{i}" for i in range(1, 13)] + ["10.20.2.16"]
    for n, ip in enumerate(ips):
        db.add(IpAddress(ip=ip, name=f"h{n}")) if n % 2 else seen(db, ip)
    db.commit()
    out = [network_detail(db, r) for r in rows]
    assert [(r["used_pct"], r["free"], r["candidates"][0]) for r in out] == [(15.7, 214, "10.20.0.41"), (27.6, 143, "10.20.1.11"), (85.7, 2, "10.20.2.13"), (50.0, 1, "10.20.2.17")]
    block = network_detail(db, top)
    assert block["used_pct"] == 0.8 and [b["cidr"] for b in block["blocks"][:4]] == ["10.20.2.18/31", "10.20.2.20/30", "10.20.2.24/29", "10.20.2.32/27"]
    assert out[1]["dhcp"]["total"] == 101 and [r["parent_id"] for r in out] == [top.id] * 4
    # Small networks are full by design: only the size that matters gives a warning.
    assert [(r["level"]) for r in out] == ["ok", "ok", "warning", "ok"]


def test_free_blocks_and_ipv6(db):
    n = ipaddress.ip_network
    assert free_blocks(n("10.0.0.0/30"), []) == [n("10.0.0.0/30")] and free_blocks(n("10.0.0.0/30"), [n("10.0.0.0/30")]) == []
    six = net(db, "2001:db8::/64")
    seen(db, "2001:db8::1")
    db.commit()
    out = network_detail(db, six)
    assert (out["total"], out["free"], out["candidates"][0], out["used"]) == (None, None, "2001:db8::2", 1)


CISCO = """hostname CORE
ip dhcp excluded-address 10.1.10.1 10.1.10.50
ip dhcp excluded-address 10.1.10.200
!
ip dhcp pool USUARIOS
 network 10.1.10.0 255.255.255.0
 default-router 10.1.10.1
!
interface Vlan10
 vrf forwarding CORP
 ip address 10.1.10.2 255.255.255.0
 ip address 10.1.11.2 255.255.255.0 secondary
 standby 10 ip 10.1.10.1
!
interface GigabitEthernet1/0/1
 description ip address 9.9.9.9 255.255.255.0
 no ip address
!
interface Loopback0
 ip address 10.255.0.1 255.255.255.255
end"""
OS10 = """interface vlan20
 description Servidores
 no shutdown
 ip address 10.2.20.2/24
 !
 vrrp-group 20
  virtual-address 10.2.20.1
!
ip dhcp server
 no disable
 !
 pool SERV
  network 10.2.20.0/24
  range 10.2.20.100 10.2.20.150
  default-router 10.2.20.1
!
interface mgmt1/1/1
 ip address 10.9.0.4/26
!"""
OS6 = """interface vlan 30
ip address 10.3.30.1 255.255.255.0
exit
ip dhcp pool "VOZ"
network 10.3.30.0 255.255.255.0
exit
interface vlan 31
ip address dhcp
exit"""


def test_configuration():
    cisco = read_config(CISCO)
    assert cisco.addresses == [("10.1.10.2", "10.1.10.0/24", "Vlan10", "CORP", False), ("10.1.11.2", "10.1.11.0/24", "Vlan10", "CORP", False), ("10.1.10.1", "10.1.10.0/24", "Vlan10", "CORP", True), ("10.255.0.1", "10.255.0.1/32", "Loopback0", None, False)]
    ip = lambda x: int(ipaddress.ip_address(x))  # noqa: E731
    assert cisco.pools == [("USUARIOS", "10.1.10.0/24", ((ip("10.1.10.51"), ip("10.1.10.199")), (ip("10.1.10.201"), ip("10.1.10.254"))))]
    os10 = read_config(OS10)
    assert [a[0] for a in os10.addresses] == ["10.2.20.2", "10.2.20.1", "10.9.0.4"] and os10.pools == [("SERV", "10.2.20.0/24", ((ip("10.2.20.100"), ip("10.2.20.150")),))]
    os6 = read_config(OS6)
    assert [a[:3] for a in os6.addresses] == [("10.3.30.1", "10.3.30.0/24", "vlan 30")] and os6.pools[0][0] == "VOZ"
    assert read_config("").addresses == []


def test_arp_of_each_vendor(db, monkeypatch):
    cisco = "Protocol  Address          Age (min)  Hardware Addr   Type   Interface\nInternet  10.1.1.1                -   0011.2233.4455  ARPA   Vlan10\nInternet  10.1.1.9                0   Incomplete      ARPA"
    os10 = "Address       Hardware address     Interface              Egress Interface\n10.2.0.2      90:b1:1c:f4:a6:e6    vlan20                 ethernet1/1/49"
    os6 = "IP Address       MAC Address        Interface    Type     Age\n---------------  -----------------  -----------  -------  ----\n10.3.0.3         0010.18D8.0000     vlan 30      Dynamic  0h 0m 9s"
    assert [parsers.parse_arp(t) for t in (cisco, os10, os6)] == [
        [{"ip_address": "10.1.1.1", "mac": "001122334455", "interface": "Vlan10", "vlan_id": 10}],
        [{"ip_address": "10.2.0.2", "mac": "90b11cf4a6e6", "interface": "vlan20", "vlan_id": 20}],
        [{"ip_address": "10.3.0.3", "mac": "001018d80000", "interface": "vlan 30", "vlan_id": 30}],
    ]
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake({"show interface status": OS10_STATUS, "show ip arp": os10}))
    sw = add_switch(db, "dell_os10")
    c.collect_switch_data(sw, db)
    row = db.query(ArpEntry).one()
    assert (row.ip_address, row.vlan_id) == ("10.2.0.2", 20) and row.read_at is not None


def test_sightings_and_conflicts(db):
    sw = Switch(name="SW", ip_address="10.0.0.2", username="x", password="x", status="online")
    db.add(sw)
    db.commit()
    a, b, at = "aa0000000001", "aa0000000002", [NOW - timedelta(minutes=5 * n) for n in range(6, -1, -1)]

    def step(n, ip, mac):
        arp(db, sw, ip, mac, at[n])
        run_sightings(at[n])

    # One replaced the other: a new equipment, not a conflict.
    step(0, "10.0.0.10", a), step(1, "10.0.0.10", a), step(2, "10.0.0.10", b), step(3, "10.0.0.10", b)
    db.expire_all()
    assert Plan(db, at[3]).conflicts == {}
    step(4, "10.0.0.10", a), step(5, "10.0.0.10", b)
    # The virtual address of two gateways goes from one to the other on purpose.
    for n, mac in ((3, "00005e000101"), (4, "aa0000000009"), (5, "00005e000101"), (6, "aa0000000009")):
        step(n, "10.0.0.1", mac)
    db.expire_all()
    assert set(Plan(db, at[6]).conflicts) == {"10.0.0.10"}
    row = db.get(IpSighting, "10.0.0.10")
    assert (row.first_seen, row.last_seen, row.mac) == (at[0], at[5], b) and db.get(IpSighting, "10.0.0.2").source == "switch"
    assert Plan(db, NOW + timedelta(hours=25)).conflicts == {}
    found = ipam_findings(db, at[6])
    assert [f["category"] for f in found] == ["ipam-conflict"] and "aa:00:00:00:00:01" in found[0]["detail"]
    run_sightings(NOW + timedelta(days=400))
    db.expire_all()
    assert db.get(IpSighting, "10.0.0.10") is None and db.query(IpMac).count() == 0


def test_only_who_speaks_is_seen(db):
    net(db, "200.10.10.0/24")
    flow = dict(bucket=NOW, agent_ip="10.0.0.2", protocol=6, bytes=1, packets=1, samples=1, sampling_rate=1)
    for src, dst in (("10.0.0.5", "10.0.0.99"), ("8.8.8.8", "10.0.0.5"), ("200.10.10.3", "8.8.8.8"), ("0.0.0.0", "255.255.255.255"), ("169.254.1.1", "10.0.0.5")):
        db.add(FlowRecord(src_ip=src, dst_ip=dst, **flow))
    db.commit()
    run_sightings(NOW)
    assert {x.ip for x in db.query(IpSighting)} == {"10.0.0.5", "200.10.10.3"}


def test_states_problems_and_visibility(db):
    core, other = (Switch(name=n, ip_address=ip, username="x", password="x") for n, ip in (("CORE", "10.0.0.2"), ("SW-B", "10.0.0.3")))
    db.add_all([core, other])
    db.flush()
    for sw, text in ((core, CISCO), (other, "interface Vlan10\n vrf forwarding CORP\n ip address 10.1.10.2 255.255.255.0\n standby 10 ip 10.1.10.1\n!")):
        db.add(SwitchConfigSnapshot(switch_id=sw.id, snapshot_date=NOW.date(), raw_config=text, config_hash="x"))
    row = net(db, "10.1.10.0/24", vlan=99)
    for ip, status, mac in (("10.1.10.60", "active", "aa0000000001"), ("10.1.10.7", "reserved", None), ("10.1.10.8", "deprecated", None), ("10.1.10.9", "reserved", None)):
        db.add(IpAddress(ip=ip, name=f"n{ip[-2:]}", status=status, mac=mac))
    seen(db, "10.1.10.60", mac="aa0000000002"), seen(db, "10.1.10.7"), seen(db, "10.1.10.8"), seen(db, "10.1.10.3", NOW - timedelta(days=90)), seen(db, "10.7.7.7")
    db.commit()
    out = network_detail(db, row)
    by = {a["ip"]: a for a in out["addresses"]}
    assert {ip: a["state"] for ip, a in by.items()} == {"10.1.10.1": "active", "10.1.10.2": "active", "10.1.10.3": "gone", "10.1.10.7": "active", "10.1.10.8": "active", "10.1.10.9": "reserved", "10.1.10.60": "active"}
    assert {ip: [p["kind"] for p in a["problems"]] for ip, a in by.items() if a["problems"]} == {"10.1.10.2": ["duplicate"], "10.1.10.7": ["reserved-used"], "10.1.10.8": ["retired-used"], "10.1.10.60": ["other-mac"]}
    assert out["visible"] is False and out["vlan_differs"] and out["dhcp"] == {"total": 203, "used": 1, "pct": 0.5}
    assert out["candidates"][:2] == ["10.1.10.4", "10.1.10.5"]  # .3 was somebody's
    arp(db, core, "10.1.10.60", "aa0000000002", NOW)
    assert network_detail(db, row)["visible"] is True
    asked = {s["cidr"]: s for s in overview(db)["suggestions"]}
    assert set(asked) == {"10.1.11.0/24", "10.7.7.0/24"} and asked["10.7.7.0/24"]["guess"] and asked["10.1.11.0/24"]["vlan"] == 10
    assert [r["ip"] for r in search(db, "AA:00:00:00:00:01")] == ["10.1.10.60"] and [r["ip"] for r in search(db, "10.7.")] == ["10.7.7.7"]
    assert {f["category"] for f in ipam_findings(db, NOW)} == {"ipam-conflict", "ipam-differs"}


def test_routes(db):
    new = api.create_network(api.PlanNetworkIn(cidr="10.5.0.0/16", name="Matriz", status="container"), db, None)
    assert api.adopt(api.AdoptIn(networks=[{"cidr": "10.5.1.0/24", "name": "A"}, {"cidr": "10.5.0.0/16", "name": "B"}]), db, None) == {"added": 1}
    assert db.get(KnownNetwork, new["id"]).name == "Matriz"
    api.create_range(api.RangeIn(start_ip="10.5.1.10", end_ip="10.5.1.20", name="d"), db, None)
    for bad in (lambda: api.create_range(api.RangeIn(start_ip="10.5.1.20", end_ip="10.5.1.30", name="e"), db, None), lambda: api.create_network(api.PlanNetworkIn(cidr="10.5.1.9/32", name="x", status="container"), db, None)):
        with pytest.raises(HTTPException):
            bad()
    for bad in ({"ip": "10.5.1.300", "name": "x"}, {"ip": "10.5.1.3", "name": " "}, {"ip": "10.5.1.3", "name": "x", "mac": "zz:11"}):
        with pytest.raises(ValueError):
            api.AddressIn(**bad)
    text = "\ufeffIP;Nome;Situação;Descrição\n10.5.1.3;Impressora;ativo;=HYPERLINK(1)\n10.5.1.4/24;NVR;reservado;\n10.5.1.3;outro;;\nabc;x;;\n10.5.1.5;y;talvez;\n"
    seen_only = api.import_addresses(api.ImportIn(text=text), db, None)
    assert (seen_only["added"], [e["line"] for e in seen_only["errors"]], db.query(IpAddress).count()) == (2, [4, 5, 6], 0)
    api.import_addresses(api.ImportIn(text=text, apply=True), db, None)
    # Without a column, what was there stays.
    again = api.import_addresses(api.ImportIn(text="ip,nome\n10.5.1.3,Impressora 2\n10.5.1.4,NVR", apply=True), db, None)
    assert (again["added"], again["changed"], again["same"]) == (0, 1, 1)
    assert db.query(IpAddress).filter_by(ip="10.5.1.3").one().description == "=HYPERLINK(1)"
    out = api.export(None, db, None).body.decode()
    assert "10.5.1.3;Impressora 2;ativo" in out and ";'=HYPERLINK(1);" in out
    with pytest.raises(ValueError):
        api.SettingsIn(active_days=30, warning_pct=90, critical_pct=80, min_hosts=8, conflict_hours=24, history_days=365)
    assert get_settings(db).active_days == 30


def test_containers_do_not_name_traffic(db):
    from app.flows.inventory import NetworkNames
    from app.flows.names import host_names

    net(db, "10.0.0.0/8", "container", name="Tudo"), net(db, "10.1.0.0/24", name="Servidores")
    db.add(IpAddress(ip="10.1.0.9", name="ERP"))
    db.commit()
    names = NetworkNames(db)
    assert names.find("10.1.0.9")["name"] == "Servidores" and names.find("10.2.0.1") is None and host_names(db, ["10.1.0.9"]) == {"10.1.0.9": "ERP"}


