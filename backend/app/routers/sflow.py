import ipaddress
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.analytics.environment import bucket_seconds_for
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.detection.baseline import get_settings, learned
from app.flows.monitoring import build_health, interface_series
from app.models import KnownNetwork, SflowExporter, SflowInterface, Site, User

router = APIRouter(prefix="/api/sflow", tags=["sflow"])


class ExporterIn(BaseModel):
    authorized: Optional[bool]


class InterfaceIn(BaseModel):
    """Empty values hand the field back to automatic detection."""

    name: Optional[str] = Field(default=None, max_length=64)
    role: Optional[Literal["access", "internal", "edge"]] = None


class NetworkIn(BaseModel):
    cidr: str = Field(max_length=50)
    name: str = Field(min_length=1, max_length=120)
    site_id: Optional[int] = None
    critical: bool = False

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, v: str) -> str:
        try:
            return str(ipaddress.ip_network(v.strip(), strict=False))
        except ValueError:
            raise ValueError("rede inválida; use o formato 10.0.0.0/24")


def _get(db: Session, model, row_id: int):
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Registro não encontrado")
    return row


@router.get("/health")
def health(hours: int = Query(1, ge=1, le=24), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return build_health(db, hours)


@router.patch("/exporters/{exporter_id}", status_code=204)
def update_exporter(exporter_id: int, payload: ExporterIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _get(db, SflowExporter, exporter_id).authorized = payload.authorized
    db.commit()


@router.patch("/interfaces/{interface_id}", status_code=204)
def update_interface(interface_id: int, payload: InterfaceIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, SflowInterface, interface_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if name != (row.name or ""):
            row.name, row.name_source = (name, "manual") if name else (None, None)
            row.role_auto = None  # found again from the new name
    if "role" in changes:
        row.role_manual = changes["role"]
    db.commit()


@router.get("/interfaces/{interface_id}/series")
def series(interface_id: int, hours: int = Query(24, ge=1, le=2160), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    interface = _get(db, SflowInterface, interface_id)
    size = 60 if hours <= 1 else bucket_seconds_for(hours)
    s = get_settings(db)
    return {
        "bucket_seconds": size,
        "series": interface_series(db, interface, hours, size),
        "learned": learned(interface, s, datetime.utcnow()),
        "data_since": interface.data_since,
        "learning_days": s.learning_days,
    }


def _network_out(n: KnownNetwork) -> dict:
    return {"id": n.id, "cidr": n.cidr, "name": n.name, "site_id": n.site_id, "critical": n.critical}


def _save_network(db: Session, row: KnownNetwork, payload: NetworkIn) -> dict:
    if db.query(KnownNetwork.id).filter(KnownNetwork.cidr == payload.cidr, KnownNetwork.id != row.id if row.id else True).first():
        raise HTTPException(status_code=400, detail="Essa rede já está cadastrada")
    if payload.site_id is not None:
        _get(db, Site, payload.site_id)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return _network_out(row)


@router.get("/networks")
def list_networks(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [_network_out(n) for n in db.query(KnownNetwork).order_by(KnownNetwork.name)]


@router.post("/networks", status_code=201)
def create_network(payload: NetworkIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_network(db, KnownNetwork(), payload)


@router.put("/networks/{network_id}")
def update_network(network_id: int, payload: NetworkIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_network(db, _get(db, KnownNetwork, network_id), payload)


@router.delete("/networks/{network_id}", status_code=204)
def delete_network(network_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, KnownNetwork, network_id))
    db.commit()
