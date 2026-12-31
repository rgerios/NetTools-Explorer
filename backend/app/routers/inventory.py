import csv
import io
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.inventory.assets import KINDS, LINKS, get_settings, inventory, place_error
from app.inventory.circuits import circuits
from app.models import Asset, Circuit, Contact, PingTarget, Rack, SflowInterface, Site, User
from app.routers.ipam import _cell
from app.routers.sflow import _get

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


class _Form(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v


class RackIn(_Form):
    name: str = Field(max_length=120)
    site_id: Optional[int] = None
    room: Optional[str] = Field(default=None, max_length=120)
    u_height: int = Field(default=42, ge=1, le=60)
    notes: Optional[str] = Field(default=None, max_length=2000)


class AssetIn(_Form):
    kind: str
    name: str = Field(max_length=120)
    manufacturer: Optional[str] = Field(default=None, max_length=120)
    model: Optional[str] = Field(default=None, max_length=120)
    serial: Optional[str] = Field(default=None, max_length=120)
    asset_tag: Optional[str] = Field(default=None, max_length=64)
    status: Literal["active", "stock", "maintenance", "retired"] = "active"
    site_id: Optional[int] = None
    rack_id: Optional[int] = None
    position: Optional[int] = Field(default=None, ge=1, le=60)
    u_height: int = Field(default=1, ge=1, le=60)
    face: Literal["front", "rear", "both"] = "both"
    purchase_date: Optional[date] = None
    warranty_until: Optional[date] = None
    support_until: Optional[date] = None
    supplier: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in KINDS:
            raise ValueError("tipo desconhecido")
        return v


class CircuitIn(_Form):
    provider: str = Field(max_length=120)
    cid: str = Field(max_length=120)
    kind: Literal["internet", "mpls", "l2", "mobile", "other"] = "internet"
    status: Literal["active", "planned", "cancelled"] = "active"
    site_id: Optional[int] = None
    down_mbps: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    up_mbps: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    monthly_cost: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    contract_until: Optional[date] = None
    public_ips: Optional[str] = Field(default=None, max_length=255)
    support: Optional[str] = Field(default=None, max_length=255)
    notes: Optional[str] = Field(default=None, max_length=2000)
    interface_id: Optional[int] = None
    ping_target_id: Optional[int] = None


class ContactIn(_Form):
    name: str = Field(max_length=120)
    role: Optional[str] = Field(default=None, max_length=120)
    company: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=64)
    email: Optional[str] = Field(default=None, max_length=120)
    site_id: Optional[int] = None
    circuit_id: Optional[int] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class SettingsIn(BaseModel):
    expiry_days: int = Field(ge=1, le=730)
    history_days: int = Field(ge=30, le=3650)


REFERENCES = {"site_id": Site, "rack_id": Rack, "interface_id": SflowInterface, "ping_target_id": PingTarget, "circuit_id": Circuit}


def _save(db: Session, row, payload: BaseModel, skip: tuple = ()) -> dict:
    for field, value in payload.model_dump().items():
        if field in skip:
            continue
        if value is not None and field in REFERENCES:
            _get(db, REFERENCES[field], value)
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return {"id": row.id}


def _remove(db: Session, model, row_id: int) -> None:
    db.delete(_get(db, model, row_id))
    db.commit()


