from datetime import datetime, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.automation import get_settings as get_automation
from app.database import get_db
from app.detection.anomaly import alert_out
from app.detection.baseline import get_settings, learning_status
from app.models import Alert, CalendarException, Switch, User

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
    return {s.ip_address: s for s in db.query(Switch)}


def _settings_out(db: Session) -> dict:
    row = get_settings(db)
    return {field: getattr(row, field) for field in SettingsIn.model_fields}


def _learn_again(db: Session) -> None:
    get_settings(db).baseline_at = None


@router.get("")
def list_alerts(
    status: Literal["open", "closed"] = "open",
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Alert).filter(Alert.links.any())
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


@router.patch("/{alert_id}", status_code=204)
def judge(alert_id: int, payload: VerdictIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerta não encontrado")
    alert.verdict = payload.verdict
    _learn_again(db)
    db.commit()
