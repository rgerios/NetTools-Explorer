import json
from datetime import datetime, timedelta

import pytest

from app.models import (Alert, AlertLink, FlowRecord, InterfaceTraffic, NotificationChannel, NotificationEvent, NotificationSilence, SflowInterface, Switch,
                        SwitchMetric, SyslogMessage)

NOW = datetime(2026, 12, 15, 18, 0)
HOST = "10.1.10.5"


def attack(db, severity="warning", subject=HOST, kind="port-scan", **kw):
    row = Alert(kind=kind, subject=subject, severity=severity, started_at=NOW - timedelta(minutes=5), hypothesis=f"{subject} fez algo",
                evidence={"subject_name": "PC-01", "facts": [], "lists": [{"title": "Alvos", "rows": [{"ip": "10.1.30.20", "name": None, "value": 1, "text": "1 porta"}]}], "samples": 3}, **kw)
    db.add(row)
    db.commit()
    return row


def link_alert(db, **kw):
    sw = Switch(name="CORE", ip_address="10.9.9.1", vendor="cisco_ios", username="a", password="b")
    i = SflowInterface(agent_ip="10.9.9.1", if_index=1, name="Gi1/0/1", speed_bps=10**9, role_auto="edge")
    db.add_all([sw, i])
    db.flush()
    row = Alert(kind="traffic", severity="critical", started_at=NOW - timedelta(minutes=30), hypothesis="muito tráfego", evidence={
        "sources": [{"ip": HOST, "name": None, "pct": 90.0}], "destinations": [], "samples": 5}, **kw)
    row.links = [AlertLink(interface=i, metric="in_bps", current=8e8, expected=1e8, peak=9e8, started_at=row.started_at, last_exceeded_at=NOW, last_data_at=NOW, ended_at=kw.get("ended_at"))]
    db.add(row)
    db.commit()
    return row, sw, i


@pytest.fixture
def box(db, monkeypatch):
    """A channel, the messages it got, and one step of the loop."""
    from app.crypto import encrypt_secret
    from app.notify import service
    from app.notify.channels import SendError

    class Box:
        sent, broken = [], False

        def channel(self, **kw):
            values = dict(name="c", kind="webhook", secret=encrypt_secret(json.dumps({"url": "https://x.example/hook"})), last_report="2026-11")
            row = NotificationChannel(**{**values, **kw})
            db.add(row)
            db.commit()
            return row.id

        def run(self, minutes=0):
            service.run_notifications(NOW + timedelta(minutes=minutes))
            db.expire_all()
            got, self.sent = self.sent, []
            return got

    b = Box()

    def fake(channel, s, message):
        if b.broken:
            raise SendError("O destino recusou a mensagem (HTTP 500)")
        b.sent.append(message)

    monkeypatch.setattr(service, "send", fake)
    monkeypatch.setattr(service, "log_event", lambda **kw: None)
    return b


def test_alerts_are_grouped_and_told_once(db, box):
    box.channel()
    attack(db)
    attack(db, subject="10.1.10.6")
    assert box.run() == []  # waits for company
    [m] = box.run(5)
    assert m.subject == "2 alertas" and len(m.events) == 2
    assert box.run(6) == [] and box.run(30) == []


def test_critical_goes_at_once_but_not_in_a_flood(db, box):
    box.channel()
    first = attack(db, "critical")
    [m] = box.run()
    assert "Crítico" in m.subject
    attack(db, "critical", "10.1.10.7")
    assert box.run(1) == []
    first.ended_at = NOW + timedelta(minutes=2)
    db.commit()
    [m] = box.run(6)
    assert m.subject == "1 alerta e 1 encerrado" and [e["event"] for e in m.events] == ["open", "closed"]


def test_warning_that_becomes_critical(db, box):
    box.channel()
    a = attack(db)
    assert box.run(0) == [] and len(box.run(5)) == 1
    a.severity = "critical"
    db.commit()
    [m] = box.run(11)
    assert m.lines[0].startswith("Passou a crítico")


