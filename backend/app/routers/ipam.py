import csv
import io
import ipaddress
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.collectors.ping_monitor import PingMissing, ping_host
from app.database import get_db
from app.demo_data import is_demo_address
from app.ipam.sightings import get_settings, host
from app.ipam.view import Plan, network_detail, overview, search
from app.models import IpAddress, IpRange, KnownNetwork, User
from app.routers.sflow import NetworkIn, _get, _save_network
from app.tools.targets import forbidden

router = APIRouter(prefix="/api/ipam", tags=["ipam"])

MAX_IMPORT = 5000


def _ip(value: str) -> str:
    found = host(value)
    if found is None:
        raise ValueError("IP inválido")
    return str(found)


class PlanNetworkIn(NetworkIn):
    status: Literal["active", "reserved", "deprecated", "container"] = "active"
    description: Optional[str] = Field(default=None, max_length=255)


class AdoptIn(BaseModel):
    networks: list[PlanNetworkIn] = Field(min_length=1, max_length=500)


class RangeIn(BaseModel):
    start_ip: str
    end_ip: str
    kind: Literal["dhcp", "reserved"] = "dhcp"
    name: str = Field(min_length=1, max_length=120)

    _valid = field_validator("start_ip", "end_ip")(_ip)

    @model_validator(mode="after")
    def _order(self):
        a, b = ipaddress.ip_address(self.start_ip), ipaddress.ip_address(self.end_ip)
        if a.version != b.version or a > b:
            raise ValueError("o fim da faixa precisa vir depois do início")
        return self


class AddressIn(BaseModel):
    ip: str
    name: str = Field(min_length=1, max_length=120)
    status: Literal["active", "reserved", "deprecated"] = "active"
    mac: Optional[str] = Field(default=None, max_length=32)
    owner: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=255)

    _valid = field_validator("ip")(_ip)

    @field_validator("name", "owner", "description")
    @classmethod
    def _text(cls, v: Optional[str]) -> Optional[str]:
        return (v or "").strip() or None

    @field_validator("mac")
    @classmethod
    def _mac(cls, v: Optional[str]) -> Optional[str]:
        if not (v or "").strip():
            return None
        digits = re.sub(r"[^0-9a-f]", "", v.lower())
        if len(digits) != 12 or re.sub(r"[0-9a-f:.\-\s]", "", v.lower()):
            raise ValueError("MAC inválido; use o formato 00:11:22:33:44:55")
        return digits

    @model_validator(mode="after")
    def _named(self):
        if not self.name:
            raise ValueError("informe o nome")
        return self


class SettingsIn(BaseModel):
    active_days: int = Field(ge=1, le=365)
    warning_pct: int = Field(ge=1, le=100)
    critical_pct: int = Field(ge=1, le=100)
    min_hosts: int = Field(ge=1, le=65536)
    conflict_hours: int = Field(ge=1, le=720)
    history_days: int = Field(ge=30, le=3650)

    @model_validator(mode="after")
    def _order(self):
        if self.critical_pct < self.warning_pct:
            raise ValueError("o limite crítico precisa ser maior ou igual ao de aviso")
        if self.history_days < self.active_days:
            raise ValueError("o histórico precisa ser maior ou igual ao período de uso")
        return self


class ImportIn(BaseModel):
    text: str = Field(max_length=2_000_000)
    apply: bool = False


class CheckIn(BaseModel):
    ip: str

    _valid = field_validator("ip")(_ip)


