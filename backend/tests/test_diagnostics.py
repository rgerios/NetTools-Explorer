from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.collectors.parsers import parse_cisco_spanning_tree, parse_dell_spanning_tree, parse_stp_changes
from app.diagnostics import config_audit
from app.models import (InterfaceTraffic, PingSample, PingTarget, SflowInterface, StpPortState, StpRootChange, StpVlanInstance, Switch, SwitchConfigSnapshot, SwitchMetric,
                        SwitchPort, SyslogMessage, Vlan)

NOW = datetime.utcnow()

# Layout published by users of N-Series (OS6) and PowerConnect.
OS6 = """
Spanning Tree: Enabled - BPDU Flooding: Disabled - Portfast BPDU Filtering: Enabled
Mode: rstp
CST Regional Root:       00:00:F8:B1:56:72:31:BA
Regional Root Path Cost:  0
ROOT ID
              Priority        0
              Address         F8B1.5672.31BA
              This Switch is the Root.
              Hello Time: 2s Max Age: 20s Forward Delay: 15s Transmit Hold Count: 6s
              Bridge Max Hops: 20
Interfaces

Name      State    Prio.Nbr  Cost      Sts  Role  Restricted
--------- -------- --------- --------- ---- ----- ----------
Gi1/0/1   Enabled  128.1     0         DIS  Disb  No
Gi1/0/3   Enabled  128.3     200000    FWD  Desg  No
"""
POWERCONNECT = """
Spanning tree enabled mode RSTP
Default port cost method:  short

  Root ID    Priority    0
             Address     f8:b1:56:72:31:ba
             Cost        4
             Port        g41
             Hello Time  2 sec  Max Age 20 sec  Forward Delay 15 sec
  Bridge ID  Priority    32768
             Address     00:1e:c9:aa:bb:cc
             Hello Time  2 sec  Max Age 20 sec  Forward Delay 15 sec
  Number of topology changes 8149 last change occurred 667:56:01 ago
  Times:  hold 1, topology change 35, notification 2
          hello 2, max age 20, forward delay 15
Interfaces
  Name   State   Prio.Nbr   Cost     Sts   Role PortFast       Type
 1/e1  enabled   128.1      19      Frw   Desg   Yes       P2P (RSTP)
  g7   enabled   128.7      100     Dsbl  Dsbl    No            -
  g41  enabled   128.41     4       Frw   Root    No       P2P (RSTP)
"""
# Header as published; the port table was never seen on a device.
OS10 = """
Spanning tree enabled protocol rapid-pvst with force-version rstp
VLAN 1
Executing IEEE compatible Spanning Tree Protocol
Root ID    Priority 32769, Address 90b1.1cf4.a523
Root Bridge hello time 2, max age 20, forward delay 15
Bridge ID  Priority 32769, Address 90b1.1cf4.a911
Interface                                          Designated
Name           PortID   Prio Cost  Sts Cost  Bridge ID              PortID
ethernet1/1/5  128.276  128  500   FWD 0     32769  90b1.1cf4.a523  128.260
ethernet1/1/6  128.280  128  500   BLK 0     32769  90b1.1cf4.a523  128.264
Interface
Name           Role PortID   Prio Cost  Sts Cost  Link-type Edge
ethernet1/1/5  Root 128.276  128  500   FWD 0     AUTO      No
ethernet1/1/6  Altr 128.280  128  500   BLK 0     AUTO      No
VLAN 10
Executing IEEE compatible Spanning Tree Protocol
Root ID    Priority 4106, Address 90b1.1cf4.a911
Bridge ID  Priority 4106, Address 90b1.1cf4.a911
We are the root of VLAN 10
"""