def test_alert_that_comes_back(db, box):
    box.channel()
    a = attack(db, "critical")
    box.run()
    for minute, ended in ((10, NOW), (20, None), (30, NOW), (40, None)):
        a.ended_at = ended
        db.commit()
        box.run(minute)
        box.run(minute + 6)
    assert [e.event for e in db.query(NotificationEvent).order_by(NotificationEvent.id)] == ["open", "closed", "reopened", "closed", "reopened"]
    assert all(e.status == "sent" for e in db.query(NotificationEvent)) and box.run(60) == []


def test_addresses_only_leave_when_asked(db, box):
    box.channel(name="fora")
    attack(db, "critical")
    link_alert(db)
    [m] = box.run()
    assert HOST not in m.text + json.dumps(m.events) and "PC-01" not in m.text and "CORE" not in m.text
    db.query(NotificationChannel).delete()
    box.channel(include_details=True)
    [m] = box.run()
    assert HOST in m.text and "PC-01" in m.text and "Gi1/0/1 de CORE" in m.text


def test_filters_silences_and_old_alerts(db, box):
    old = attack(db, "critical", "10.1.10.1")
    box.channel(name="trafego", group="traffic", after_alert_id=old.id)
    box.channel(name="criticos", min_severity="critical", after_alert_id=old.id)
    attack(db)
    attack(db, "critical", "10.1.10.2", verdict="expected")
    muted = attack(db, "critical", "10.1.10.3")
    db.add(NotificationSilence(reason="teste", until=NOW + timedelta(hours=1), subject="10.1.10.3", created_by="a"))
    db.commit()
    assert box.run() == [] and box.run(10) == []
    muted.ended_at = NOW
    db.commit()
    assert box.run(20) == []  # no end for what was never told
    assert [e.status for e in db.query(NotificationEvent)] == ["silenced"]
    link_alert(db)
    assert len(box.run(21)) == 2


def test_quiet_hours_hold_only_the_ordinary(db, box):
    from app.notify.service import get_settings

    s = get_settings(db)
    s.quiet_start, s.quiet_end = "14:00", "16:00"  # 15:00 in São Paulo
    box.channel()
    attack(db)
    assert box.run() == [] and box.run(30) == []
    attack(db, "critical", "10.1.10.9")
    assert len(box.run(31)) == 1
    attack(db, subject="10.1.10.8")
    assert box.run(50) == [] and len(box.run(61)) == 1


def test_failure_waits_and_tries_again(db, box):
    box.channel()
    attack(db, "critical")
    box.broken = True
    box.run()
    row = db.query(NotificationChannel).one()
    assert (row.failures, row.last_error, row.next_try_at) == (1, "O destino recusou a mensagem (HTTP 500)", NOW + timedelta(minutes=2))
    box.broken = False
    assert box.run(1) == [] and len(box.run(2)) == 1
    assert db.query(NotificationChannel).one().last_error is None


def test_monthly_report_once(db, box):
    from app.crypto import encrypt_secret

    box.channel(kind="email", secret=encrypt_secret('{"to": ["a@b.c"]}'), send_report=True)
    assert box.run() == []
    turn = 17 * 24 * 60  # 1 January 15:00 local
    assert box.run(16 * 24 * 60 + 13 * 60) == []  # 04:00 local
    [m] = box.run(turn)
    assert m.attachment[0] == "relatorio-2026-12.pdf" and m.attachment[1].startswith(b"%PDF") and box.run(turn + 60) == []


