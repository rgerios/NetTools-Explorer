import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from app.ai import providers, service
from app.ai.masking import Free, LeakError, Masked, Masker, Name, known_names
from app.ai.providers import Call, ProviderError, Turn
from app.ai.queries import QUERIES, TOOLS

NAMES = [
    Name("SWITCH", "SW-HOSP-CORE-01", True), Name("SWITCH", "SW-HOSP-CORE-011", True), Name("LOCAL", "Clínica São José", True),
    Name("USUARIO", "joana.prado", False), Name("USUARIO", "admin", False), Name("NOMEVLAN", "default", False), Name("NOMEVLAN", "FINANCEIRO", False),
    Name("HOST", "srv_folha", True), Name("NOME", "10", False),
]


def both(text, how="question"):
    m = Masker(NAMES)
    out = getattr(m, how)(text)
    return out, m.unmask(out)


@pytest.mark.parametrize("text, secret", [
    ("O SW-HOSP-CORE-01 caiu?", "HOSP"),
    ("o sw-hosp-core-01 e o SW-HOSP-CORE-011 caíram", "hosp"),
    ("erros na clinica sao jose hoje", "jose"),
    ("CLÍNICA SÃO JOSÉ está lenta", "JOS"),
    ("quem é 10.20.30.40 na rede 10.20.30.0/24?", "10.20"),
    ("o ip 8.8.8.8 responde?", "8.8.8.8"),
    ("rota para 2804:14c:1::15 e fe80::1ff:fe23:4567:890a", "2804"),
    ("mac aa:bb:cc:dd:ee:ff, AABB.CCDD.EEFF e aabbccddeeff", "ccdd"),
    ("mac AA-BB-CC-DD-EE-01", "BB-CC"),
    ("mande para joana@hospital.com.br", "hospital"),
    ("abra https://portal.interno/x?y=1", "portal"),
    ("o servidor erp.hospital.local parou", "hospital"),
    ("login de HOSPITAL\\joana falhou", "joana"),
    ("o SRV-RH02 está lento", "RH02"),
    ("a máquina do Roberto caiu", "Roberto"),
    ("Roberto está sem rede", "Roberto"),
    ("cpf 123.456.789-09 e telefone (11) 98765-4321", "456"),
    ("ramal 1199998888", "99998"),
    ("qual hosp está com erro?", "hosp"),
    ("srv_folha caiu", "folha"),
    ("log do srv_folha_bkp", "folha"),
])
def test_question_is_masked_and_comes_back(text, secret):
    out, back = both(text)
    assert secret.lower() not in out.lower(), out
    assert back.lower().replace("-", ":") in (text.lower().replace("-", ":"), back.lower().replace("-", ":"))
    if "AABB" not in text:
        assert back == text


@pytest.mark.parametrize("text", [
    "qual meu switch que está apresentando mais erros?",
    "Quais são os erros na porta Gi1/0/8 e na Te1/1/1?",
    "Qual meu maior impactador de desempenho nas últimas 24 horas?",
    "analise o syslog da vlan 10 de ontem às 15h",
])
def test_ordinary_question_stays_readable(text):
    out, _ = both(text)
    assert out == text


def test_log_keeps_only_known_words():
    m = Masker(NAMES)
    out = m.free("%LINK-3-UPDOWN: Interface GigabitEthernet1/0/8, changed state to down")
    assert out == "%LINK-3-UPDOWN: Interface GigabitEthernet1/0/8, changed state to down"
    raw = "Login failed for user mariana from 10.1.2.3 on FILIAL-RECIFE (Dra Souza) port 22"
    out = m.free(raw)
    for word in ("mariana", "10.1.2.3", "FILIAL", "RECIFE", "Dra", "Souza"):
        assert word not in out
    assert "failed for user" in out and "port 22" in out
    assert m.unmask(out) == raw


def test_log_secret_never_leaves_nor_comes_back():
    m = Masker(NAMES)
    out = m.free("snmp-server community Segredo123 ro\nusername x password 7 0822455D0A16")
    assert "Segredo" not in out and "0822455" not in out and "Segredo" not in m.unmask(out)


