import ipaddress
from datetime import datetime, timedelta
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.firewall.adapters import ADAPTERS
from app.firewall.collector import get_settings
from app.firewall.correlate import clock_status, server_clock_synced
from app.flows.names import AppNames
from app.models import Firewall, FirewallLog, User

router = APIRouter(prefix="/api/firewalls", tags=["firewalls"])

SILENT_AFTER = timedelta(minutes=10)


def _address(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        raise ValueError("endereço IP inválido")


class FirewallIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    timezone: str = Field(max_length=64)
    authorized: bool

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError("fuso horário desconhecido")
        return v


class NewFirewallIn(FirewallIn):
    source_ip: str
    vendor: Literal["sonicwall", "fortigate"]
    _ip = field_validator("source_ip")(_address)


class SettingsIn(BaseModel):
    tolerance_seconds: int = Field(ge=0, le=3600)
    max_clock_skew_seconds: int = Field(ge=1, le=3600)


def _out(row: Firewall, max_skew: int, now: datetime) -> dict:
    if row.authorized is None:
        status = "pending"
    elif not row.authorized:
        status = "blocked"
    elif row.last_log_at is None:
        status = "no-traffic" if row.last_seen else "waiting"
    else:
        status = "ok" if row.last_log_at > now - SILENT_AFTER else "silent"
    return {
        "id": row.id,
        "name": row.name,
        "source_ip": row.source_ip,
        "vendor": row.vendor,
        "vendor_label": ADAPTERS[row.vendor].label,
        "serial": row.serial,
        "timezone": row.timezone,
        "authorized": row.authorized,
        "status": status,
        "last_seen": row.last_seen,
        "last_log_at": row.last_log_at,
        "clock_offset": row.clock_offset,
        "clock": clock_status(row.clock_offset, max_skew),
    }


def _overview(db: Session) -> dict:
    s = get_settings(db)
    now = datetime.utcnow()
    return {
        "firewalls": [_out(f, s.max_clock_skew_seconds, now) for f in db.query(Firewall).order_by(Firewall.name, Firewall.id)],
        "settings": {"tolerance_seconds": s.tolerance_seconds, "max_clock_skew_seconds": s.max_clock_skew_seconds},
        "server_clock_synced": server_clock_synced(),
    }


def _get(db: Session, firewall_id: int) -> Firewall:
    row = db.get(Firewall, firewall_id)
    if row is None:
        raise HTTPException(404, "Firewall não encontrado")
    return row


@router.get("")
def list_firewalls(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _overview(db)


@router.post("")
def add_firewall(payload: NewFirewallIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if db.query(Firewall).filter(Firewall.source_ip == payload.source_ip).first():
        raise HTTPException(409, "Já existe um firewall com este IP")
    db.add(Firewall(**payload.model_dump()))
    db.commit()
    return _overview(db)


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return _overview(db)


@router.put("/{firewall_id}")
def update_firewall(firewall_id: int, payload: FirewallIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, firewall_id)
    if row.timezone != payload.timezone:
        row.clock_offset = None  # measured again with the new one
    if payload.authorized and not row.authorized:
        row.last_seen = None  # what came before was not read
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return _overview(db)


@router.delete("/{firewall_id}")
def remove_firewall(firewall_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, firewall_id)
    db.query(FirewallLog).filter(FirewallLog.firewall_id == firewall_id).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return _overview(db)


@router.get("/logs")
def list_logs(
    ip: Optional[str] = None,
    action: Optional[Literal["allowed", "blocked", "detected"]] = None,
    hours: int = Query(24, ge=1, le=720),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(FirewallLog, Firewall.name).join(Firewall).filter(FirewallLog.bucket >= datetime.utcnow() - timedelta(hours=hours))
    if ip:
        try:
            ip = _address(ip)
        except ValueError as e:
            raise HTTPException(422, f"{ip}: {e}")
        q = q.filter(or_(FirewallLog.src_ip == ip, FirewallLog.dst_ip == ip, FirewallLog.nat_src_ip == ip, FirewallLog.nat_dst_ip == ip))
    if action:
        q = q.filter(FirewallLog.action == action)
    apps = AppNames(db)
    return [
        {
            "id": r.id,
            "firewall": name,
            "last_at": r.last_at,
            "src_ip": r.src_ip,
            "dst_ip": r.dst_ip,
            "nat_src_ip": r.nat_src_ip,
            "nat_dst_ip": r.nat_dst_ip,
            "service": apps.label(r.protocol, r.dst_port) if r.protocol else None,
            "action": r.action,
            "rule": r.rule,
            "user": r.user,
            "app": r.app,
            "records": r.records,
        }
        for r, name in q.order_by(FirewallLog.bucket.desc(), FirewallLog.id.desc()).limit(limit)
    ]
