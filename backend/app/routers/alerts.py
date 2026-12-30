import ipaddress
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.automation import get_settings as get_automation
from app.database import get_db
from app.detection.anomaly import alert_out
from app.detection.baseline import get_settings, learning_status
from app.detection.security import RULES, security_rules
from app.firewall.correlate import firewall_view
from app.flows.exporters import switches_by_agent
from app.models import AdminPair, Alert, CalendarException, SecurityException, Switch, User
from app.wifi import ALERT_KINDS as WIFI_KINDS

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


class VerdictIn(BaseModel):
    verdict: Optional[Literal["anomaly", "expected"]]


class SettingsIn(BaseModel):
    enabled: bool
    timezone: str = Field(max_length=64)
    learning_days: int = Field(ge=7, le=84)
    deviations: float = Field(ge=2, le=20)
    mad_floor_pct: float = Field(ge=1, le=100)
    open_windows: int = Field(ge=1, le=24)
    close_windows: int = Field(ge=1, le=24)
    min_excess_mbps: float = Field(ge=0, le=100_000)
    min_excess_pps: int = Field(ge=0, le=100_000_000)
    critical_usage_pct: float = Field(ge=10, le=100)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError("fuso horário desconhecido")
        return v


class CalendarIn(BaseModel):
    kind: Literal["holiday", "maintenance"]
    name: str = Field(min_length=1, max_length=120)
    starts_at: datetime
    ends_at: datetime
    switch_id: Optional[int] = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v

    @model_validator(mode="after")
    def _order(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("o fim precisa ser depois do início")
        return self


def _switches(db: Session) -> dict:
    return switches_by_agent(db)


def _settings_out(db: Session) -> dict:
    row = get_settings(db)
    return {field: getattr(row, field) for field in SettingsIn.model_fields}


def _learn_again(db: Session) -> None:
    get_settings(db).baseline_at = None


@router.get("")
def list_alerts(
    status: Literal["open", "closed"] = "open",
    group: Optional[Literal["traffic", "security", "wifi"]] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Alert).filter(or_(Alert.links.any(), Alert.kind != "traffic"))
    if group:
        q = q.filter({"traffic": Alert.kind == "traffic", "wifi": Alert.kind.in_(WIFI_KINDS), "security": Alert.kind.notin_(["traffic", *WIFI_KINDS])}[group])
    is_open = Alert.ended_at.is_(None)
    rows = q.filter(is_open if status == "open" else ~is_open).order_by(Alert.started_at.desc()).limit(limit)
    switches = _switches(db)
    return {
        "alerts": [alert_out(a, switches, detail=True) for a in rows],
        "open_count": q.filter(is_open).with_entities(func.count()).scalar(),
        "learning": learning_status(db, datetime.utcnow()),
        "enabled": get_settings(db).enabled,
    }


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _settings_out(db)


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    kept = get_automation(db).flow_5m_retention_days
    if kept and kept <= payload.learning_days:
        raise HTTPException(status_code=400, detail=f"O aprendizado precisa ser menor que a retenção do tráfego a cada 5 minutos ({kept} dias)")
    row = get_settings(db)
    if (row.timezone, row.learning_days) != (payload.timezone, payload.learning_days):
        _learn_again(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return _settings_out(db)


def _calendar_out(c: CalendarException) -> dict:
    return {f: getattr(c, f) for f in ("id", "kind", "name", "starts_at", "ends_at", "switch_id")}


@router.get("/calendar")
def list_calendar(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [_calendar_out(c) for c in db.query(CalendarException).order_by(CalendarException.starts_at.desc())]


@router.post("/calendar", status_code=201)
def create_calendar(payload: CalendarIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if payload.switch_id is not None and db.get(Switch, payload.switch_id) is None:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    row = CalendarException(**payload.model_dump())
    db.add(row)
    _learn_again(db)
    db.commit()
    return _calendar_out(row)


@router.delete("/calendar/{row_id}", status_code=204)
def delete_calendar(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.get(CalendarException, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Registro não encontrado")
    db.delete(row)
    _learn_again(db)
    db.commit()


class RuleIn(BaseModel):
    enabled: bool
    severity: Literal["warning", "critical"]
    window_minutes: int = Field(ge=1, le=1440)
    params: dict[str, Any]


class ExceptionIn(BaseModel):
    cidr: str = Field(max_length=50)
    name: str = Field(min_length=1, max_length=120)
    rules: list[str] = []

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, v: str) -> str:
        return _network(v)

    @field_validator("rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        if set(v) - set(RULES):
            raise ValueError("regra desconhecida")
        return sorted(set(v))


def _network(value: Any) -> str:
    try:
        return str(ipaddress.ip_network(str(value).strip(), strict=False))
    except ValueError:
        raise ValueError(f"endereço inválido: {value}")


def _param(p, value: Any) -> Any:
    try:
        if p.kind == "networks":
            return [_network(v) for v in value]
        if p.kind == "ports":
            ports = sorted({int(v) for v in value})
            if any(not 1 <= v <= 65535 for v in ports):
                raise ValueError("porta fora de 1 a 65535")
            return ports
        number = type(p.default)(value) if float(value) == int(float(value)) else float(value)
        if not p.min <= number <= p.max:
            raise ValueError(f"use um valor entre {p.min:g} e {p.max:g}")
        return number
    except (TypeError, ValueError, OverflowError) as e:
        reason = str(e) if isinstance(e, ValueError) and "literal" not in str(e) and "convert" not in str(e) else "valor inválido"
        raise HTTPException(status_code=400, detail=f"{p.label}: {reason}")


def _rule_out(row) -> dict:
    r = RULES[row.kind]
    return {
        "kind": row.kind,
        "title": r.title,
        "about": r.about,
        "enabled": row.enabled,
        "severity": row.severity,
        "window_minutes": row.window_minutes,
        "status": row.state.get("status"),
        "ready_at": row.state.get("ready_at"),
        "fields": [
            {"key": p.key, "label": p.label, "hint": p.hint, "kind": p.kind, "min": p.min, "max": p.max, "value": row.params.get(p.key, p.default)}
            for p in r.params
        ],
    }


@router.get("/rules")
def list_rules(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [_rule_out(r) for r in security_rules(db).values()]


@router.put("/rules/{kind}")
def update_rule(kind: str, payload: RuleIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = security_rules(db).get(kind)
    if row is None:
        raise HTTPException(status_code=404, detail="Regra não encontrada")
    row.params = {p.key: _param(p, payload.params.get(p.key, row.params.get(p.key, p.default))) for p in RULES[kind].params}
    row.state = {**row.state, "status": None}  # until the next run
    if row.enabled and not payload.enabled:
        # What it learned gets old while it is off.
        row.state = {}
        if kind == "lateral-movement":
            db.query(AdminPair).delete()
    row.enabled, row.severity, row.window_minutes = payload.enabled, payload.severity, payload.window_minutes
    db.commit()
    return _rule_out(row)


def _exception_out(e: SecurityException) -> dict:
    return {f: getattr(e, f) for f in ("id", "cidr", "name", "rules")}


@router.get("/exceptions")
def list_exceptions(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [_exception_out(e) for e in db.query(SecurityException).order_by(SecurityException.name)]


@router.post("/exceptions", status_code=201)
def create_exception(payload: ExceptionIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = SecurityException(**payload.model_dump())
    db.add(row)
    db.commit()
    return _exception_out(row)


@router.delete("/exceptions/{row_id}", status_code=204)
def delete_exception(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.get(SecurityException, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Exceção não encontrada")
    db.delete(row)
    db.commit()


@router.get("/{alert_id}/firewall")
def alert_firewall(alert_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = db.get(Alert, alert_id)
    if row is None:
        raise HTTPException(404, "Alerta não encontrado")
    return firewall_view(db, row)


@router.patch("/{alert_id}", status_code=204)
def judge(alert_id: int, payload: VerdictIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerta não encontrado")
    alert.verdict = payload.verdict
    alert.judged_at, alert.judged_by = (datetime.utcnow(), user.username) if payload.verdict else (None, None)
    if alert.kind == "traffic":
        _learn_again(db)
    db.commit()