@router.get("")
def read_inventory(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return inventory(db)


def _save_rack(db: Session, row: Rack, payload: RackIn) -> dict:
    if db.query(Rack.id).filter(Rack.name == payload.name, Rack.id != (row.id or 0)).first():
        raise HTTPException(status_code=400, detail="Já existe um rack com esse nome")
    top = max((a.position + a.u_height - 1 for a in db.query(Asset).filter(Asset.rack_id == (row.id or 0), Asset.position.isnot(None))), default=0)
    if payload.u_height < top:
        raise HTTPException(status_code=400, detail=f"Há equipamento até a posição {top}")
    return _save(db, row, payload)


@router.post("/racks", status_code=201)
def create_rack(payload: RackIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_rack(db, Rack(), payload)


@router.put("/racks/{row_id}")
def update_rack(row_id: int, payload: RackIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_rack(db, _get(db, Rack, row_id), payload)


@router.delete("/racks/{row_id}", status_code=204)
def delete_rack(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, Rack, row_id)
    # Without the rack a position means nothing.
    for a in db.query(Asset).filter(Asset.rack_id == row_id):
        a.rack_id = a.position = None
    db.delete(row)
    db.commit()


def _save_asset(db: Session, row: Asset, payload: AssetIn) -> dict:
    if payload.asset_tag and db.query(Asset.id).filter(Asset.asset_tag == payload.asset_tag, Asset.id != (row.id or 0)).first():
        raise HTTPException(status_code=400, detail="Esse patrimônio já está em outro equipamento")
    if payload.status in ("stock", "retired") and payload.position is not None:
        raise HTTPException(status_code=400, detail="Tire a posição no rack: o equipamento não está instalado")
    if payload.rack_id:
        rack = _get(db, Rack, payload.rack_id)
        payload.site_id = rack.site_id or payload.site_id  # the rack says where it is
    error = place_error(db, Asset(id=row.id, **payload.model_dump()))
    if error:
        raise HTTPException(status_code=400, detail=error)
    # What the network tells is not typed.
    monitored = any(getattr(row, f) for f in LINKS)
    row.replaced_serial = None
    return _save(db, row, payload, tuple(f for f in ("kind", "name", "manufacturer", "model", "serial") if monitored and (f in ("kind", "name") or getattr(row, f))))


@router.post("/assets", status_code=201)
def create_asset(payload: AssetIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_asset(db, Asset(), payload)


@router.put("/assets/{row_id}")
def update_asset(row_id: int, payload: AssetIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_asset(db, _get(db, Asset, row_id), payload)


@router.delete("/assets/{row_id}", status_code=204)
def delete_asset(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, Asset, row_id)
    if any(getattr(row, f) for f in LINKS):
        raise HTTPException(status_code=400, detail="Este equipamento é monitorado e voltaria sozinho para a lista. Remova-o primeiro da tela dele")
    _remove(db, Asset, row_id)


@router.get("/assets.csv")
def export_assets(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    data = inventory(db)
    racks = {r["id"]: r["name"] for r in data["racks"]}
    labels = {"active": "em uso", "stock": "em estoque", "maintenance": "em manutenção", "retired": "baixado"}
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["nome", "tipo", "fabricante", "modelo", "numero_de_serie", "patrimonio", "situacao", "localidade", "rack", "posicao", "compra", "garantia_ate", "suporte_ate", "fornecedor", "observacoes"])
    for a in data["assets"]:
        w.writerow(map(_cell, [a["name"], KINDS[a["kind"]], a["manufacturer"], a["model"], a["serial"], a["asset_tag"], labels[a["status"]], data["sites"].get(a["site_id"]), racks.get(a["rack_id"]), a["position"],
                               a["purchase_date"], a["warranty_until"], a["support_until"], a["supplier"], a["notes"]]))
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="equipamentos.csv"'})


@router.get("/circuits")
def read_circuits(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return circuits(db)


@router.post("/circuits", status_code=201)
def create_circuit(payload: CircuitIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save(db, Circuit(), payload)


@router.put("/circuits/{row_id}")
def update_circuit(row_id: int, payload: CircuitIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save(db, _get(db, Circuit, row_id), payload)


@router.delete("/circuits/{row_id}", status_code=204)
def delete_circuit(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _remove(db, Circuit, row_id)


@router.get("/contacts")
def read_contacts(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [{f: getattr(c, f) for f in ("id", *ContactIn.model_fields)} for c in db.query(Contact).order_by(Contact.name)]


@router.post("/contacts", status_code=201)
def create_contact(payload: ContactIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save(db, Contact(), payload)


@router.put("/contacts/{row_id}")
def update_contact(row_id: int, payload: ContactIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save(db, _get(db, Contact, row_id), payload)


@router.delete("/contacts/{row_id}", status_code=204)
def delete_contact(row_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _remove(db, Contact, row_id)


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = get_settings(db)
    return {f: getattr(row, f) for f in SettingsIn.model_fields}


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _save(db, get_settings(db), payload)
    return payload
