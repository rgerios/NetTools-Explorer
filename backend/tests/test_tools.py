import asyncio
import json
from types import SimpleNamespace

import pytest

from app.tools import connect, lookup, targets


def test_what_people_type():
    assert targets.parse_ports("80, 443;8080-8082 22 - 23") == [22, 23, 80, 443, 8080, 8081, 8082] and targets.parse_ports("") == []
    for bad in ("0", "70000", "90-80", "abc", "1-2-3"):
        with pytest.raises(ValueError):
            targets.parse_ports(bad)
    text = "https://Site.example/a?b=1\n10.0.0.1:8080, 10.0.0.1:8080\n# nota\n[2001:db8::1]:443\n2001:db8::2"
    assert targets.parse_hosts(text) == [("site.example", None), ("10.0.0.1", 8080), ("2001:db8::1", 443), ("2001:db8::2", None)]
    for bad in ("-f", "a b", "10.0.0.1:99999", "2130706433", "127.1", "0x7f000001", "x|ls", "$(ls)"):
        with pytest.raises(ValueError):
            targets.parse_hosts(bad)


def test_the_server_itself_is_never_a_destination(monkeypatch):
    for ip in ("127.0.0.1", "::1", "0.0.0.0", "169.254.169.254", "::ffff:127.0.0.1", "fe80::1", "224.0.0.1"):
        assert targets.forbidden(ip), ip
    assert not targets.forbidden("10.0.0.1") and not targets.forbidden("8.8.8.8")
    import ipaddress

    monkeypatch.setattr(targets, "_own_networks", lambda: [ipaddress.ip_network("172.18.0.0/16")])
    assert targets.forbidden("172.18.0.2") and not targets.forbidden("172.19.0.2")


def run(hosts, **kw):
    async def go():
        async def greet(_, writer):
            writer.write(b"SSH-2.0-Teste\r\n")
            await writer.drain()

        server = await asyncio.start_server(greet, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        closed = await asyncio.start_server(greet, "127.0.0.1", 0)
        shut = closed.sockets[0].getsockname()[1]
        closed.close()
        await closed.wait_closed()
        out = [json.loads(x) async for x in connect.run_tests({h: [port, shut] for h in hosts}, kw.get("ping", False), 1, kw.get("tls", False))]
        server.close()
        return out, port, shut

    return asyncio.run(go())


def test_open_refused_and_banner(monkeypatch):
    monkeypatch.setattr(connect, "forbidden", lambda ip: False)
    lines, port, shut = run(["127.0.0.1"], ping=True, tls=True)
    assert lines[0] == {"type": "start", "total": 3} and lines[-1] == {"type": "done"}
    by = {r["port"]: r for r in lines[1:-1]}
    assert by[port]["status"] == "open" and by[port]["banner"] == "SSH-2.0-Teste" and by[port]["tls"]["ok"] is False and by[port]["latency_ms"] > 0
    assert by[shut]["status"] == "refused" and by[None]["status"] == "open" and by[None]["loss_pct"] == 0
    assert connect._running == 0


def test_internal_address_and_unknown_name():
    lines, *_ = run(["127.0.0.1", "nome.invalid"])
    assert {r["status"] for r in lines[1:-1]} == {"error"} and any("próprio servidor" in r["error"] for r in lines[1:-1])


def test_too_many_runs(monkeypatch):
    monkeypatch.setattr(connect, "_running", connect.MAX_RUNS)
    lines, *_ = run(["127.0.0.1"])
    assert [r["type"] for r in lines] == ["error"]


def test_certificate(tmp_path):
    import ssl
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "erp.local")])
    now = datetime.now(timezone.utc)
    cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - timedelta(days=9)).not_valid_after(now + timedelta(days=10, hours=1)).sign(key, hashes.SHA256())
    path = tmp_path / "c.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(path)

    async def go():
        server = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0, ssl=context)
        port = server.sockets[0].getsockname()[1]
        out = await connect.test_port("erp.local", "127.0.0.1", port, 1, True)
        server.close()
        return out

    found = asyncio.run(go())["tls"]
    assert found["ok"] and found["name"] == "erp.local" and found["days_left"] == 10 and found["version"].startswith("TLS")


