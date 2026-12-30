"""Turns alerts into grouped messages, once per channel."""

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.applog import log_event
from app.database import SessionLocal
from app.detection.anomaly import alert_out
from app.detection.baseline import get_settings as detection_settings
from app.flows.exporters import switches_by_agent
from app.models import Alert, NotificationChannel, NotificationEvent, NotificationSettings, NotificationSilence, Switch
from app.notify.channels import Message, SendError, send
from app.reports.pdf import month_pdf
from app.wifi import ALERT_KINDS as WIFI_KINDS

logger = logging.getLogger(__name__)

RECENT = timedelta(days=2)  # closed alerts older than this say nothing new
GIVE_UP = timedelta(hours=24)
MAX_LINES = 15
REPORT_HOUR = 7  # local time on the first day of the month
SEVERITY = {"critical": "Crítico", "warning": "Atenção"}


def get_settings(db: Session) -> NotificationSettings:
    row = db.get(NotificationSettings, 1)
    if row is None:
        row = NotificationSettings(id=1)
        db.add(row)
        db.commit()
    return row


def zone_of(db: Session) -> ZoneInfo:
    return ZoneInfo(detection_settings(db).timezone)


def last_alert_id(db: Session) -> int:
    return db.query(func.max(Alert.id)).scalar() or 0


def previous_month(day: date) -> str:
    return f"{day.replace(day=1) - timedelta(days=1):%Y-%m}"


def _switch_ids(alert: Alert, switches: dict[str, Switch]) -> set[int]:
    ids = {switches[k.interface.agent_ip].id for k in alert.links if k.interface.agent_ip in switches}
    return ids | {alert.evidence["switch_id"]} if alert.evidence.get("switch_id") else ids


def _silenced(alert: Alert, silences: list[NotificationSilence], switches: dict[str, Switch]) -> bool:
    return any(
        (s.kind is None or s.kind == alert.kind) and (s.subject is None or s.subject == alert.subject)
        and (s.switch_id is None or s.switch_id in _switch_ids(alert, switches))
        for s in silences
    )


def _wants(channel: NotificationChannel, alert: Alert) -> bool:
    if channel.min_severity == "critical" and alert.severity != "critical":
        return False
    subject = "traffic" if alert.kind == "traffic" else "wifi" if alert.kind in WIFI_KINDS else "security"
    return channel.group in ("all", subject)


def collect(db: Session, now: datetime) -> None:
    """Record what each channel has to tell."""
    silences = db.query(NotificationSilence).filter(NotificationSilence.until > now).all()
    switches = switches_by_agent(db)
    alerts = db.query(Alert).filter(or_(Alert.links.any(), Alert.kind != "traffic"), or_(Alert.ended_at.is_(None), Alert.ended_at > now - RECENT)).order_by(Alert.id).all()
    ids = [a.id for a in alerts]
    for channel in db.query(NotificationChannel).filter(NotificationChannel.enabled.is_(True)):
        told: dict[int, list[NotificationEvent]] = {}
        for e in db.query(NotificationEvent).filter(NotificationEvent.channel_id == channel.id, NotificationEvent.alert_id.in_(ids)).order_by(NotificationEvent.id):
            told.setdefault(e.alert_id, []).append(e)
        for alert in alerts:
            if alert.id <= channel.after_alert_id:
                continue
            mine = told.get(alert.id, [])
            event = None
            if not mine:
                if _wants(channel, alert) and alert.verdict != "expected":
                    event = "open"
            elif alert.ended_at:
                if channel.send_closed and mine[-1].event != "closed" and any(e.status != "silenced" for e in mine):
                    event = "closed"
            elif mine[-1].event == "closed":
                if alert.verdict != "expected":
                    event = "reopened"
            elif alert.severity == "critical" and all(e.severity != "critical" for e in mine):
                event = "critical"
            if event:
                quiet = event != "closed" and _silenced(alert, silences, switches)
                db.add(NotificationEvent(channel_id=channel.id, alert_id=alert.id, event=event, severity=alert.severity, created_at=now, status="silenced" if quiet else "pending"))
    db.commit()


def _quiet(s: NotificationSettings, now: datetime, zone: ZoneInfo) -> bool:
    if not s.quiet_start or not s.quiet_end:
        return False
    clock = f"{now.replace(tzinfo=timezone.utc).astimezone(zone):%H:%M}"
    if s.quiet_start <= s.quiet_end:
        return s.quiet_start <= clock < s.quiet_end
    return clock >= s.quiet_start or clock < s.quiet_end


def _title(alert: dict, details: bool) -> str:
    if alert["kind"] != "traffic":
        name = alert["title"] or "Indício de ataque"
        who = f"{alert['subject_name']} ({alert['subject']})" if alert["subject_name"] else alert["subject"]
        return f"{name}: {who}" if details else name
    if not details or not alert["links"]:
        return "Tráfego acima do normal"
    k = alert["links"][0]
    return f"Tráfego acima do normal em {k['name']} de {k['switch_name']}"