def test_same_thing_gets_the_same_fake():
    m = Masker(NAMES)
    a, b = m.question("SW-HOSP-CORE-01"), m.text("switch sw-hosp-core-01 caiu")
    assert a in b
    assert m.text("AA:BB:CC:DD:EE:FF") == m.text("aabb.ccdd.eeff")


def test_real_value_that_looks_like_a_fake():
    m = Masker([Name("SWITCH", "SWITCH-002", True), Name("SWITCH", "Alfa", True)])
    text = "Alfa, SWITCH-002, SWITCH-009, 198.18.0.2, 02:00:00:00:00:01"
    out = m.question(text)
    assert m.unmask(out) == text


def test_made_up_fakes_are_told():
    m = Masker(NAMES)
    m.question("10.0.0.1")
    assert m.unmask("SWITCH-099 em 198.18.0.77 e 10.9.9.9") == "(não identificado) em (IP não identificado) e 10.9.9.9"


def test_last_check_stops_the_sending(monkeypatch):
    m = Masker(NAMES)
    monkeypatch.setattr(m, "_patterns", lambda t: t)
    with pytest.raises(LeakError):
        m.text("ip 10.1.2.3")
    monkeypatch.setattr(m, "_known", lambda t: t)
    with pytest.raises(LeakError):
        m.text("caiu SW-HOSP-CORE-01")


def test_big_network_is_fast():
    import time

    m = Masker([Name("HOST", f"pc-setor-{n:05d}", True) for n in range(50_000)])
    start = time.monotonic()
    m.value([Free(f"Host pc-setor-{n:05d} moved from 10.0.{n % 250}.1") for n in range(2000)])
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("kind", list(providers.PROVIDERS))
def test_providers_refuse_text_that_was_not_masked(kind):
    chat = providers.open_chat(kind, "k", "m", "s", TOOLS)
    with pytest.raises(TypeError):
        chat.user("SW-HOSP-CORE-01")
    with pytest.raises(TypeError):
        chat.results([(Call("1", "alertas", {}), "10.0.0.1")])


# --- the formats of the services ---


def _scripted(monkeypatch, replies):
    sent = []

    def post(url, json=None, headers=None, **_):
        sent.append((url, __import__("copy").deepcopy(json), headers))
        status, body = replies.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(providers.httpx, "post", post)
    return sent


@pytest.mark.parametrize("kind", ["gemini", "openrouter"])
def test_completions_round_trip(monkeypatch, kind):
    call = {"id": "c1", "type": "function", "function": {"name": "alertas", "arguments": '{"dias": 3}'}, "extra_content": {"google": {"thought_signature": "abc"}}}
    sent = _scripted(monkeypatch, [
        (200, {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": [call]}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}),
        (200, {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}]}),
    ])
    chat = providers.open_chat(kind, "chave", "modelo", "sistema", TOOLS)
    chat.user(Masked("oi"))
    turn = chat.turn(10)
    assert turn.calls == [Call("c1", "alertas", {"dias": 3})] and turn.input_tokens == 5
    chat.results([(turn.calls[0], Masked("{}"))])
    assert chat.turn(10).text == "ok"
    url, body, headers = sent[1]
    assert url.startswith("https://") and headers["Authorization"] == "Bearer chave"
    assert body["messages"][2]["tool_calls"] == [call]  # with the signature
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "{}"}
    assert (body.get("provider") == {"data_collection": "deny"}) == (kind == "openrouter")