def test_dell_spanning_tree():
    (tree,) = parse_dell_spanning_tree(OS6)
    assert (tree["vlan_id"], tree["mode"], tree["is_root_bridge"]) == (0, "rstp", True)
    assert tree["root_address"] == tree["bridge_address"] == "f8b1.5672.31ba" and tree["bridge_priority"] == 0 and tree["root_port"] is None
    assert [(p["interface"], p["role"], p["state"], p["cost"]) for p in tree["ports"]] == [("Gi1/0/1", "disabled", "disabled", 0), ("Gi1/0/3", "designated", "forwarding", 200000)]

    (tree,) = parse_dell_spanning_tree(POWERCONNECT)
    assert not tree["is_root_bridge"] and tree["root_port"] == "g41" and tree["bridge_address"] == "001e.c9aa.bbcc" and tree["bridge_priority"] == 32768
    assert [(p["interface"], p["role"], p["state"]) for p in tree["ports"]] == [("1/e1", "designated", "forwarding"), ("g7", "disabled", "disabled"), ("g41", "root", "forwarding")]
    assert parse_stp_changes(POWERCONNECT) == {0: (8149, 667 * 3600 + 56 * 60 + 1)}

    first, second = parse_dell_spanning_tree(OS10)
    assert first["vlan_id"] == 1 and first["mode"] == "rapid-pvst" and not first["is_root_bridge"] and second["is_root_bridge"] and second["vlan_id"] == 10
    assert [(p["interface"], p["role"], p["state"], p["cost"]) for p in first["ports"]] == [("ethernet1/1/5", "root", "forwarding", 500), ("ethernet1/1/6", "alternate", "blocking", 500)]
    assert parse_dell_spanning_tree("% Invalid input detected at '^' marker.") == [] == parse_dell_spanning_tree("Spanning Tree: Disabled\nMode: rstp")


def test_cisco_counters_and_inconsistent_port():
    detail = " VLAN0010 is executing the rstp compatible Spanning Tree protocol\n  Number of topology changes 12 last change occurred 1d02h ago\n VLAN0020 is executing\n  Number of topology changes 3 last change occurred 00:10:00 ago\n"
    assert parse_stp_changes(detail) == {10: (12, None), 20: (3, 600)}
    (tree,) = parse_cisco_spanning_tree("VLAN0010\n  Spanning tree enabled protocol rstp\n  Root ID    Priority    24586\n             Address     0011.2233.4455\n"
                                        "Interface           Role Sts Cost      Prio.Nbr Type\nGi1/0/1             Desg BKN*4         128.1    P2p *PVID_Inc\n")
    assert tree["mode"] == "rstp" and [p["state"] for p in tree["ports"]] == ["broken"]


def test_ping_output():
    from app.collectors.ping_monitor import parse_ping

    good = "5 packets transmitted, 4 received, 20% packet loss, time 805ms\nrtt min/avg/max/mdev = 1.1/2.5/9.0/3.25 ms\n"
    assert parse_ping(good) == (2.5, 3.25, 20.0)
    assert parse_ping("5 packets transmitted, 0 received, 100% packet loss, time 4100ms") == (None, None, 100.0)
    assert parse_ping("ping: x: Name or service not known") == (None, None, 100.0)


def test_missing_ping_command_is_not_loss(monkeypatch):
    import asyncio

    from app.collectors import ping_monitor

    stored = []
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setattr(ping_monitor, "_store_sample", lambda *a: stored.append(a))
    with pytest.raises(ping_monitor.PingMissing):
        asyncio.run(ping_monitor._ping_target(1, "127.0.0.1"))
    assert stored == []


