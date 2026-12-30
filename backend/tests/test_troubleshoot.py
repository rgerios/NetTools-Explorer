import socket
import struct
from datetime import date, datetime

import pytest

from app.analytics.paths import Network, allows
from app.collectors.port_help import commands, parse_counters
from app.models import MacEntry, Switch, SwitchConfigSnapshot, SwitchPort, User, Vlan, WifiAp, WifiClient, WifiController
from app.tools import traceroute


@pytest.fixture
def net(db):
    a, b, c = (Switch(name=n, ip_address=f"10.8.0.{i}", username="u", password="x", vendor="cisco_ios", status="online") for i, n in enumerate(("ACESSO-A", "CORE", "ACESSO-B"), 1))
    db.add_all([a, b, c])
    db.flush()
    up = dict(status="up", port_type="trunk", is_uplink=True)
    db.add_all([
        SwitchPort(switch_id=a.id, name="Gi1/0/24", uplink_remote_device="core.empresa.local", uplink_remote_port="GigabitEthernet1/0/1", allowed_vlans="10,20", **up),
        SwitchPort(switch_id=b.id, name="Gi1/0/1", uplink_remote_device="ACESSO-A", uplink_remote_port="Gi1/0/24", allowed_vlans="10,20-30", **up),
        SwitchPort(switch_id=b.id, name="Gi1/0/2", uplink_remote_device="ACESSO-B", uplink_remote_port="Gi1/0/24", allowed_vlans="10", **up),
        SwitchPort(switch_id=c.id, name="Gi1/0/24", status="up", port_type="trunk"),
        SwitchPort(switch_id=a.id, name="Gi1/0/3", status="up", native_vlan=20, connected_device_name="PC-ANA", connected_device_ip="10.8.3.3", connected_device_type="host"),
        SwitchPort(switch_id=c.id, name="Gi1/0/5", status="up", native_vlan=20, connected_device_name="IMPRESSORA", connected_device_ip="10.8.3.5", connected_device_type="host"),
    ])
    db.add_all(Vlan(switch_id=s.id, vlan_id=v, name=n) for s, v, n in ((a, 10, "Dados"), (b, 10, "dados"), (c, 10, "Dados"), (a, 20, "Voz"), (b, 20, "Voz"), (c, 20, "Telefonia")))
    db.add_all(MacEntry(switch_id=s.id, mac_address=m, vlan_id=20, port_name=p) for s, m, p in (
        (a, "aabb.cc00.0001", "GigabitEthernet1/0/3"), (b, "aabb.cc00.0001", "Gi1/0/1"), (c, "aa:bb:cc:00:00:02", "Gi1/0/5"), (b, "aabb.cc00.0002", "Gi1/0/2")))
    for s, secret, extra in ((a, "senhaA", "ntp server 10.0.0.9"), (c, "senhaB", "ntp server 10.0.0.8")):
        db.add(SwitchConfigSnapshot(switch_id=s.id, snapshot_date=date(2026, 1, 1), raw_config="ntp server 1.1.1.1", config_hash="0"))
        db.add(SwitchConfigSnapshot(switch_id=s.id, snapshot_date=date(2026, 1, 2), raw_config=f"hostname x\nenable secret {secret}\n{extra}", config_hash="1"))
    db.commit()
    return db


def test_search_finds_the_edge_port(net):
    n = Network(net)
    for q in ("AA:BB:CC:00:00:01", "pc-ana", "10.8.3.3", "cc000001"):
        (row,) = n.search(q, True, 50)
        assert (row["switch_name"], row["port_name"], row["hostname"], row["is_uplink"]) == ("ACESSO-A", "GigabitEthernet1/0/3", "PC-ANA", False) and row["port_id"], q
    assert [r["is_uplink"] for r in n.search("cc000001", False, 50)] == [False, True]
    assert n.search("", True, 1) and not n.search("nada disso", False, 50)


def test_a_name_is_not_given_to_two_macs_of_the_same_port(net):
    a = net.query(Switch).filter_by(name="ACESSO-A").one()
    net.add(MacEntry(switch_id=a.id, mac_address="aabb.cc00.0009", vlan_id=20, port_name="Gi1/0/3"))
    net.commit()
    assert Network(net).search("pc-ana", True, 50) == []


def test_wifi_client_and_ap_port(net):
    a = net.query(Switch).filter_by(name="ACESSO-A").one()
    c = WifiController(name="C", host="10.8.0.9", port=1, username="u", password="x")
    net.add(c)
    net.flush()
    ap = WifiAp(controller_id=c.id, mac="0c1122334455", name="AP-1", site="M", state="online", switch_id=a.id, switch_port="Gi1/0/24", radios=[])
    net.add(ap)
    net.flush()
    net.add_all([WifiClient(ap_id=ap.id, mac="ddddcc000001", name="celular", ip="10.8.5.5", ssid="Corp"), MacEntry(switch_id=a.id, mac_address="dddd.cc00.0001", vlan_id=10, port_name="Gi1/0/24")])
    net.commit()
    (row,) = Network(net).search("celular", True, 50)
    assert (row["ip_address"], row["wifi"], row["is_uplink"]) == ("10.8.5.5", "AP-1, Corp", False)
    assert Network(net).search("ap-1", True, 50)[0]["port_name"] == "Gi1/0/24"  # known only by the controller