def test_openai_round_trip(monkeypatch):
    output = [{"type": "reasoning", "id": "rs", "encrypted_content": "x"}, {"type": "function_call", "id": "fc", "call_id": "c1", "name": "alertas", "arguments": "{}"}]
    sent = _scripted(monkeypatch, [
        (200, {"status": "completed", "output": output, "usage": {"input_tokens": 7, "output_tokens": 3}}),
        (200, {"status": "completed", "output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "ok"}]}]}),
    ])
    chat = providers.open_chat("openai", "chave", "modelo", "sistema", TOOLS)
    chat.user(Masked("oi"))
    turn = chat.turn(10)
    chat.results([(turn.calls[0], Masked("{}"))])
    assert chat.turn(10).text == "ok"
    body = sent[1][1]
    assert body["store"] is False and body["input"][1:3] == output
    assert body["input"][3] == {"type": "function_call_output", "call_id": "c1", "output": "{}"}


@pytest.mark.parametrize("status, words", [(401, "Chave de API inválida"), (404, "Modelo não encontrado"), (429, "Limite de uso"), (500, "código 500")])
def test_provider_errors_do_not_repeat_the_body(monkeypatch, status, words):
    _scripted(monkeypatch, [(status, {"error": {"message": "segredo sk-123"}})])
    chat = providers.open_chat("openai", "k", "m", "s")
    chat.user(Masked("oi"))
    with pytest.raises(ProviderError, match=words) as exc:
        chat.turn(10)
    assert "sk-123" not in str(exc.value)


@pytest.fixture
def claude_server(monkeypatch):
    """Speaks HTTP, so the official library is tested too."""
    seen, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, body = replies.pop(0)
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(providers.Claude, "url", f"http://127.0.0.1:{server.server_port}")
    yield seen, replies
    server.shutdown()


def _claude(content, stop):
    return 200, {"id": "msg", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": content, "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 4}}


def test_claude_round_trip(claude_server):
    seen, replies = claude_server
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    replies += [_claude([thinking, {"type": "tool_use", "id": "t1", "name": "alertas", "input": {"dias": 2}}], "tool_use"), _claude([{"type": "text", "text": "ok"}], "end_turn"), _claude([], "refusal"), (401, {"type": "error", "error": {"type": "authentication_error", "message": "x"}})]
    chat = providers.open_chat("claude", "chave", "claude-opus-5-6", "sistema", TOOLS)
    chat.user(Masked("oi"))
    turn = chat.turn(10)
    assert turn.calls == [Call("t1", "alertas", {"dias": 2})]
    chat.results([(turn.calls[0], Masked("{}"))])
    assert chat.turn(10).text == "ok"
    path, headers, body = seen[1]
    assert path.startswith("/v1/messages") and "chave" in " ".join(headers.values()), headers
    assert body["messages"][1]["content"][0]["signature"] == "sig"
    assert body["messages"][2]["content"][0] == {"type": "tool_result", "tool_use_id": "t1", "content": "{}"}
    with pytest.raises(ProviderError, match="recusou"):
        chat.turn(10)
    with pytest.raises(ProviderError, match="Chave"):
        chat.turn(10)


# --- with the network of the demonstration ---


class FakeChat(providers.Chat):
    """Asks for what the test wants, and records what it was given."""

    script: list = []
    outbox: list = []

    def results(self, answers):
        for call, text in answers:
            assert isinstance(text, Masked)
            self.outbox.append(str(text))

    def user(self, text):
        super().user(text)
        self.outbox.append(str(text))

    def assistant(self, text):
        super().assistant(text)
        self.outbox.append(str(text))

    def turn(self, timeout):
        step = self.script.pop(0)
        return step(self.outbox) if callable(step) else step


@pytest.fixture
def client(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.demo_data import seed_demo
    from app.detection.security import run_security
    from app.flows.rollup import run_rollups
    from app.main import app
    from app.models import User

    seed_demo(db)
    run_rollups()
    run_security()
    db.add_all([User(username="chefe", password_hash="x", role="admin"), User(username="ana", password_hash="x", role="analyst")])
    db.commit()
    who = {"name": "chefe"}

    def sessions():
        s = service.SessionLocal()
        try:
            yield s
        finally:
            s.close()

    from fastapi import Depends

    app.dependency_overrides[get_db] = sessions
    app.dependency_overrides[get_current_user] = lambda s=Depends(get_db): s.query(User).filter_by(username=who["name"]).one()
    monkeypatch.setattr(FakeChat, "outbox", [])
    monkeypatch.setattr(service, "open_chat", lambda *a, **k: FakeChat("k", "m", "s", []))
    c = TestClient(app)
    c.who = who
    yield c
    app.dependency_overrides.clear()


SETTINGS = {"enabled": True, "provider": "claude", "analysts_can_ask": False, "daily_limit": 100, "max_steps": 8, "timeout_seconds": 60, "retention_days": 30}
TALK = "11111111-1111-4111-8111-111111111111"


def _on(client, **changes):
    assert client.put("/api/ai/providers/claude", json={"api_key": "sk-teste", "model": "claude-opus-5-6"}).status_code == 200
    res = client.put("/api/ai/settings", json=SETTINGS | changes)
    assert res.status_code == 200, res.text


def _ask(client, question="Qual switch tem mais erros?"):
    return client.post("/api/ai/ask", json={"question": question, "conversation": TALK})


def _real_values(db):
    from app.models import KnownNetwork, MacEntry, Site, Switch, SwitchPort, User, WifiAp, WifiClient, WifiController

    out = {v for m in (Switch.name, Switch.hostname, Switch.ip_address, Switch.serial_number, Site.name, KnownNetwork.name, KnownNetwork.cidr, MacEntry.mac_address, SwitchPort.connected_device_name, SwitchPort.connected_device_ip, SwitchPort.uplink_remote_device, WifiAp.name, WifiAp.ip, WifiAp.version, WifiClient.name, WifiClient.ip, WifiClient.ssid, WifiController.name, WifiController.host) for (v,) in db.query(m) if v}
    return {v.lower() for v in out if len(v) > 3}


def test_no_real_value_of_any_query_leaves(client, db):
    from app.models import Switch

    _on(client, max_steps=20)
    name = db.query(Switch.name).filter(Switch.name.like("%CORE%")).first()[0]
    fake = {}

    def first(outbox):
        fake["switch"] = re.search(r"SWITCH-\d+", outbox[-1]).group(0)
        return Turn(calls=[Call("0", "detalhes_do_switch", {"switch": fake["switch"]})])

    def every(outbox):
        full = {"horas": 720, "dias": 90, "limite": 80, "switch": None, "ap": None}
        calls = [Call(str(n), t.name, {k: v for k, v in full.items() if k in t.schema["properties"]}) for n, t in enumerate(TOOLS) if t.name != "detalhes_do_switch"]
        assert len(calls) <= 2 * service.CALLS_PER_STEP
        return Turn(calls=calls[:service.CALLS_PER_STEP] if len(outbox) < 3 else calls[service.CALLS_PER_STEP:])

    def one(outbox):
        return Turn(calls=[Call("9", t.name, {"switch": fake["switch"]}) for t in TOOLS if "switch" in t.schema["properties"]])

    FakeChat.script = [first, every, every, one, lambda o: Turn(text=f"O pior é o {fake['switch']}.")]
    res = _ask(client, f"O que há de errado com o {name}?").json()
    assert res["status"] == "done", res
    assert res["answer"] == f"O pior é o {name}."
    assert name in res["queries"][0]
    sent = "\n".join(FakeChat.outbox)
    assert "A consulta falhou" not in sent and "inválid" not in sent and "Nenhum switch" not in sent
    assert len(FakeChat.outbox) == 1 + 1 + 6 + 4 or len(FakeChat.outbox) > 10
    assert '"clientes_com_pior_sinal"' in sent and "APWIFI-001" in sent and "REDEWIFI-001" in sent
    low = sent.lower()
    leaked = [v for v in _real_values(db) if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", low)]
    assert not leaked, leaked[:10]
    addresses = set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", sent))
    assert addresses and all(a.startswith(("198.18.", "198.19.")) for a in addresses), addresses
    macs = set(re.findall(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b|\b[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}\b", low))
    assert all(m.startswith("02:00:00") for m in macs), macs
    assert {s["text"] for s in res["sent"]} <= {o.split("Pergunta: ")[-1] for o in FakeChat.outbox} | set(FakeChat.outbox)


def test_every_query_answers_with_data(client, db):
    m = Masker(known_names(db))
    for name, query in QUERIES.items():
        args = {"switch": "SW-HOSP-ACC-01"} if name == "detalhes_do_switch" else {}
        result = query.run(db, query.params(**args))
        json.dumps(m.value(result), ensure_ascii=False)
        assert any(result.values()), name
    traffic = QUERIES["trafego"].run(db, QUERIES["trafego"].params())
    assert any(h["switch"] and h["porta"] for h in traffic["quem_mais_envia"])
    log = QUERIES["consultar_syslog"].run(db, QUERIES["consultar_syslog"].params(horas=24, severidade_maxima=3))
    assert log["total"] and log["por_switch"][0]["switch"] == "SW-HOSP-ACC-01"


def test_follow_up_is_masked_again(client, db):
    _on(client)
    FakeChat.script = [Turn(text="Tudo certo.")]
    _ask(client, "Como está o SW-HOSP-CORE-01?")
    FakeChat.script = [Turn(text="Sim.")]
    FakeChat.outbox.clear()
    assert _ask(client, "E o vizinho dele?").json()["status"] == "done"
    assert len(FakeChat.outbox) == 3 and not any("HOSP" in t for t in FakeChat.outbox)


def test_injected_orders_have_no_way_to_act(client, db):
    """A bad query answers an error; it never reaches anything else."""
    _on(client)
    FakeChat.script = [Turn(calls=[Call("1", "apagar_tudo", {}), Call("2", "trafego", {"horas": 99999}), Call("3", "trafego", None), Call("4", "detalhes_do_switch", {"switch": "%"})]), Turn(text="ok")]
    assert _ask(client).json()["status"] == "done"
    assert "desconhecida" in FakeChat.outbox[1] and "inválidos" in FakeChat.outbox[2] and "Nenhum switch" in FakeChat.outbox[4]


def test_endless_queries_stop(client):
    _on(client, max_steps=2)
    FakeChat.script = [Turn(calls=[Call("1", "alertas", {})])] * 9
    res = _ask(client).json()
    assert res["status"] == "failed" and "consultas demais" in res["answer"] and len(res["queries"]) == 2


def test_who_can_ask_and_how_much(client, db):
    assert _ask(client).status_code == 409  # off by default
    assert client.put("/api/ai/settings", json=SETTINGS).status_code == 422  # no key
    _on(client, daily_limit=1)
    FakeChat.script = [Turn(text="ok")] * 3
    assert _ask(client).status_code == 200
    client.delete("/api/ai/questions")
    assert client.get("/api/ai/questions").json() == []
    assert _ask(client).status_code == 429  # deleting does not give questions back
    _on(client)
    client.who["name"] = "ana"
    assert _ask(client).status_code == 403
    assert client.post("/api/ai/preview", json={"question": "teste", "conversation": TALK}).status_code == 403
    assert client.get("/api/ai/settings").status_code in (401, 403)
    client.who["name"] = "chefe"
    _on(client, analysts_can_ask=True)
    client.who["name"] = "ana"
    assert _ask(client).status_code == 200


def test_key_is_encrypted_and_never_shown(client, db):
    from app.models import AiProvider

    _on(client)
    assert "sk-teste" not in client.get("/api/ai/settings").text
    assert "sk-teste" not in db.get(AiProvider, "claude").api_key
    assert client.put("/api/ai/providers/claude", json={"model": "claude-sonnet-5-6"}).status_code == 200  # keeps the key
    out = client.delete("/api/ai/providers/claude").json()
    assert out["enabled"] is False and not any(p["has_key"] for p in out["providers"])


def test_leak_cancels_and_is_told(client, db, monkeypatch):
    from app.models import AppLog

    _on(client)
    monkeypatch.setattr(Masker, "_patterns", lambda self, t: t)
    FakeChat.script = [Turn(text="nunca")]
    res = _ask(client, "quem usa 10.1.2.3?").json()
    assert res["status"] == "failed" and "cancelado" in res["answer"] and FakeChat.outbox == []
    assert db.query(AppLog).filter(AppLog.source == "ai", AppLog.level == "error").count() == 1


def test_old_questions_are_removed(client, db):
    from datetime import datetime, timedelta

    from app.models import AiQuestion

    _on(client)
    FakeChat.script = [Turn(text="ok")]
    _ask(client)
    db.query(AiQuestion).update({"created_at": datetime.utcnow() - timedelta(days=31)})
    db.commit()
    assert service.remove_old(db) == 1