def test_config_audit():
    cisco = ("spanning-tree mode rapid-pvst\nno spanning-tree vlan 30\nip dhcp snooping\n!\ninterface GigabitEthernet1/0/1\n switchport mode access\n spanning-tree portfast\n spanning-tree bpduguard enable\n!\n"
             "interface GigabitEthernet1/0/2\n spanning-tree portfast disable\n spanning-tree bpdufilter enable\n!\ninterface Te1/1/1\n switchport trunk native vlan 99\n switchport trunk allowed vlan 10,20-22\n switchport trunk allowed vlan add 40\n!\nend")
    a = config_audit.audit(cisco, ["Gi1/0/1", "Gi1/0/2"])
    assert a["no_edge"] == a["no_guard"] == a["filter"] == ["Gi1/0/2"] and a["dhcp_snooping"] and not a["stp_off"] and a["vlans_off"] == ["30"] and not a["storm_control"]
    assert config_audit.trunk_vlans(config_audit.split_config(cisco)[1]["tengigabitethernet1/1/1"]) == (99, {10, 20, 21, 22, 40})
    # OS6: no indentation, blocks closed by exit, and a line of the switch after them.
    os6 = 'interface Gi1/0/1\nspanning-tree disable\nswitchport access vlan 10\nexit\n!\ninterface Gi1/0/2\nspanning-tree portfast\nexit\nspanning-tree bpdu-protection\n'
    a = config_audit.audit(os6, ["Gi1/0/1", "Gi1/0/2"])
    assert a["no_guard"] == [] and a["no_edge"] == ["Gi1/0/1"] and a["port_stp_off"] == ["Gi1/0/1"] and not a["stp_off"]
    os10 = "spanning-tree disable\ninterface ethernet1/1/1\n no shutdown\n switchport access vlan 1\n spanning-tree port type edge\n spanning-tree bpduguard enable\n!\n"
    a = config_audit.audit(os10, ["Eth 1/1/1"])
    assert a["stp_off"] and a["no_edge"] == a["no_guard"] == []
    assert not config_audit.audit("% Error", ["Gi1/0/1"])["readable"]
    assert config_audit.parse_vlan_list("(1),10,20-22") == {1, 10, 20, 21, 22} and config_audit.parse_vlan_list("x") is None


def switch(db, name, ip, vendor="cisco_ios"):
    sw = Switch(name=name, ip_address=ip, vendor=vendor, username="a", password="b", status="online", last_collected_at=NOW)
    db.add(sw)
    db.flush()
    return sw


def tree(db, sw, root, vlan=10, priority=32778, ports=(), **kw):
    row = StpVlanInstance(switch_id=sw.id, vlan_id=vlan, is_root_bridge=root == sw.id, root_address=root if isinstance(root, str) else f"0000.0000.{root:04d}",
                          bridge_address=f"0000.0000.{sw.id:04d}", bridge_priority=priority, **kw)
    row.ports = [StpPortState(interface=n, role=r, state=s) for n, r, s in ports]
    db.add(row)


def link(db, a, b, left=None, right=None):
    base = dict(status="up", port_type="trunk", is_uplink=True, speed="a-1000", duplex="a-full")
    db.add(SwitchPort(switch_id=a.id, name="Te1/1/1", uplink_remote_device=b.name, uplink_remote_port="TenGigabitEthernet1/1/2", **{**base, **(left or {})}))
    db.add(SwitchPort(switch_id=b.id, name="Te1/1/2", uplink_remote_device=a.name, uplink_remote_port="Te1/1/1", **{**base, **(right or {})}))


def checks(db):
    from app.analytics.environment import build_environment_overview

    return {c["id"]: c for c in build_environment_overview(db, 24)["checks"]}


def test_nothing_to_look_at_is_not_ok(db):
    result = checks(db)
    assert {c["status"] for c in result.values()} == {"no_data"} and all(c["coverage"] for c in result.values())


def test_spanning_tree_checks(db):
    a, b, far = switch(db, "A", "10.0.0.1"), switch(db, "B", "10.0.0.2"), switch(db, "FAR", "10.0.0.3", "dell_os6")
    link(db, a, b)
    tree(db, a, a.id, priority=4106)
    tree(db, b, a.id, priority=8202, ports=[("Gi1/0/9", "alternate", "blocking")])
    tree(db, far, far.id, vlan=10, priority=4106)
    db.commit()
    result = checks(db)
    # Another site, with no known link, may have a root of its own; a blocked redundant port is normal.
    for key in ("stp-split", "stp-foreign", "stp-default", "stp-backup", "stp-blocked", "stp-root-change"):
        assert result[key]["status"] == "ok", key
    assert result["stp-changes"]["status"] == "no_data"

    db.query(StpPortState).delete()
    db.query(StpVlanInstance).delete()
    tree(db, a, a.id, ports=[("Te1/1/1", "designated", "broken")])
    tree(db, b, "dead.beef.0001", changes_per_hour=30.0, ports=[("Gi1/0/3", "backup", "blocking")])
    tree(db, far, far.id, vlan=0, priority=4096)
    db.add(StpRootChange(switch_id=b.id, vlan_id=10, old_root=f"0000.0000.{a.id:04d}", new_root="dead.beef.0001", seen_at=NOW - timedelta(hours=1)))
    db.commit()
    result = checks(db)
    assert result["stp-split"]["status"] == "critical" and result["stp-foreign"]["findings"][0]["title"].endswith("dead.beef.0001")
    assert result["stp-default"]["findings"][0]["switch_id"] == a.id and result["stp-changes"]["status"] == "warning" and result["stp-root-change"]["status"] == "warning"
    assert [f["severity"] for f in result["stp-blocked"]["findings"]] == ["critical", "warning"]