def test_rdap_and_scope():
    person = {"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Empresa X"]]], "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@x.example"]]]}]}
    out = lookup.parse_rdap({"name": "NET-X", "startAddress": "203.0.113.0", "endAddress": "203.0.113.255", "cidr0_cidrs": [{"v4prefix": "203.0.113.0", "length": 24}], "entities": [person],
                             "events": [{"eventAction": "registration", "eventDate": "2020-01-02"}]}, "rdap.example")
    assert out["organization"] == "Empresa X" and out["cidr"] == ["203.0.113.0/24"] and out["registered_at"] == "2020-01-02"
    assert {"role": "abuse", "name": None, "email": "abuse@x.example"} in out["contacts"]
    assert [lookup.scope_of(i) for i in ("8.8.8.8", "10.0.0.1", "100.64.0.1", "127.0.0.1")] == ["public", "private", "private", "special"]


def test_nothing_leaves_without_permission(monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("saiu da rede")

    for name in ("_json", "_ask_whois"):
        monkeypatch.setattr(lookup, name, boom)
    monkeypatch.setattr(lookup, "_reverse", lambda *a: None)
    monkeypatch.setattr(lookup, "_cache", {})
    out = lookup.whois_lookup("8.8.8.8", "", False)
    assert out["scope"] == "public" and out["rdap"] is None and out["errors"] == []
    assert lookup.whois_lookup("10.0.0.1", "", True)["errors"] == []  # private: never, even when allowed
    assert len(lookup.whois_lookup("8.8.8.8", "", True)["errors"]) == 3 and lookup._cache == {}
    monkeypatch.setattr(lookup.dns.query, "udp_with_fallback", boom)
    for server in ("google", "1.0.0.1"):
        with pytest.raises(lookup.NotAllowed):
            lookup.dns_lookup("a.example", "A", server, "", False)


def test_dns_answer(monkeypatch):
    import dns.message
    import dns.rrset

    def fake(query, server, timeout):
        reply = dns.message.make_response(query)
        if server == "10.0.0.53" and query.question[0].rdtype == 1:
            reply.answer.append(dns.rrset.from_text(query.question[0].name, 60, "IN", "A", "10.0.0.9"))
        return reply, False

    monkeypatch.setattr(lookup.dns.query, "udp_with_fallback", fake)
    out = lookup.dns_lookup("erp.local", "ALL", "system", "10.0.0.53", False)
    assert out["status"] == "NOERROR" and out["answers"] == [{"name": "erp.local.", "ttl": 60, "type": "A", "data": "10.0.0.9"}]
    assert lookup.dns_lookup("10.0.0.9", "A", "10.0.0.53", "", False)["types"] == ("PTR",)


def test_routes(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.models import KnownNetwork
    from app.routers import tools

    events = []
    monkeypatch.setattr(tools, "log_event", lambda **kw: events.append(kw["message"]))
    monkeypatch.setattr(tools, "_logged", {})
    monkeypatch.setattr(lookup, "_reverse", lambda *a: None)
    user = SimpleNamespace(role="analyst", username="ana")
    app = FastAPI()
    app.include_router(tools.router)
    app.dependency_overrides = {get_db: lambda: db, get_current_user: lambda: user}
    api, base = TestClient(app), "/api/tools"
    test = lambda **kw: api.post(f"{base}/connect", json={"hosts": "127.0.0.1", "ports": "80", **kw})  # noqa: E731
    assert [json.loads(x)["type"] for x in test().text.splitlines()] == ["start", "result", "done"] and test().status_code == 200
    assert len(events) == 1 and events[0].startswith("ana testou 127.0.0.1")
    for bad in ({"hosts": ""}, {"hosts": "-f"}, {"ports": ""}, {"ports": "1-2000"}, {"timeout": 60}, {"mode": "x"}):
        assert test(**bad).status_code == 422, bad
    assert test(hosts="127.0.0.1:81", ports="").status_code == 200 and test(mode="ping", ports="").status_code == 200
    assert api.put(f"{base}/settings", json={"external_lookups": True, "analysts_can_test": True}).status_code == 403
    assert api.get(f"{base}/settings").json() == {"external_lookups": False, "analysts_can_test": True}
    assert api.get(f"{base}/dns?q=a.example&server=google").status_code == 409
    db.add(KnownNetwork(cidr="10.0.0.0/24", name="Servidores"))
    db.commit()
    assert api.get(f"{base}/whois?q=10.0.0.9").json()["known_network"] == "Servidores"
    user.role = "admin"
    assert api.put(f"{base}/settings", json={"external_lookups": False, "analysts_can_test": False}).status_code == 200
    user.role = "analyst"
    assert test().status_code == 403
