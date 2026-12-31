import json
import re
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import require_admin
from app.crypto import encrypt_secret
from app.database import get_db
from app.detection.security import RULES
from app.models import NotificationChannel, NotificationEvent, NotificationSilence, Switch, User
from app.notify.channels import Message, SendError, config, send, target
from app.notify.service import get_settings, last_alert_id, previous_month, zone_of
from app.wifi import ALERT_KINDS as WIFI_KINDS

# Destinations and addresses are for administrators only.
router = APIRouter(prefix="/api/notifications", tags=["notifications"], dependencies=[Depends(require_admin)])

_MAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+")


def _url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError("endereço inválido")
    return value


class SettingsIn(BaseModel):
    client_name: str = Field(max_length=120)
    app_url: str = Field(max_length=300)
    availability_goal: float = Field(ge=50, le=100)
    group_minutes: int = Field(ge=0, le=240)
    quiet_start: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_end: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    smtp_host: str = Field(max_length=255, pattern=r"^[A-Za-z0-9.:_-]*$")
    smtp_port: int = Field(ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl", "none"]
    smtp_user: str = Field(max_length=255)
    smtp_password: Optional[str] = Field(default=None, max_length=255)  # None keeps the current one
    smtp_from: str = Field(max_length=255)

    @field_validator("app_url")
    @classmethod
    def _app_url(cls, v: str) -> str:
        return _url(v) if v else v

    @field_validator("smtp_from")
    @classmethod
    def _from(cls, v: str) -> str:
        if v and not _MAIL.fullmatch(v):
            raise ValueError("e-mail do remetente inválido")
        return v


class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["email", "teams", "slack", "webhook"]
    to: Optional[list[str]] = Field(default=None, max_length=30)
    url: Optional[str] = Field(default=None, max_length=2000)  # empty keeps the current one
    key: Optional[str] = Field(default=None, max_length=200)
    enabled: bool = True
    group: Literal["all", "traffic", "security", "wifi"] = "all"
    min_severity: Literal["warning", "critical"] = "warning"
    include_details: bool = False
    send_closed: bool = True
    send_report: bool = False

    @field_validator("to")
    @classmethod
    def _to(cls, v):
        for address in v or []:
            if not _MAIL.fullmatch(address):
                raise ValueError(f"e-mail inválido: {address}")
        return v

    @field_validator("url")
    @classmethod
    def _address(cls, v):
        return _url(v) if v else None


class SilenceIn(BaseModel):
    reason: str = Field(min_length=1, max_length=120)
    hours: float = Field(gt=0, le=24 * 90)
    kind: Optional[str] = None
    subject: Optional[str] = Field(default=None, max_length=45)
    switch_id: Optional[int] = None

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v and v != "traffic" and v not in RULES and v not in WIFI_KINDS:
            raise ValueError("tipo de alerta desconhecido")
        return v or None

    @field_validator("subject")
    @classmethod
    def _subject(cls, v):
        return (v or "").strip() or None


def _get(db: Session, model, row_id: int):
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(404, "Registro não encontrado")
    return row


def _settings_out(db: Session) -> dict:
    row = get_settings(db)
    return {f: getattr(row, f) for f in SettingsIn.model_fields if f != "smtp_password"} | {"has_password": bool(row.smtp_password)}


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)):
    return _settings_out(db)


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = get_settings(db)
    values = payload.model_dump()
    if bool(values["quiet_start"]) != bool(values["quiet_end"]):
        raise HTTPException(422, "Informe o início e o fim do horário de silêncio")
    password = values.pop("smtp_password")
    if password is not None:
        row.smtp_password = encrypt_secret(password) if password else ""
    elif row.smtp_password and row.smtp_host != values["smtp_host"]:
        # The password belongs to the old server.
        raise HTTPException(422, "Informe a senha de novo ao trocar o servidor de e-mail")
    for field, value in values.items():
        setattr(row, field, value)
    db.commit()
    log_event(level="info", source="audit", message=f"{user.username} alterou os ajustes de notificação.")
    return _settings_out(db)


def _channel_out(c: NotificationChannel) -> dict:
    fields = ("id", "name", "kind", "enabled", "group", "min_severity", "include_details", "send_closed", "send_report", "last_sent_at", "last_error")
    return {f: getattr(c, f) for f in fields} | {"target": target(c), "signed": bool(config(c).get("key"))}


