"""Timeline of one alert: start, peak, who was involved, what was done, end."""

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.detection.anomaly import METRIC_LABEL, format_value
from app.flows.exporters import switches_by_agent
from app.models import Alert, AlertLink, FlowRecord, InterfaceTraffic, NotificationChannel, NotificationEvent, SyslogMessage
from app.wifi import ALERT_KINDS as WIFI_KINDS

BEFORE = timedelta(minutes=10)
MAX_LOGS = 8
EVENTS = {"open": "Aviso enviado", "critical": "Aviso de que passou a crítico", "closed": "Aviso de encerramento", "reopened": "Aviso de que voltou"}


def _link_peak(db: Session, k: AlertLink, end: datetime) -> Optional[datetime]:
    t = InterfaceTraffic
    side, unit = k.metric.split("_")
    volume = getattr(t, f"{side}_bytes" if unit == "bps" else f"{side}_packets")
    for size in (300, 60):
        row = (
            db.query(t.bucket).filter(t.interface_id == k.interface_id, t.resolution == size, t.bucket >= k.started_at, t.bucket <= (k.ended_at or end), t.counter_seconds > 0)
            .order_by((volume / t.counter_seconds).desc()).first()
        )
        if row:
            return row[0]
    return None


def _host_peak(db: Session, ip: str, start: datetime, end: datetime) -> Optional[tuple[datetime, int]]:
    f = FlowRecord
    packets = func.sum(f.packets)
    return (
        db.query(f.bucket, packets).filter(f.bucket >= start, f.bucket <= end, f.counted.is_(True), or_(f.src_ip == ip, f.dst_ip == ip))
        .group_by(f.bucket).order_by(packets.desc(), f.bucket).first()
    )


def _involved(alert: Alert) -> list[dict]:
    e = alert.evidence
    if alert.kind == "traffic":
        rows = [(h, "Origem") for h in e.get("sources", [])[:5]] + [(h, "Destino") for h in e.get("destinations", [])[:5]]
        return [{"ip": h["ip"], "name": h.get("name"), "role": role, "text": f"{h['pct']:.0f}% do tráfego"} for h, role in rows]
    if alert.kind in WIFI_KINDS:
        return [{"ip": e.get("ip") or alert.subject, "name": e.get("subject_name"), "role": "AP", "text": alert.subject}]
    out = [{"ip": alert.subject, "name": e.get("subject_name"), "role": "Principal", "text": ""}]
    for group in e.get("lists", []):
        out += [{"ip": r["ip"], "name": r.get("name"), "role": group["title"], "text": r.get("text", "")} for r in group["rows"][:5] if r.get("ip")]
    return out


def timeline(db: Session, alert: Alert, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    end = alert.ended_at or now
    steps: list[dict] = []

    def add(at: datetime, kind: str, title: str, text: str = "") -> None:
        steps.append({"at": at, "kind": kind, "title": title, "text": text})

    switches = switches_by_agent(db)
    if alert.kind == "traffic":
        for n, k in enumerate(alert.links):
            name = f"{k.interface.name or f'Interface {k.interface.if_index}'} de {getattr(switches.get(k.interface.agent_ip), 'name', k.interface.agent_ip)}"
            add(k.started_at, "start" if n == 0 else "spread", "Tráfego acima do normal" if n == 0 else "Outro link afetado", f"{name}, {METRIC_LABEL[k.metric]}, normal {format_value(k.expected, k.metric)}")
            at = _link_peak(db, k, end)
            if at:
                add(at, "peak", "Pico", f"{name}: {format_value(k.peak, k.metric)}")
            if k.ended_at and len(alert.links) > 1:
                add(k.ended_at, "info", "Link normalizado", name)
        ids = [switches[k.interface.agent_ip].id for k in alert.links if k.interface.agent_ip in switches]
        m = SyslogMessage
        logs = db.query(m).filter(m.switch_id.in_(ids), m.severity <= 3, m.received_at >= alert.started_at - BEFORE, m.received_at <= end).order_by(m.received_at).limit(MAX_LOGS)
        for log in logs:
            add(log.received_at, "log", f"Syslog de {log.switch.name}", log.message[:300])
    else:
        wifi = alert.kind in WIFI_KINDS
        add(alert.started_at, "start", "AP parou de responder" if wifi else "Primeiro sinal", alert.hypothesis)
        peak = None if wifi else _host_peak(db, alert.subject, alert.started_at, end)
        if peak:
            add(peak[0], "peak", "Minuto mais ativo", f"Cerca de {int(peak[1]):,} pacotes de ou para {alert.subject}".replace(",", "."))
    sent = db.query(NotificationEvent, NotificationChannel.name).join(NotificationChannel).filter(NotificationEvent.alert_id == alert.id, NotificationEvent.status != "pending")
    for e, name in sent:
        if e.status == "sent":
            add(e.sent_at, "notice", EVENTS[e.event], name)
        else:
            add(e.created_at, "notice", "Aviso silenciado" if e.status == "silenced" else "Aviso não entregue", name)
    if alert.judged_at and alert.verdict:
        traffic = alert.kind == "traffic"
        label = {"anomaly": "anomalia" if traffic else "ataque confirmado", "expected": "esperado" if traffic else "falso positivo"}[alert.verdict]
        add(alert.judged_at, "verdict", f"Marcado como {label}", f"Por {alert.judged_by}" if alert.judged_by else "")
    if alert.ended_at:
        add(alert.ended_at, "end", "Encerrado", "O tráfego voltou ao normal." if alert.kind == "traffic" else "O AP voltou a responder ou foi removido do controlador." if alert.kind in WIFI_KINDS else "O comportamento não foi mais visto.")
    order = {"start": 0, "end": 2}
    steps.sort(key=lambda s: (s["at"], order.get(s["kind"], 1)))
    return {"id": alert.id, "started_at": alert.started_at, "ended_at": alert.ended_at, "steps": steps, "involved": _involved(alert)}