def test_modes_and_link_ends(db):
    a, b = switch(db, "A", "10.0.0.1"), switch(db, "B", "10.0.0.2", "dell_os6")
    link(db, a, b, {"native_vlan": 1, "duplex": "a-half"}, {"native_vlan": 99, "speed": "10G", "allowed_vlans": "(99),10"})
    tree(db, a, a.id, vlan=10)
    tree(db, b, b.id, vlan=0)
    db.add_all([Vlan(switch_id=a.id, vlan_id=v, name="X") for v in (10, 20)])
    db.add(SwitchConfigSnapshot(switch_id=a.id, snapshot_date=date.today(), config_hash="x", raw_config="interface Te1/1/1\n switchport trunk allowed vlan 10,20,30\n!\n"))
    db.commit()
    result = checks(db)
    assert result["stp-mode"]["status"] == "warning"
    (f,) = result["link-mismatch"]["findings"]
    assert "velocidade 1000 e 10000" in f["detail"] and "duplex half e full" in f["detail"] and "VLAN nativa 1 e 99" in f["detail"]
    assert "só de um lado: 20." in f["detail"]  # 30 does not exist, 99 is not a known VLAN


def test_syslog_and_counters(db):
    a = switch(db, "A", "10.0.0.1")
    for text in ("Host 0011.2233.4455 in vlan 10 is flapping between port Gi1/0/20 and port Gi1/0/24", "Duplicate address 10.0.0.9 on Vlan10", "A packet storm was detected on Gi1/0/3 storm-control"):
        db.add(SyslogMessage(switch_id=a.id, source_ip="10.0.0.1", severity=4, severity_label="WARN", message=text, raw_message=text, received_at=NOW - timedelta(minutes=5)))
    noisy, quiet = (SflowInterface(agent_ip="10.0.0.1", if_index=n, name=f"Gi1/0/{n}") for n in (1, 2))
    db.add_all([noisy, quiet])
    db.flush()
    for i, errors in ((noisy, 500), (quiet, 20)):
        db.add(InterfaceTraffic(interface_id=i.id, resolution=60, bucket=NOW - timedelta(minutes=9), counter_seconds=60, in_packets=5000, out_packets=0, errors=errors, discards=0))
    db.commit()
    result = checks(db)
    assert "Gi1/0/20" in result["mac-flap"]["findings"][0]["detail"] and result["dup-ip"]["status"] == "warning" and result["storm"]["status"] == "critical"
    (f,) = result["port-errors"]["findings"]
    assert "Gi1/0/1: 9,09% de erros" in f["detail"] and "Gi1/0/2" not in f["detail"]


