from datetime import datetime, timedelta

import pytest

from app.models import DependencyDay, FlowRecord, KnownNetwork, PolicyRule, SflowInterface, Site

NOW = datetime(2026, 12, 15, 18, 30)
PC, SERVER, DB = "10.1.10.5", "10.1.30.20", "10.1.30.30"


def flow(src, dst, port=443, at=NOW - timedelta(hours=3), to_service=True, **kw):
    values = dict(agent_ip="10.9.9.9", protocol=6, bytes=1_000_000, packets=2000, samples=10, sampling_rate=1000, tcp_flags=24, input_if=1, vlan=10)
    return FlowRecord(bucket=at, src_ip=src, dst_ip=dst, service_port=port, to_service=to_service if port else None, **{**values, **kw})


@pytest.fixture
def run(db):
    from app.dependencies.days import run_dependencies

    db.add_all(SflowInterface(agent_ip="10.9.9.9", if_index=n, role_auto=role) for n, role in ((1, "access"), (2, "access"), (9, "edge")))

    def go(*rows, now=NOW):
        db.add_all(rows)
        db.commit()
        run_dependencies(now)
        db.expire_all()
        return {(r.client, r.server, r.service_port): r for r in db.query(DependencyDay).order_by(DependencyDay.day)}

    return go


def view(db, days=7, ip=None):
    from app.dependencies.view import Conversations

    return Conversations(db, days, ip, NOW)


def test_both_directions_are_one_dependency(run):
    rows = run(flow(PC, SERVER), flow(SERVER, PC, to_service=False, bytes=9_000_000, vlan=30, input_if=2), flow(PC, SERVER, counted=False, bytes=5))
    row = rows[PC, SERVER, 443]
    assert len(rows) == 1 and (row.bytes, row.samples, row.client_vlan, row.server_vlan, row.attempt) == (10_000_000, 20, 10, 30, False)


def test_vlan_only_from_the_port_of_the_host(run):
    # The answer came back through the uplink already in the VLAN of the client.
    row = run(flow(PC, SERVER), flow(SERVER, PC, to_service=False, vlan=10, input_if=9))[PC, SERVER, 443]
    assert (row.client_vlan, row.server_vlan) == (10, None)


def test_unanswered_and_refused_are_attempts(run):
    rows = run(
        flow(PC, SERVER, 22, tcp_flags=2), flow(SERVER, PC, 22, to_service=False, tcp_flags=20), flow(PC, SERVER, 443, tcp_flags=2),
        flow(SERVER, PC, 443, to_service=False, tcp_flags=18), flow(PC, SERVER, 53, protocol=17, tcp_flags=None),
    )
    assert {k[2]: r.attempt for k, r in rows.items()} == {22: True, 443: False, 53: False}


def test_internet_is_bounded(db, run):
    from app.dependencies.days import get_settings

    get_settings(db).internet_detail = 2
    rows = run(*(flow(PC, f"8.8.8.{n}", samples=n) for n in range(1, 6)), flow("9.9.9.9", SERVER), flow("9.9.9.8", SERVER), flow(PC, "224.0.0.5"))
    assert set(rows) == {(PC, "8.8.8.5", 443), (PC, "8.8.8.4", 443), (PC, "internet", 443), ("internet", SERVER, 443)}
    assert rows[PC, "internet", 443].samples == 6 and rows["internet", SERVER, 443].samples == 20


def test_changing_ports_and_no_port(db, run):
    rows = run(flow(PC, SERVER, 50001), flow(PC, SERVER, 60001), flow(PC, SERVER, None, protocol=1), flow(SERVER, PC, None, protocol=1))
    assert {k[2]: r.samples for k, r in rows.items()} == {49152: 20, None: 20}


def test_runs_again_without_counting_twice_and_takes_late_minutes(db, run):
    from app.models import RollupState

    run(flow(PC, SERVER), flow(PC, SERVER, at=NOW - timedelta(days=2)))
    assert run()[PC, SERVER, 443].samples == 10
    assert db.query(DependencyDay).count() == 2
    db.get(RollupState, 86400).done_until = NOW - timedelta(days=2, hours=1)
    run(flow(PC, SERVER, at=NOW - timedelta(days=2)))
    assert [r.samples for r in db.query(DependencyDay).order_by(DependencyDay.day)] == [20, 10]


def test_new_needs_the_whole_earlier_period(db, run):
    old = [flow(PC, SERVER, at=NOW - timedelta(days=9)), flow(PC, "8.8.8.8", at=NOW - timedelta(days=9))]
    run(*old, flow(PC, SERVER), flow(PC, DB, 1433), flow(PC, "1.1.1.1"), flow(PC, DB, 23, tcp_flags=2))
    c = view(db)
    assert not c.comparable and not c.pick("new")
    db.add(DependencyDay(day=(NOW - timedelta(days=14)).date(), client=PC, server=SERVER, protocol=6, service_port=80, bytes=1, packets=1, samples=1, rate=1,
                         attempt=False, first_seen=NOW, last_seen=NOW))
    db.commit()
    c = view(db)
    # Another address of the internet and an unanswered try are not news.
    assert c.comparable and [(r["server"]["ip"], r["port"]) for r in c.pick("new")] == [(DB, 1433)]