def test_payloads_and_forbidden_destinations(monkeypatch):
    import hashlib
    import hmac
    from types import SimpleNamespace

    import httpx

    from app.notify import channels as c

    calls = []
    monkeypatch.setattr(httpx, "post", lambda url, **kw: calls.append(kw) or SimpleNamespace(status_code=302 if "redirect" in url else 200))
    m = c.Message("Título", ["<!channel> a & b"], "https://noc.example", [{"alert_id": 1}])
    c._post("slack", {"url": "https://10.1.1.1/a"}, m)
    c._post("teams", {"url": "https://10.1.1.1/a"}, m)
    c._post("webhook", {"url": "https://10.1.1.1/a", "key": "k"}, m)
    slack, teams, hook = (json.loads(k["content"]) for k in calls)
    assert "&lt;!channel&gt; a &amp; b" in slack["text"] and teams["attachments"][0]["content"]["actions"][0]["url"] == m.url and hook["events"] == m.events
    assert calls[2]["headers"]["X-Signature-SHA256"] == hmac.new(b"k", calls[2]["content"], hashlib.sha256).hexdigest()
    for url in ("http://127.0.0.1:8000/", "http://169.254.169.254/latest", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/", "https://10.1.1.1/redirect"):
        with pytest.raises(c.SendError):
            c._post("webhook", {"url": url}, m)
    assert len(calls) == 4  # only the redirect was tried


def test_timeline_of_a_link(db):
    from app.reports.incident import timeline

    a, sw, i = link_alert(db, ended_at=NOW)
    for n, size in enumerate((1, 9, 3)):
        db.add(InterfaceTraffic(interface_id=i.id, resolution=300, bucket=NOW - timedelta(minutes=30 - 5 * n), counter_seconds=300, in_bytes=size * 10**9, out_bytes=0, in_packets=1, out_packets=1,
                                errors=0, discards=0, max_in_bps=1, max_out_bps=1, est_in_bytes=0, est_out_bytes=0, check_bytes=0, check_samples=0, in_samples=0, out_samples=0))
    db.add(SyslogMessage(switch_id=sw.id, source_ip="10.9.9.1", severity=3, message="porta caiu", raw_message="x", received_at=NOW - timedelta(minutes=33)))
    a.verdict, a.judged_at, a.judged_by = "anomaly", NOW + timedelta(hours=1), "maria"
    db.commit()
    t = timeline(db, a, NOW)
    assert [s["kind"] for s in t["steps"]] == ["log", "start", "peak", "end", "verdict"]
    assert t["steps"][2]["at"] == NOW - timedelta(minutes=25) and "maria" in t["steps"][4]["text"]
    assert [(p["ip"], p["role"]) for p in t["involved"]] == [(HOST, "Origem")]


def test_timeline_of_an_attack(db):
    from app.reports.incident import timeline

    a = attack(db)
    for minute, packets in ((4, 100), (3, 5000), (2, 200)):
        db.add(FlowRecord(bucket=NOW - timedelta(minutes=minute), agent_ip="1.1.1.1", src_ip=HOST, dst_ip="10.1.30.20", bytes=1, packets=packets, samples=1, sampling_rate=1))
    db.commit()
    t = timeline(db, a, NOW)
    assert [s["kind"] for s in t["steps"]] == ["start", "peak"] and "5.000 pacotes" in t["steps"][1]["text"]
    assert [p["ip"] for p in t["involved"]] == [HOST, "10.1.30.20"]


def test_summary_counts_only_the_period(db):
    from app.reports.summary import build

    _, sw, _ = link_alert(db, ended_at=NOW)
    attack(db)
    attack(db, subject="10.1.10.6", verdict="expected")
    old = attack(db, subject="10.1.10.7", ended_at=NOW - timedelta(days=40))
    old.started_at = NOW - timedelta(days=41)
    for days, up in ((1, True), (2, False), (59, True)):
        db.add(SwitchMetric(switch_id=sw.id, recorded_at=NOW - timedelta(days=days), reachable=up, packet_loss_pct=0 if up else 100))
    db.commit()
    r = build(db, NOW - timedelta(days=30), NOW, NOW, 99)
    i = r["incidents"]
    assert (i["total"], i["critical"], i["open"], i["security_open"], i["previous_total"]) == (2, 1, 1, 1, 1)
    assert r["availability_pct"] == 50 and not r["comparable"]
    titles = [x["title"] for x in r["recommendations"]]
    assert "Verificar o switch CORE" in titles and "Investigar os indícios de ataque ainda abertos" in titles
    hidden = build(db, NOW - timedelta(days=30), NOW, NOW, 99, details=False)
    text = json.dumps(hidden["story"] + hidden["recommendations"] + [x["title"] + x["summary"] for x in hidden["incident_list"]])
    assert "CORE" not in text and HOST not in text and "PC-01" not in text


def test_old_month_uses_the_hourly_data(db):
    from app.reports.summary import build

    _, _, i = link_alert(db)
    start = NOW - timedelta(days=90)
    for hour in range(48):
        db.add(InterfaceTraffic(interface_id=i.id, resolution=3600, bucket=start + timedelta(hours=hour), counter_seconds=3600, in_bytes=9 * 10**9, out_bytes=0, in_packets=1, out_packets=1,
                                errors=0, discards=0, max_in_bps=3e7, max_out_bps=1, est_in_bytes=0, est_out_bytes=0, check_bytes=0, check_samples=0, in_samples=0, out_samples=0))
    db.commit()
    [link] = build(db, start, start + timedelta(days=28), NOW, 99)["links"]
    assert round(link["p95_pct"]) == 2 and link["projection"] is None
    assert build(db, start - timedelta(days=28), start, NOW, 99)["links"] == []


def test_pdf_with_odd_names(db):
    from app.reports.pdf import month_pdf

    link_alert(db)
    attack(db, subject="<b>&\u202e漢字")
    for details in (True, False):
        assert month_pdf(db, "2026-12", details, NOW).startswith(b"%PDF")
    assert month_pdf(db, "2026-02", True, NOW).startswith(b"%PDF")  # nothing in it


def test_routes(db, monkeypatch):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.routers import notifications, reports

    monkeypatch.setattr(notifications, "log_event", lambda **kw: None)
    monkeypatch.setattr(reports, "log_event", lambda **kw: None)
    app = FastAPI()
    app.include_router(notifications.router)
    app.include_router(reports.router)
    user = SimpleNamespace(role="admin", username="a")
    app.dependency_overrides = {get_db: lambda: db, get_current_user: lambda: user}
    api, base = TestClient(app), "/api/notifications"
    s = api.get(f"{base}/settings").json()
    s.pop("has_password")
    assert api.put(f"{base}/settings", json={**s, "smtp_host": "a.b", "smtp_password": "segredo"}).json()["has_password"]
    assert "segredo" not in api.get(f"{base}/settings").text
    assert api.put(f"{base}/settings", json={**s, "smtp_host": "evil.b"}).status_code == 422  # the password does not follow
    assert api.put(f"{base}/settings", json={**s, "smtp_host": "a.b", "quiet_start": "22:00"}).status_code == 422
    hook = {"name": "Slack", "kind": "slack", "url": "https://hooks.example/T0/SEGREDO"}
    c = api.post(f"{base}/channels", json=hook).json()
    assert c["target"] == "hooks.example" and "SEGREDO" not in json.dumps(c) and c["include_details"] is False
    assert api.put(f"{base}/channels/{c['id']}", json={"name": "Novo", "kind": "slack"}).json()["target"] == "hooks.example"
    for bad in ({"kind": "slack", "url": "http://a.b/x"}, {"kind": "webhook", "url": "file:///etc/passwd"}, {"kind": "email", "to": ["a@b.c\nBcc: x@y.z"]}, {"kind": "email"}):
        assert api.post(f"{base}/channels", json={"name": "x", **bad}).status_code == 422, bad
    assert len(api.post(f"{base}/silences", json={"reason": "x", "hours": 2, "kind": "traffic"}).json()) == 1
    assert api.get("/api/reports/summary").status_code == 200
    assert api.get("/api/reports/month.pdf?month=2026-11").headers["content-type"] == "application/pdf"
    assert api.get("/api/reports/month.pdf?month=2026-13").status_code == 422 and api.get("/api/reports/month.pdf?month=2099-01").status_code == 422
    assert api.get(f"/api/reports/incidents/{attack(db).id}").status_code == 200
    user.role = "analyst"
    for path in ("settings", "channels", "silences"):
        assert api.get(f"{base}/{path}").status_code == 403
    assert api.get("/api/reports/summary").status_code == 200