def test_path_and_the_trunk_that_blocks(net):
    out = Network(net).trace("PC-ANA", "aabb.cc00.0002")
    assert [h["switch_name"] for h in out["hops"]] == ["ACESSO-A", "CORE", "ACESSO-B"]
    assert [(h["ingress_port"] or {}).get("name") for h in out["hops"]] == ["Gi1/0/3", "Gi1/0/1", "Gi1/0/24"]
    assert [h["egress_port"]["name"] for h in out["hops"]] == ["Gi1/0/24", "Gi1/0/2", "Gi1/0/5"]
    assert out["warnings"] == ["A VLAN 20 não passa em CORE (Gi1/0/2)."] and [h["vlan_ok"] for h in out["hops"]] == [True, False, True] and not out["routed"]
    assert Network(net).trace("ACESSO-A", "10.8.0.2")["warnings"] == []
    with pytest.raises(LookupError, match="não foi encontrado"):
        Network(net).trace("ACESSO-A", "fantasma")
    net.query(SwitchPort).filter_by(name="Gi1/0/2").one().status = "down"
    net.commit()
    with pytest.raises(LookupError, match="ligação ativa"):
        Network(net).trace("ACESSO-A", "ACESSO-B")


def test_vlan_report(net):
    out = Network(net).vlan_report()
    ten, twenty = out["vlans"]
    assert ten["warnings"] == [] and (ten["switch_count"], ten["trunk_ports"]) == (3, 4)
    texts = " ".join(w["text"] for w in twenty["warnings"])
    assert "Telefonia, Voz" in texts and "ACESSO-A, CORE; ACESSO-B" in texts and (twenty["access_ports"], twenty["mac_count"]) == (2, 2)


def test_allowed_vlans():
    trunk = lambda v: SwitchPort(port_type="trunk", allowed_vlans=v)  # noqa: E731
    assert allows(trunk(None), 5) and allows(trunk("ALL"), 5) and allows(trunk("1-4, 5"), 5) and allows(trunk("?"), 5) and allows(None, 5)
    assert not allows(trunk("1-4,6"), 5) and not allows(SwitchPort(port_type="access", native_vlan=4), 5)


@pytest.fixture
def api(net):
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.main import app

    user = User(username="ana", role="analyst")
    app.dependency_overrides.update({get_db: lambda: net, get_current_user: lambda: user})
    client = TestClient(app)
    client.user = user
    yield client
    app.dependency_overrides.clear()


def test_config_search_does_not_reveal_passwords(api):
    search = lambda q: api.get("/api/switches/configs/search", params={"q": q}).json()  # noqa: E731
    out = search("ntp server")
    assert (out["total_switches"], out["total_matches"], out["searched"]) == (2, 2, 2) and out["results"][0]["hits"] == [{"line_number": 3, "text": "ntp server 10.0.0.9"}]
    assert search("senhaA")["total_matches"] == 0
    ids = [s["id"] for s in api.get("/api/switches").json() if s["name"] != "CORE"]
    compare = lambda a, b: api.get(f"/api/switches/configs/compare?left_id={a}&right_id={b}")  # noqa: E731
    assert (compare(*ids).json()["added"], compare(*ids).json()["removed"]) == (2, 2) and "senha" not in compare(*ids).text
    api.user.role = "admin"
    assert search("senhaA")["total_matches"] == 1 and "senhaB" in compare(*ids).text
    core = next(s["id"] for s in api.get("/api/switches").json() if s["name"] == "CORE")
    assert compare(core, ids[0]).status_code == 404


def test_routes(api, net, monkeypatch):
    from app.routers import troubleshoot

    assert api.get("/api/switches/vlans/explorer").json()["total_vlans"] == 2
    assert api.get("/api/switches/path-trace", params={"from": "PC-ANA", "to": "CORE"}).json()["hops"][0]["step"] == 1
    assert api.get("/api/switches/path-trace", params={"from": "x", "to": "CORE"}).status_code == 404
    assert len(api.get("/api/switches/macs/search?edge_only=true").json()) == 2
    port = net.query(SwitchPort).filter_by(name="Gi1/0/3").one()
    base = f"/api/switches/{port.switch_id}/ports/{port.id}"
    assert api.get(f"{base}/remediation").json()["vendor_label"] == "Cisco IOS"
    monkeypatch.setattr(troubleshoot, "fetch_port_detail", lambda sw, name: CISCO)
    assert api.get(f"{base}/counters").json()["crc_errors"] == 7
    monkeypatch.setattr(troubleshoot, "fetch_port_detail", lambda sw, name: "outro formato")
    assert api.get(f"{base}/counters").status_code == 422
    # The application only watches: nothing here acts on a port.
    assert api.post(f"{base}/actions", json={}).status_code == 404 and api.post(f"{base}/tdr").status_code == 404