def compose(db: Session, channel: NotificationChannel, events: list[NotificationEvent], s: NotificationSettings, zone: ZoneInfo) -> Message:
    switches = switches_by_agent(db)
    latest = {e.alert_id: e.event for e in events}  # in order, so the last one wins
    alerts = {a.id: a for a in db.query(Alert).filter(Alert.id.in_(latest))}

    def clock(moment: datetime) -> str:
        return f"{moment.replace(tzinfo=timezone.utc).astimezone(zone):%d/%m %H:%M}"

    items = []
    for alert_id, event in latest.items():
        if alert_id not in alerts:
            continue
        a = alert_out(alerts[alert_id], switches)
        closed = event == "closed"
        title = _title(a, channel.include_details)
        span = f"de {clock(a['started_at'])} a {clock(a['ended_at'])}" if closed and a["ended_at"] else f"desde {clock(a['started_at'])}"
        state = "Encerrado" if closed else "Passou a crítico" if event == "critical" else "Voltou" if event == "reopened" else SEVERITY[a["severity"]]
        items.append({
            "line": f"{state}: {title}, {span}.", "why": a["hypothesis"] if channel.include_details and not closed else "", "closed": closed,
            "critical": a["severity"] == "critical" and not closed,
            "data": {"alert_id": alert_id, "event": event, "severity": a["severity"], "kind": a["kind"], "title": title, "started_at": f"{a['started_at']:%Y-%m-%dT%H:%M:%SZ}",
                     "ended_at": f"{a['ended_at']:%Y-%m-%dT%H:%M:%SZ}" if a["ended_at"] else None},
        })
    items.sort(key=lambda i: (i["closed"], not i["critical"]))
    opened, closed = sum(not i["closed"] for i in items), sum(i["closed"] for i in items)
    parts = [f"{opened} {'alerta' if opened == 1 else 'alertas'}"] * bool(opened) + [f"{closed} {'encerrado' if closed == 1 else 'encerrados'}"] * bool(closed)
    subject = items[0]["line"].rsplit(", ", 1)[0] if len(items) == 1 else " e ".join(parts)
    prefix = f"[{s.client_name}] " if s.client_name else ""
    lines = [text for i in items[:MAX_LINES] for text in (i["line"], i["why"]) if text]
    if len(items) > MAX_LINES:
        lines.append(f"Mais {len(items) - MAX_LINES} na tela Alertas.")
    if not channel.include_details and opened:
        lines.append("Os envolvidos aparecem na tela Alertas.")
    return Message(prefix + subject, lines, s.app_url or None, [i["data"] for i in items])


def _deliver(db: Session, channel: NotificationChannel, s: NotificationSettings, message: Message, now: datetime) -> bool:
    error = None
    channel_id, name = channel.id, channel.name
    db.expunge(channel)
    db.expunge(s)
    db.commit()  # no transaction open while waiting for the network
    try:
        send(channel, s, message)
    except SendError as exc:
        error = str(exc)
    except Exception as exc:
        logger.exception("Notification failed")
        error = f"Erro inesperado ({type(exc).__name__})"
    row = db.get(NotificationChannel, channel_id)
    if row is None:
        return error is None
    if error:
        if not row.failures:
            log_event(level="error", source="notifications", message=f"Falha ao notificar por {name}: {error}")
        row.failures += 1
        row.last_error, row.next_try_at = error, now + timedelta(minutes=min(2 ** min(row.failures, 6), 60))
    else:
        row.failures, row.last_error, row.next_try_at, row.last_sent_at = 0, None, None, now
    db.commit()
    return error is None


def dispatch(db: Session, now: datetime) -> None:
    zone = zone_of(db)
    db.query(NotificationEvent).filter(NotificationEvent.status == "pending", NotificationEvent.created_at < now - GIVE_UP).update({"status": "failed"})
    db.commit()
    for (channel_id,) in db.query(NotificationChannel.id).filter(NotificationChannel.enabled.is_(True)).all():
        channel, s = db.get(NotificationChannel, channel_id), get_settings(db)
        if channel is None or channel.next_try_at and channel.next_try_at > now:
            continue
        pending = db.query(NotificationEvent).filter_by(channel_id=channel_id, status="pending").order_by(NotificationEvent.id).all()
        urgent = any(e.severity == "critical" and e.event != "closed" for e in pending)
        if not pending or not urgent and _quiet(s, now, zone):
            continue
        group = timedelta(minutes=s.group_minutes)
        rested = channel.last_sent_at is None or now - channel.last_sent_at >= group
        if not (urgent and rested) and now - pending[0].created_at < group:
            continue
        message, ids = compose(db, channel, pending, s, zone), [e.id for e in pending]
        if _deliver(db, channel, s, message, now):
            db.query(NotificationEvent).filter(NotificationEvent.id.in_(ids)).update({"status": "sent", "sent_at": now})
            db.commit()


def send_reports(db: Session, now: datetime) -> None:
    """The report of the month that ended, to the e-mail channels that want it."""
    local = now.replace(tzinfo=timezone.utc).astimezone(zone_of(db))
    if local.day == 1 and local.hour < REPORT_HOUR:
        return
    month = previous_month(local.date())
    wanted = db.query(NotificationChannel).filter(NotificationChannel.enabled.is_(True), NotificationChannel.kind == "email", NotificationChannel.send_report.is_(True))
    for channel_id, details in wanted.filter(NotificationChannel.last_report < month).with_entities(NotificationChannel.id, NotificationChannel.include_details).all():
        channel, s = db.get(NotificationChannel, channel_id), get_settings(db)
        if channel.next_try_at and channel.next_try_at > now:
            continue
        prefix = f"[{s.client_name}] " if s.client_name else ""
        label = f"{month[5:]}/{month[:4]}"
        message = Message(f"{prefix}Relatório da rede de {label}", [f"Segue o relatório da rede de {label}."], None, attachment=(f"relatorio-{month}.pdf", month_pdf(db, month, details, now)))
        if _deliver(db, channel, s, message, now):
            db.query(NotificationChannel).filter_by(id=channel_id).update({"last_report": month})
            db.commit()


def run_notifications(now: Optional[datetime] = None) -> None:
    db = SessionLocal()
    try:
        moment = now or datetime.utcnow()
        collect(db, moment)
        dispatch(db, moment)
        send_reports(db, moment)
    finally:
        db.close()
