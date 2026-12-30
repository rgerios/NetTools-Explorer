import ipaddress
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics.environment import bucket_seconds_for
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.detection.baseline import get_settings, learned
from app.flows.exporters import link
from app.flows.inventory import name_interfaces
from app.flows.monitoring import build_health, interface_series
from app.flows.names import dns_settings
from app.models import AppRule, HostName, KnownNetwork, SflowExporter, SflowInterface, Site, Switch, User

router = APIRouter(prefix="/api/sflow", tags=["sflow"])


class ExporterIn(BaseModel):
    authorized: Optional[bool] = None
    switch_id: Optional[int] = None  # NULL hands it back to nobody, without guessing again


class InterfaceIn(BaseModel):
    """Empty values hand the field back to automatic detection."""

    name: Optional[str] = Field(default=None, max_length=64)
    role: Optional[Literal["access", "internal", "edge"]] = None


class NetworkIn(BaseModel):
    cidr: str = Field(max_length=50)
    name: str = Field(min_length=1, max_length=120)
    site_id: Optional[int] = None
    critical: bool = False
    vlan: Optional[int] = Field(default=None, ge=1, le=4094)

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, v: str) -> str:
        try:
            return str(ipaddress.ip_network(v.strip(), strict=False))
        except ValueError:
            raise ValueError("rede inválida; use o formato 10.0.0.0/24")


class AppRuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    protocol: Optional[Literal[6, 17]] = None
    port_from: int = Field(ge=1, le=65535)
    port_to: int = Field(ge=1, le=65535)

    @model_validator(mode="after")
    def _order(self):
        if self.port_to < self.port_from:
            raise ValueError("a porta final precisa ser maior ou igual à inicial")
        return self


class DnsIn(BaseModel):
    enabled: bool
    servers: str = Field(max_length=255)
    resolve_public: bool
    cache_hours: int = Field(ge=1, le=720)

    @field_validator("servers")
    @classmethod
    def _servers(cls, v: str) -> str:
        try:
            return " ".join(str(ipaddress.ip_address(p)) for p in v.replace(",", " ").split())
        except ValueError:
            raise ValueError("informe os servidores DNS pelo IP")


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
    row = _get(db, SflowExporter, exporter_id)
    changes = payload.model_dump(exclude_unset=True)
    if "authorized" in changes:
        row.authorized = payload.authorized
    if "switch_id" in changes:
        if payload.switch_id is not None:
            _get(db, Switch, payload.switch_id)
        if db.query(Switch.id).filter(Switch.ip_address == row.agent_ip).first():
            raise HTTPException(status_code=400, detail="Esse endereço já é o de um switch cadastrado")
        link(db, row, payload.switch_id)
        row.switch_manual = True
        db.flush()
        name_interfaces(db)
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
    return {"id": n.id, "cidr": n.cidr, "name": n.name, "site_id": n.site_id, "critical": n.critical, "vlan": n.vlan}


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


def _rule_out(r: AppRule) -> dict:
    return {f: getattr(r, f) for f in ("id", "name", "protocol", "port_from", "port_to")}


def _save_rule(db: Session, row: AppRule, payload: AppRuleIn) -> dict:
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return _rule_out(row)


@router.get("/apps")
def list_apps(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [_rule_out(r) for r in db.query(AppRule).order_by(AppRule.name, AppRule.port_from)]


@router.post("/apps", status_code=201)
def create_app_rule(payload: AppRuleIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_rule(db, AppRule(), payload)


@router.put("/apps/{rule_id}")
def update_app_rule(rule_id: int, payload: AppRuleIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_rule(db, _get(db, AppRule, rule_id), payload)


@router.delete("/apps/{rule_id}", status_code=204)
def delete_app_rule(rule_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, AppRule, rule_id))
    db.commit()


@router.get("/dns")
def read_dns(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = dns_settings(db)
    counts = dict(db.query(HostName.status, func.count()).group_by(HostName.status).all())
    return {**{f: getattr(row, f) for f in DnsIn.model_fields}, "counts": {k: counts.get(k, 0) for k in ("found", "missing", "failed")}}


@router.put("/dns")
def update_dns(payload: DnsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = dns_settings(db)
    if row.servers != payload.servers:
        # Another server may know what the previous one did not.
        db.query(HostName).filter(HostName.status != "found").delete()
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return read_dns(db, user)