@router.get("/overview")
def read_overview(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return overview(db)


@router.get("/networks/{network_id}")
def read_network(network_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    try:
        return network_detail(db, _get(db, KnownNetwork, network_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc).capitalize())


def _fits(payload: PlanNetworkIn) -> PlanNetworkIn:
    if payload.status == "container" and ipaddress.ip_network(payload.cidr).num_addresses == 1:
        raise HTTPException(status_code=400, detail="Um endereço único não pode agrupar redes")
    return payload


@router.post("/networks", status_code=201)
def create_network(payload: PlanNetworkIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_network(db, KnownNetwork(), _fits(payload))


@router.put("/networks/{network_id}")
def update_network(network_id: int, payload: PlanNetworkIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_network(db, _get(db, KnownNetwork, network_id), _fits(payload))


@router.delete("/networks/{network_id}", status_code=204)
def delete_network(network_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, KnownNetwork, network_id))
    db.commit()


@router.post("/networks/adopt", status_code=201)
def adopt(payload: AdoptIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Registers networks found in the switches. The ones already there stay as they are."""
    known, added = {c for (c,) in db.query(KnownNetwork.cidr)}, 0
    for n in payload.networks:
        if n.cidr not in known:
            known.add(n.cidr)
            db.add(KnownNetwork(**n.model_dump()))
            added += 1
    db.commit()
    return {"added": added}


@router.get("/addresses")
def find_addresses(q: str = Query(min_length=2, max_length=120), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return search(db, q)


def _save_address(db: Session, row: IpAddress, payload: AddressIn) -> dict:
    if db.query(IpAddress.id).filter(IpAddress.ip == payload.ip, IpAddress.id != row.id if row.id else True).first():
        raise HTTPException(status_code=400, detail="Esse IP já está cadastrado")
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return {"id": row.id, "ip": row.ip}


@router.post("/addresses", status_code=201)
def create_address(payload: AddressIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_address(db, IpAddress(), payload)


@router.put("/addresses/{address_id}")
def update_address(address_id: int, payload: AddressIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_address(db, _get(db, IpAddress, address_id), payload)


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(address_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, IpAddress, address_id))
    db.commit()


def _save_range(db: Session, row: IpRange, payload: RangeIn) -> dict:
    a, b = ipaddress.ip_address(payload.start_ip), ipaddress.ip_address(payload.end_ip)
    for other in db.query(IpRange):
        c, d = ipaddress.ip_address(other.start_ip), ipaddress.ip_address(other.end_ip)
        if other.id != row.id and c.version == a.version and a <= d and c <= b:
            raise HTTPException(status_code=400, detail=f"A faixa se sobrepõe a {other.name} ({other.start_ip} a {other.end_ip})")
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.post("/ranges", status_code=201)
def create_range(payload: RangeIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_range(db, IpRange(), payload)


@router.put("/ranges/{range_id}")
def update_range(range_id: int, payload: RangeIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_range(db, _get(db, IpRange, range_id), payload)


@router.delete("/ranges/{range_id}", status_code=204)
def delete_range(range_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_get(db, IpRange, range_id))
    db.commit()


@router.post("/check")
async def check_free(payload: CheckIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """One ping before giving an address to somebody. Silence is not a proof."""
    if forbidden(payload.ip) or is_demo_address(payload.ip):
        raise HTTPException(status_code=400, detail="Esse endereço não pode ser testado daqui")
    try:
        latency, _jitter, _loss = await ping_host(payload.ip)
    except PingMissing:
        raise HTTPException(status_code=500, detail="O comando ping não existe neste servidor")
    return {"ip": payload.ip, "answered": latency is not None, "latency_ms": latency}


COLUMNS = {
    "ip": "ip", "endereco": "ip", "endereço": "ip", "address": "ip", "nome": "name", "name": "name", "dns_name": "name", "dns name": "name", "situacao": "status", "situação": "status", "status": "status", "mac": "mac",
    "responsavel": "owner", "responsável": "owner", "owner": "owner", "descricao": "description", "descrição": "description", "description": "description",
}
STATUS = {"": "active", "ativo": "active", "active": "active", "reservado": "reserved", "reserved": "reserved", "desativado": "deprecated", "deprecated": "deprecated"}


@router.post("/import")
def import_addresses(payload: ImportIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """A spreadsheet saved as CSV, or the export of NetBox. Without `apply`, only says what would change."""
    text = payload.text.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    reader = csv.reader(io.StringIO(text), delimiter=max(";,\t", key=first.count))
    fields = [COLUMNS.get(h.strip().lower()) for h in next(reader, [])]
    if "ip" not in fields or "name" not in fields:
        raise HTTPException(status_code=400, detail="A primeira linha precisa ter as colunas ip e nome")
    known, errors, added, changed, done = {a.ip: a for a in db.query(IpAddress)}, [], 0, 0, set()
    for number, cells in enumerate(reader, 2):
        if number > MAX_IMPORT + 1:
            raise HTTPException(status_code=400, detail=f"Importe no máximo {MAX_IMPORT} linhas por vez")
        if not any(c.strip() for c in cells):
            continue
        values = {f: c.strip() for f, c in zip(fields, cells) if f}
        status = STATUS.get(values.get("status", "").lower())
        try:
            if status is None:
                raise ValueError(f"situação desconhecida: {values['status']}")
            row = AddressIn(**{**values, "ip": values.get("ip", "").split("/")[0], "status": status})
            if row.ip in done:
                raise ValueError("IP repetido no arquivo")
        except ValidationError as exc:
            errors.append({"line": number, "error": exc.errors()[0]["msg"].replace("Value error, ", "")})
            continue
        except ValueError as exc:
            errors.append({"line": number, "error": str(exc)})
            continue
        done.add(row.ip)
        old = known.get(row.ip)
        new = {k: v for k, v in row.model_dump().items() if k in fields}  # a column that did not come stays as it is
        if old is None:
            added += 1
        elif any(getattr(old, k) != v for k, v in new.items()):
            changed += 1
        else:
            continue
        if payload.apply:
            old = old or IpAddress(ip=row.ip, status="active")
            for k, v in new.items():
                setattr(old, k, v)
            db.add(old)
    if payload.apply:
        db.commit()
    return {"added": added, "changed": changed, "same": len(done) - added - changed, "errors": errors[:50], "errors_total": len(errors), "applied": payload.apply}


def _cell(value) -> str:
    """A spreadsheet runs what starts like a formula, and names come from the equipment."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/export.csv")
def export(network_id: Optional[int] = None, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if network_id:
        rows = network_detail(db, _get(db, KnownNetwork, network_id))["addresses"]
    else:
        p = Plan(db)
        rows = p.rows(sorted({*p.seen, *p.documented, *p.own}, key=lambda ip: (ipaddress.ip_address(ip).version, int(ipaddress.ip_address(ip)))))
    labels = {"active": "ativo", "reserved": "reservado", "deprecated": "desativado"}
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["ip", "nome", "situacao", "mac", "responsavel", "descricao", "mac_visto", "vlan", "switch", "porta", "primeira_vez_utc", "ultima_vez_utc"])
    for r in rows:
        place = r["place"] or {}
        w.writerow(map(_cell, [r["ip"], r["name"], labels.get(r["status"]), r["expected_mac"], r["owner"], r["description"], r["mac"], r["vlan"], place.get("switch"), place.get("port"), *(f"{t:%Y-%m-%d %H:%M}" if t else None for t in (r["first_seen"], r["last_seen"]))]))
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="enderecos-ip.csv"'})


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = get_settings(db)
    return {f: getattr(row, f) for f in SettingsIn.model_fields}


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return read_settings(db, user)