def test_ping_status_and_findings(db):
    from app.diagnostics.ping import ping_overview

    a, b = switch(db, "A", "10.0.0.1"), switch(db, "B", "10.0.0.2")
    rows = {"ok": (5, 1, 0), "lossy": (5, 1, 40), "slow": (300, 1, 0), "jitter": (20, 90, 0), "down": (None, None, 100), "silent": (None, None, 100)}
    ids = {}
    for name in rows:
        t = PingTarget(name=name, address=f"{name}.example")
        db.add(t)
        db.flush()
        ids[name] = t.id
        lat, jit, loss = rows[name]
        db.add_all(PingSample(target_id=t.id, recorded_at=NOW - timedelta(minutes=n), latency_ms=lat, jitter_ms=jit, packet_loss_pct=loss) for n in range(1, 5))
    db.add(PingSample(target_id=ids["down"], recorded_at=NOW - timedelta(hours=3), latency_ms=1, packet_loss_pct=0))
    db.add(PingTarget(name="off", address="off.example", enabled=False))
    for sw, loss, lat in ((a, 0, 3.0), (b, 100, None)):
        db.add(SwitchMetric(switch_id=sw.id, latency_ms=lat, packet_loss_pct=loss, reachable=True, recorded_at=NOW - timedelta(minutes=2)))
    db.commit()
    items = {i["name"]: i for i in ping_overview(db, 24)["items"]}
    assert {k: v["status"] for k, v in items.items()} == {"ok": "ok", "lossy": "loss_critical", "slow": "slow", "jitter": "jitter", "down": "down", "silent": "down", "off": "paused", "A": "ok", "B": "blocked"}
    assert items["B"]["loss_pct"] is None and items["lossy"]["now"] == {"latency_ms": 5.0, "jitter_ms": 1.0, "loss_pct": 40.0}
    found = {f["title"]: f["severity"] for f in checks(db)["ping-target"]["findings"]}
    assert found == {"Perda de pacotes até lossy": "critical", "Latência alta até slow": "warning", "Latência instável até jitter": "warning", "down não responde": "critical", "silent nunca respondeu ao ping": "info"}


def test_collection_keeps_what_changed(db):
    from app.collectors.switch_collector import compare_stp

    a = switch(db, "A", "10.0.0.1")
    tree(db, a, "aaaa.0000.0001", topology_changes=10, collected_at=NOW - timedelta(hours=2))
    db.commit()
    fresh = [{"vlan_id": 10, "root_address": "bbbb.0000.0001", "topology_changes": 30}, {"vlan_id": 20, "root_address": "x", "topology_changes": 1}]
    compare_stp(db, a.id, fresh, NOW)
    db.commit()
    assert fresh[0]["changes_per_hour"] == pytest.approx(10) and "changes_per_hour" not in fresh[1]
    assert [(c.old_root, c.new_root) for c in db.query(StpRootChange)] == [("aaaa.0000.0001", "bbbb.0000.0001")]
    restarted = [{"vlan_id": 10, "root_address": "aaaa.0000.0001", "topology_changes": 2}]
    compare_stp(db, a.id, restarted, NOW)
    assert "changes_per_hour" not in restarted[0]


def test_routes_and_demo(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.demo_data import seed_demo
    from app.routers import diagnostics

    app = FastAPI()
    app.include_router(diagnostics.router)
    app.dependency_overrides = {get_db: lambda: db, get_current_user: lambda: SimpleNamespace(role="admin", username="a")}
    api, base = TestClient(app), "/api/diagnostics"
    for bad in ("-f", "--help", "a b", "x;ls", "999.1.1.1", "", "a..b"):
        assert api.post(f"{base}/targets", json={"name": "x", "address": bad}).status_code == 422, bad
    t = api.post(f"{base}/targets", json={"name": "DNS", "address": "Dns.Example"}).json()
    assert t["address"] == "dns.example" and api.post(f"{base}/targets", json={"name": "x", "address": "dns.example"}).status_code == 409
    assert api.put(f"{base}/targets/{t['id']}", json={"name": "Y", "address": "10.0.0.1", "enabled": False}).json()["name"] == "Y"
    s = api.get(f"{base}/settings").json()
    assert api.put(f"{base}/settings", json={**s, "loss_warn_pct": 50}).status_code == 422 and api.put(f"{base}/settings", json={**s, "loss_warn_pct": 5}).json()["loss_warn_pct"] == 5
    assert api.delete(f"{base}/targets/{t['id']}").status_code == 200
    seed_demo(db)
    result = {c["id"]: c["status"] for c in api.get(f"{base}/checks").json()}
    assert result["stp-mode"] == result["link-mismatch"] == result["mac-flap"] == result["stp-changes"] == "warning" and result["stp-split"] == "ok"
    stp = api.get(f"{base}/stp").json()
    assert stp["unread"] and stp["root_changes"] and stp["events"] and stp["protection"] and len(stp["trees"]) == 3
    assert len(api.get(f"{base}/ping").json()["items"]) == 11