CISCO = """  Input queue: 0/2000/0/0 (size/max/drops/flushes); Total output drops: 42
     9876 packets input, 123456 bytes, 0 no buffer
     9 input errors, 7 CRC, 0 frame, 0 overrun, 0 ignored
     5432 packets output, 654321 bytes, 0 underruns
     0 output errors, 3 collisions, 1 interface resets"""


def test_counters():
    assert parse_counters(CISCO) == {"in_packets": 9876, "out_packets": 5432, "input_errors": 9, "crc_errors": 7, "output_drops": 42, "collisions": 3}
    assert parse_counters("12 input packets")["crc_errors"] is None and parse_counters("") is None


def test_commands_depend_on_the_port():
    ids = lambda **kw: [b["id"] for b in commands("cisco_ios", SwitchPort(name="Gi1/0/1", **{"port_type": "access", "status": "up", "is_uplink": False} | kw))["blocks"]]  # noqa: E731
    assert ids() == ["show", "edge", "bounce"] and ids(status="err-disabled", duplex="a-half") == ["show", "recover", "duplex", "edge"]
    assert ids(is_uplink=True, port_type="trunk") == ["show", "bounce"]
    assert commands("extreme_exos", SwitchPort(name="1:1"))["blocks"] == []


def _packet(kind, ident, seq, inner=True):
    header = lambda proto: struct.pack("!BBHHHBBH4s4s", 0x45, 0, 0, 0, 0, 64, proto, 0, b"\1\1\1\1", b"\2\2\2\2")  # noqa: E731
    ours = traceroute.echo(ident, seq)
    return header(1) + (struct.pack("!BBHHH", 0, 0, 0, ident, seq) if kind == 0 else struct.pack("!BBHI", kind, 0, 0, 0) + header(1) + ours)


def test_reads_only_answers_to_our_packets():
    assert traceroute.read_reply(_packet(0, 7, 65), 7) == ("reply", 65) and traceroute.read_reply(_packet(11, 7, 66), 7) == ("exceeded", 66)
    assert traceroute.read_reply(_packet(11, 8, 66), 7) is None and traceroute.read_reply(b"\x45", 7) is None
    assert traceroute._checksum(traceroute.echo(1, 2)) == 0


def _answers(end, count, lost=()):
    return [(h, "reply" if h == end else "exceeded", f"10.0.0.{h}", 2.0 * h) for h in range(1, end + 1) for n in range(count) if n >= dict(lost).get(h, 0)]


def test_loss_counts_only_when_it_reaches_the_destination():
    see = lambda answers, n=10: traceroute.summarize("10.0.0.4", answers, n, 2)  # noqa: E731
    ok = see(_answers(4, 10, {2: 8}))
    assert (ok["status"], ok["bottleneck_hop"], ok["hops"][1]["loss_pct"], ok["hops"][3]["avg_ms"]) == ("ok", None, 80, 8) and "saltos do meio" in ok["diagnosis"]
    bad = see(_answers(4, 10, {2: 3, 3: 10, 4: 2}))
    assert (bad["status"], bad["bottleneck_hop"], bad["hops"][2]["ip"]) == ("loss", 2, None)
    half = see([a for a in _answers(4, 10) if a[0] < 3])
    assert half["status"] == "incomplete" and "10.0.0.2" in half["diagnosis"] and len(half["hops"]) == 2
    assert see([])["hops"] == []


def test_traceroute_route(api, monkeypatch):
    from app.models import ToolSettings

    ask = lambda host="10.0.0.4": api.post("/api/tools/traceroute", json={"host": host})  # noqa: E731
    monkeypatch.setattr(traceroute, "probe", lambda ip, count, hops: _answers(4, count))
    out = ask().json()
    assert (out["status"], len(out["hops"]), out["sent"]) == ("ok", 4, 5)
    assert ask("127.0.0.1").status_code == 502 and ask("-x").status_code == 422
    api.user.role = "admin"
    api.put("/api/tools/settings", json={"external_lookups": False, "analysts_can_test": False})
    api.user.role = "analyst"
    assert ask().status_code == 403


def test_real_packets():
    """Crosses the network of the container up to its gateway."""
    with open("/proc/net/route") as f:
        gateway = next((socket.inet_ntoa(struct.pack("<L", int(x.split()[2], 16))) for x in f.readlines()[1:] if x.split()[1] == "00000000"), None)
    if gateway is None:
        pytest.skip("sem rota padrão")
    answers = traceroute.probe(gateway, 2, 5)
    assert min(a[0] for a in answers) == 1 and all(a[1:3] == ("reply", gateway) for a in answers)