def test_graph_matrix_and_known_vlan(db, run):
    site = Site(name="Matriz")
    db.add(site)
    db.flush()
    db.add_all([KnownNetwork(cidr="10.1.30.0/24", name="Servidores", site_id=site.id, vlan=30), KnownNetwork(cidr="10.1.30.30/32", name="ERP")])
    run(flow(PC, SERVER), flow(PC, DB, 1433), flow(SERVER, DB, 1433, input_if=2, vlan=30), flow(PC, "8.8.8.8"), flow(PC, DB, 22, tcp_flags=2))
    from app.dependencies.view import graph, vlan_matrix

    c = view(db)
    g = graph(c, "site")
    assert {(e["src"], e["dst"], e["conversations"]) for e in g["edges"]} == {("unknown", f"site:{site.id}", 2), ("unknown", "internet", 1)}
    assert next(n for n in g["nodes"] if n["label"] == "Matriz")["inside"] == 1_000_000
    assert {n["label"] for n in graph(c, "network")["nodes"]} == {"10.1.10.0/24", "Servidores (10.1.30.0/24)", "Internet"}
    assert {n["key"] for n in graph(c, "asset")["nodes"]} == {PC, SERVER, DB, "internet"}
    assert {(e["src"], e["dst"]) for e in graph(c, "asset", focus=SERVER)["edges"]} == {(PC, SERVER), (SERVER, DB)}
    m = vlan_matrix(c)
    assert {(x["client"], x["server"], x["conversations"]) for x in m["cells"]} == {("10", "30", 2), ("30", "30", 1), ("10", "internet", 1)}
    assert len(vlan_matrix(c, site.id)["cells"]) == 2


def test_policy_first_rule_wins(db, run):
    db.add_all([
        PolicyRule(position=1, name="ERP", action="allow", src="vlan:10", dst="net:10.1.30.30/32", protocol=6, port_from=1433, port_to=1433),
        PolicyRule(position=2, name="Resto do ERP", action="deny", src="any", dst="net:10.1.30.30/32"),
        PolicyRule(position=3, name="DNS do Google", action="deny", src="any", dst="net:8.8.8.8/32"),
    ])
    run(flow(PC, DB, 1433), flow(PC, DB, 22), flow(PC, SERVER), flow(DB, PC, None, protocol=1), flow(PC, "8.8.8.8"), flow(PC, "8.8.4.4"))
    c = view(db)
    found = {(r["server"]["ip"], r["port"]): (r["verdict"], r["rule"] and r["rule"].name) for r in c.rows}
    assert found == {
        (DB, 1433): ("allow", "ERP"), (DB, 22): ("deny", "Resto do ERP"), (SERVER, 443): ("uncovered", None), (DB, None): ("deny", "Resto do ERP"),
        ("8.8.8.8", 443): ("deny", "DNS do Google"), ("8.8.4.4", 443): ("uncovered", None),
    }


def test_export_of_a_server_warns_about_rare_flows(db, run):
    from app.dependencies.export import conversations_csv
    from zoneinfo import ZoneInfo

    db.add(KnownNetwork(cidr=f"{PC}/32", name="=cmd()"))
    run(flow(PC, SERVER), flow(SERVER, DB, 1433, samples=2), flow(PC, DB))
    c = view(db, ip=SERVER)
    text = conversations_csv(c, c.pick(), ZoneInfo("America/Sao_Paulo")).decode("utf-8-sig")
    lines = text.splitlines()
    assert "fluxos raros" in lines[1] and "1 em 1000" in lines[1] and "2995 pacotes" in lines[1]
    assert len(lines) == 6 and "Fluxo raro: só 2 amostra(s)" in text and "'=cmd()" in text and "15/12/2026 12:30" in text


def test_routes(db, run):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import get_current_user, require_admin
    from app.database import get_db
    from app.routers import dependencies

    app = FastAPI()
    app.include_router(dependencies.router)
    app.dependency_overrides = {get_db: lambda: db, get_current_user: lambda: None, require_admin: lambda: None}
    api = TestClient(app)
    today = datetime.utcnow()
    run(flow(PC, SERVER, at=today - timedelta(hours=5)), now=today)
    base = "/api/dependencies"
    for path in ("graph?level=asset", "conversations?only=rare", "vlans", "settings", "policy"):
        assert api.get(f"{base}/{path}").status_code == 200, path
    assert api.get(f"{base}/conversations?ip={SERVER}").json()["asset"]["ip"] == SERVER
    assert api.get(f"{base}/conversations?ip=x").status_code == 422
    assert [a["ip"] for a in api.get(f"{base}/assets?q=10.1").json()] == [SERVER, PC]
    for path in (f"conversations.csv?ip={SERVER}", "vlans.csv"):
        assert api.get(f"{base}/{path}").headers["content-disposition"].startswith("attachment")
    rule = {"name": "a", "action": "deny", "src": "vlan:10", "dst": "net:10.1.30.7/24", "protocol": 6, "port_from": 443}
    first, second = (api.post(f"{base}/policy", json=rule).json()["id"] for _ in range(2))
    assert api.post(f"{base}/policy/{second}/up").status_code == 204
    rules = api.get(f"{base}/policy").json()["rules"]
    assert [r["id"] for r in rules] == [second, first] and rules[0]["conversations"] == 1 and rules[0]["dst_label"] == "10.1.30.0/24"
    for bad in ({"src": "vlan:9999"}, {"src": "lua"}, {"dst": "net:10.0.0"}, {"port_to": 1}, {"port_from": None, "port_to": 5}, {"protocol": 1}):
        assert api.post(f"{base}/policy", json={**rule, **bad}).status_code == 422, bad
    assert api.delete(f"{base}/policy/{first}").status_code == 204
    assert api.put(f"{base}/settings", json={"rare_samples": 5, "internet_detail": 10}).json()["rare_samples"] == 5