@router.get("/channels")
def list_channels(db: Session = Depends(get_db)):
    return [_channel_out(c) for c in db.query(NotificationChannel).order_by(NotificationChannel.name)]


def _save(db: Session, row: NotificationChannel, p: ChannelIn, user: User) -> dict:
    old = config(row) if row.id and row.kind == p.kind else {}
    if p.kind == "email":
        secret = {"to": p.to or old.get("to")}
        if not secret["to"]:
            raise HTTPException(422, "Informe pelo menos um e-mail")
    else:
        # The key goes with its address and is never sent to another one.
        secret = {"url": p.url, "key": p.key} if p.url else {"url": old.get("url"), "key": p.key if p.key is not None else old.get("key")}
        if not secret["url"]:
            raise HTTPException(422, "Informe o endereço do webhook")
        if p.kind != "webhook" and not secret["url"].startswith("https://"):
            raise HTTPException(422, "Teams e Slack usam endereços https")
        if p.kind != "webhook":
            secret["key"] = None
    if p.enabled and not (row.id and row.enabled):
        row.after_alert_id = last_alert_id(db)
        db.query(NotificationEvent).filter_by(channel_id=row.id, status="pending").delete()
    if p.send_report and not (row.id and row.send_report):
        row.last_report = previous_month(datetime.now(zone_of(db)).date())
    for field in ("name", "kind", "enabled", "group", "min_severity", "include_details", "send_closed"):
        setattr(row, field, getattr(p, field))
    row.send_report = p.send_report and p.kind == "email"
    row.secret = encrypt_secret(json.dumps(secret))
    row.failures, row.last_error, row.next_try_at = 0, None, None
    db.add(row)
    db.commit()
    log_event(level="info", source="audit", message=f"{user.username} salvou o canal de notificação {row.name} ({row.kind}, {'com' if row.include_details else 'sem'} endereços e nomes).")
    return _channel_out(row)


@router.post("/channels", status_code=201)
def add_channel(payload: ChannelIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return _save(db, NotificationChannel(), payload, user)


@router.put("/channels/{channel_id}")
def update_channel(channel_id: int, payload: ChannelIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return _save(db, _get(db, NotificationChannel, channel_id), payload, user)


@router.delete("/channels/{channel_id}", status_code=204)
def remove_channel(channel_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, NotificationChannel, channel_id)
    name = row.name
    db.delete(row)
    db.commit()
    log_event(level="info", source="audit", message=f"{user.username} removeu o canal de notificação {name}.")


@router.post("/channels/{channel_id}/test", status_code=204)
def test_channel(channel_id: int, db: Session = Depends(get_db)):
    channel, s = _get(db, NotificationChannel, channel_id), get_settings(db)
    prefix = f"[{s.client_name}] " if s.client_name else ""
    try:
        send(channel, s, Message(f"{prefix}Teste do DCTools - Overview", ["Este canal está pronto para receber alertas."], s.app_url or None))
    except SendError as exc:
        raise HTTPException(502, str(exc))


@router.get("/silences")
def list_silences(db: Session = Depends(get_db)):
    names = dict(db.query(Switch.id, Switch.name))
    return [
        {"id": s.id, "reason": s.reason, "until": s.until, "kind": s.kind, "subject": s.subject, "switch_name": names.get(s.switch_id), "created_by": s.created_by}
        for s in db.query(NotificationSilence).filter(NotificationSilence.until > datetime.utcnow()).order_by(NotificationSilence.until)
    ]


@router.post("/silences", status_code=201)
def add_silence(payload: SilenceIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if payload.switch_id is not None:
        _get(db, Switch, payload.switch_id)
    until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=payload.hours)
    db.add(NotificationSilence(until=until, created_by=user.username, **payload.model_dump(exclude={"hours"})))
    db.commit()
    log_event(level="info", source="audit", message=f"{user.username} silenciou notificações: {payload.reason}.")
    return list_silences(db)


@router.delete("/silences/{silence_id}", status_code=204)
def remove_silence(silence_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, NotificationSilence, silence_id))
    db.commit()


@router.get("/kinds")
def alert_kinds():
    return [{"value": "traffic", "label": "Tráfego acima do normal"}] + [{"value": r.kind, "label": r.title} for r in RULES.values()] + [{"value": k, "label": v} for k, v in WIFI_KINDS.items()]
