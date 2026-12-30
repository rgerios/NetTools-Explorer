"""Who is plugged into each port."""

import pytest
from fastapi import HTTPException

from app.collectors import parsers, switch_collector as c
from app.models import AppLog, ArpEntry, MacEntry, SwitchNeighbor, SwitchPort
from app.routers.switches import ask_neighbors, switch_neighbors
from test_dell_legacy import OS10_LLDP, OS10_STATUS, Fake, add_switch

OS10_DETAIL = """Remote Chassis ID Subtype: Mac address (4)
Remote Chassis ID: 00:13:21:57:ca:40
Remote Port Subtype: Interface name (5)
Remote Port ID: ethernet1/1/10
Remote Port Description: para o hospital
Local Port ID: ethernet1/1/2
Locally assigned remote Neighbor Index: 3
Remote TTL: 120
Remote System Name: CORE-01-NOME-COMPLETO
Remote System Desc: Dell EMC Networking OS10 Enterprise
Remote Management Address (IPv4): 10.0.0.9
Existing System Capabilities: Repeater, Bridge, Router
Enabled System Capabilities: Bridge, Router

Remote Chassis ID Subtype: Mac address (4)
Remote Chassis ID: 02:00:00:00:00:07
Remote Port Subtype: Mac address (3)
Remote Port ID: 02:00:00:00:00:07
Remote Port Description: Not Advertised
Local Port ID: ethernet1/1/1
Remote System Name: AP-RECEPCAO
Remote System Desc: Not Advertised
Enabled System Capabilities: Bridge, WLAN Access Point
"""
REPLIES = {"show interface status": OS10_STATUS, "show lldp neighbors": OS10_LLDP, "show lldp neighbors detail": OS10_DETAIL}


def test_os10_neighbors(db, monkeypatch):
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake(REPLIES))
    sw = add_switch(db, "dell_os10")
    assert c.collect_switch_data(sw, db)["neighbors_collected"] == 3
    rows = {n["local_port"]: n for n in switch_neighbors(sw.id, db, None)["neighbors"]}
    assert list(rows) == ["ethernet1/1/1", "ethernet1/1/2", "ethernet1/1/3"]
    core = rows["ethernet1/1/2"]
    # Table and details are one neighbor, with the complete name.
    assert (core["remote_device"], core["remote_port"], core["remote_ip"], core["kind"], core["port_description"]) == ("CORE-01-NOME-COMPLETO", "ethernet1/1/10", "10.0.0.9", "switch", "link up core")
    assert (rows["ethernet1/1/1"]["kind"], rows["ethernet1/1/1"]["description"]) == ("ap", None)
    assert (rows["ethernet1/1/3"]["kind"], rows["ethernet1/1/3"]["remote_device"]) == ("host", "50:9a:4c:d5:1e:01")
    ap = db.query(SwitchPort).filter(SwitchPort.name == "ethernet1/1/1").one()
    assert (ap.connected_device_type, ap.connected_device_name) == ("ap", "AP-RECEPCAO")


def test_ask_now_links_and_mac_table(db, monkeypatch):
    replies = dict(REPLIES)
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake(replies))
    sw = add_switch(db, "dell_os10")
    peer = type(sw)(name="CORE-01-nome-completo", ip_address="10.0.0.9", username="x", password="x")
    db.add(peer)
    db.commit()
    assert switch_neighbors(sw.id, db, None) == {"read_at": None, "neighbors": [], "others": []}
    c.collect_switch_data(sw, db)
    # On a port with LLDP the MACs are not repeated; on the others they are what is known.
    for port, mac in (("ethernet1/1/2", "0200.0000.0001"), ("ethernet1/1/54", "0200.0000.0002"), *(("ethernet1/1/4:1", f"0200.0000.010{n}") for n in range(5))):
        db.add(MacEntry(switch_id=sw.id, port_name=port, mac_address=mac, vlan_id=10))
    db.add(ArpEntry(switch_id=sw.id, ip_address="10.1.1.5", mac="020000000002"))
    db.commit()
    out = ask_neighbors(sw.id, db, None)
    assert next(n for n in out["neighbors"] if n["local_port"] == "ethernet1/1/2")["switch_id"] == peer.id
    assert [(o["local_port"], o["count"], len(o["devices"])) for o in out["others"]] == [("ethernet1/1/4:1", 5, 3), ("ethernet1/1/54", 1, 1)]
    assert out["others"][1]["devices"][0]["ip_address"] == "10.1.1.5"
    # Unplugged: the list is replaced. The reply that brought nothing is kept in the log.
    replies.update({"show lldp neighbors": "", "show lldp neighbors detail": ""})
    assert ask_neighbors(sw.id, db, None)["neighbors"] == [] and db.query(MacEntry).count() == 7
    assert any("Nenhum vizinho" in x.message for x in db.query(AppLog))

    def down(**_):
        raise OSError("sem conexão")

    replies.update(REPLIES)
    ask_neighbors(sw.id, db, None)
    monkeypatch.setattr(c, "ConnectHandler", down)
    with pytest.raises(HTTPException, match="sem conexão"):
        ask_neighbors(sw.id, db, None)
    assert db.query(SwitchNeighbor).count() == 3  # what was known stays


def test_cisco_lldp_and_cdp_are_one(db, monkeypatch):
    cdp = "-------------------------\nDevice ID: SW-2.lab\nEntry address(es):\n  IP address: 10.0.0.2\nPlatform: cisco WS-C2960X,  Capabilities: Switch IGMP\nInterface: GigabitEthernet1/0/1,  Port ID (outgoing port): GigabitEthernet1/0/24\n"
    lldp = """------------------------------------------------
Local Intf: Gi1/0/1
Chassis id: 0200.0000.0002
Port id: Gi1/0/24
Port Description: uplink
System Name: SW-2

System Description:
Cisco IOS Software

System Capabilities: B,R
Enabled Capabilities: B
Management Addresses:
    IP: 10.0.0.2
------------------------------------------------
Local Intf: Gi1/0/2
Chassis id: 0200.0000.0003
Port id: 0200.0000.0003
System Name - not advertised
System Capabilities Enabled: S
"""
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake({"show cdp neighbors detail": cdp, "show lldp neighbors detail": lldp}))
    sw = add_switch(db, "cisco_ios")
    rows = ask_neighbors(sw.id, db, None)["neighbors"]
    assert [(n["remote_device"], n["protocol"], n["kind"]) for n in rows] == [("SW-2.lab", "CDP e LLDP", "switch"), ("0200.0000.0003", "LLDP", "host")]
    assert rows[0]["remote_port_description"] == "uplink" and rows[0]["description"] == "cisco WS-C2960X"


def test_lldp_letters_are_not_the_cdp_ones():
    kind = lambda x: parsers.classify_neighbor_capabilities(parsers.lldp_kind(x))  # noqa: E731
    assert [kind(x) for x in ("B", "B, R", "B,T", "B,W,R", "S", "Station only", "", "P")] == ["switch", "switch", "phone", "ap", "host", "host", "other", "other"]
