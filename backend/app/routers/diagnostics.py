import re
from ipaddress import ip_address
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.analytics.environment import build_environment_overview
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.diagnostics.checks import stp_overview
from app.diagnostics.ping import ping_overview
from app.diagnostics.settings import get_settings
from app.models import DiagnosticSettings, PingTarget, User

router = APIRouter(prefix="/api/diagnostics", tags=["diagnostics"])

MAX_TARGETS = 100
_HOSTNAME = re.compile(r"(?=.{1,253}$)[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_]([A-Za-z0-9_-]{0,62}))*")


class SettingsIn(BaseModel):
    loss_warn_pct: float = Field(gt=0, le=100)
    loss_critical_pct: float = Field(gt=0, le=100)
    latency_limit_ms: float = Field(gt=0, le=10_000)
    jitter_limit_ms: float = Field(gt=0, le=10_000)
    stp_changes_per_hour: float = Field(gt=0, le=10_000)
    port_errors_pct: float = Field(gt=0, le=100)
    port_discards_pct: float = Field(gt=0, le=100)
    port_min_events: int = Field(ge=1, le=1_000_000)
    poe_used_pct: float = Field(gt=0, le=100)

    @model_validator(mode="after")
    def _order(self):
        if self.loss_critical_pct < self.loss_warn_pct:
            raise ValueError("a perda crítica deve ser maior que a de atenção")
        return self


class TargetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str
    enabled: bool = True
    latency_limit_ms: Optional[float] = Field(default=None, gt=0, le=10_000)

    @field_validator("address")
    @classmethod
    def _address(cls, v: str) -> str:
        v = v.strip()
        try:
            return str(ip_address(v))
        except ValueError:
            pass
        # Becomes an argument of the ping command: never starts with "-".
        if not _HOSTNAME.fullmatch(v) or re.fullmatch(r"[\d.]+", v):
            raise ValueError("endereço inválido")
        return v.lower()


def _settings_out(row: DiagnosticSettings) -> dict:
    return {f: getattr(row, f) for f in SettingsIn.model_fields}


@router.get("/checks")
def checks(hours: int = Query(24, ge=1, le=720), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return build_environment_overview(db, hours)["checks"]


@router.get("/stp")
def stp(days: int = Query(7, ge=1, le=90), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return stp_overview(db, days)


@router.get("/ping")
def ping(hours: int = Query(24, ge=1, le=720), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return ping_overview(db, hours)


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _settings_out(get_settings(db))


@router.put("/settings")
def save_settings(payload: SettingsIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return _settings_out(row)


def _save(db: Session, row: PingTarget, payload: TargetIn) -> dict:
    if db.query(PingTarget.id).filter(PingTarget.address == payload.address, PingTarget.id != row.id).first():
        raise HTTPException(409, "Esse endereço já está cadastrado")
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return {"id": row.id, **payload.model_dump()}


@router.post("/targets")
def add_target(payload: TargetIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if db.query(PingTarget).count() >= MAX_TARGETS:
        raise HTTPException(422, f"Limite de {MAX_TARGETS} destinos")
    return _save(db, PingTarget(id=None), payload)


@router.put("/targets/{target_id}")
def update_target(target_id: int, payload: TargetIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.get(PingTarget, target_id)
    if row is None:
        raise HTTPException(404, "Destino não encontrado")
    return _save(db, row, payload)


@router.delete("/targets/{target_id}")
def delete_target(target_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.get(PingTarget, target_id)
    if row is None:
        raise HTTPException(404, "Destino não encontrado")
    db.delete(row)
    db.commit()
    return {"ok": True}
