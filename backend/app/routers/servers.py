import re
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics.environment import _bucket_col, _bucket_range, bucket_seconds_for
from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.demo_data import is_demo_address
from app.models import Machine, MachineInfo, MachineSample, ServerCredential, ServerScan, ServerScanHit, ServerSource, User
from app.routers.inventory import _Form
from app.routers.sflow import _get
from app.servers import scan
from app.servers.sync import KINDS, collect, get_settings, link, pack
from app.servers.view import INFO, Fleet, overview

router = APIRouter(prefix="/api/servers", tags=["servers"])

_HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?|[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*")
SECRETS = ("password", "auth_password", "priv_password")


class CredentialIn(_Form):
    name: str = Field(max_length=120)
    kind: Literal["ssh", "snmp", "redfish", "vmware", "proxmox"]
    username: Optional[str] = Field(default=None, max_length=255)
    password: Optional[str] = Field(default=None, max_length=500)
    version: Optional[Literal["2c", "3"]] = None
    auth_protocol: Optional[Literal["md5", "sha", "sha256", "sha512"]] = None
    auth_password: Optional[str] = Field(default=None, max_length=300)
    priv_protocol: Optional[Literal["des", "aes", "aes256"]] = None
    priv_password: Optional[str] = Field(default=None, max_length=300)

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, v, info):
        # A password may begin or end with a space.
        return (v or None) if info.field_name in SECRETS else (v.strip() or None) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _whole(self):
        if self.kind == "snmp":
            self.version = self.version or "2c"
            if self.version == "2c":
                self.username = self.auth_protocol = self.priv_protocol = None
            elif not self.username:
                raise ValueError("informe o usuário SNMP")
            if self.priv_protocol and not self.auth_protocol:
                raise ValueError("a criptografia do SNMP exige autenticação")
        elif not self.username:
            raise ValueError("informe o usuário")
        if self.kind == "proxmox" and not re.fullmatch(r"[^\s@!=]+@[\w.-]+![\w.-]+", self.username or ""):
            raise ValueError("no Proxmox use o ID do token, no formato usuario@pam!nome")
        return self


class SourceIn(_Form):
    name: str = Field(max_length=120)
    kind: str
    host: str = Field(max_length=255)
    port: int = Field(ge=1, le=65535)
    credential_id: int
    device: Optional[Literal["server", "ups", "storage"]] = None
    enabled: bool = True

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in KINDS:
            raise ValueError("tipo desconhecido")
        return v

    @field_validator("host")
    @classmethod
    def _host(cls, v: str) -> str:
        if not _HOST.fullmatch(v):
            raise ValueError("informe só o IP ou o nome, sem https:// nem porta")
        return v


class InfoIn(_Form):
    application: Optional[str] = Field(default=None, max_length=255)
    owner: Optional[str] = Field(default=None, max_length=255)
    sectors: Optional[str] = Field(default=None, max_length=255)
    environment: Optional[Literal["production", "staging", "development"]] = None
    criticality: Optional[Literal["high", "medium", "low"]] = None
    notes: Optional[str] = Field(default=None, max_length=4000)


class SettingsIn(_Form):
    interval_minutes: int = Field(ge=1, le=1440)
    cpu_pct: int = Field(ge=1, le=100)
    mem_pct: int = Field(ge=1, le=100)
    disk_warn_pct: int = Field(ge=1, le=100)
    disk_critical_pct: int = Field(ge=1, le=100)
    snapshot_days: int = Field(ge=1, le=3650)
    gone_days: int = Field(ge=1, le=3650)
    eol_days: int = Field(ge=0, le=3650)


class ScanIn(_Form):
    targets: str = Field(max_length=500)
    credential_ids: list[int] = Field(min_length=1, max_length=20)
    max_refusals: int = Field(default=2, ge=1, le=10)


class ScanAdd(_Form):
    hit_id: int
    name: str = Field(max_length=120)
    device: Optional[Literal["server", "ups", "storage"]] = None


class ScanAddIn(_Form):
    items: list[ScanAdd] = Field(min_length=1, max_length=1024)


@router.get("")
def list_servers(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return overview(db, user.role == "admin")


# --- credentials ---


def _credentials(db: Session) -> list[dict]:
    used = dict(db.query(ServerSource.credential_id, func.count(ServerSource.id)).group_by(ServerSource.credential_id).all())
    return [{"id": c.id, "name": c.name, "kind": c.kind, "username": c.username, "used": used.get(c.id, 0), **{k: (c.options or {}).get(k) for k in ("version", "auth_protocol", "priv_protocol")}} for c in db.query(ServerCredential).order_by(ServerCredential.name)]


def _unlock(db: Session, credential_id: int) -> None:
    """The sources that stopped because of a refused password try again."""
    for s in db.query(ServerSource).filter(ServerSource.credential_id == credential_id, ServerSource.paused.is_(True)):
        s.paused, s.last_try_at = False, None


def _save_credential(db: Session, row: ServerCredential, payload: CredentialIn) -> list[dict]:
    if db.query(ServerCredential.id).filter(ServerCredential.name == payload.name, ServerCredential.id != (row.id or 0)).first():
        raise HTTPException(409, "Já existe uma credencial com este nome")
    options = {k: getattr(payload, k) for k in ("version", "auth_protocol", "priv_protocol")} if payload.kind == "snmp" else {}
    needed = [f for f in SECRETS if f == "password" and options.get("version") != "3" or f == "auth_password" and options.get("auth_protocol") or f == "priv_password" and options.get("priv_protocol")]
    given = {f: getattr(payload, f) for f in needed}
    if row.id and row.kind != payload.kind:
        raise HTTPException(409, "O tipo da credencial não muda. Crie outra.")
    same = row.id and all((row.options or {}).get(k) == v for k, v in options.items())
    if not (same and not any(given.values())):
        if not all(given.values()):
            raise HTTPException(422, "Informe todas as senhas desta credencial")
        row.secret = pack(given)
    row.name, row.kind, row.username, row.options = payload.name, payload.kind, payload.username, options
    db.add(row)
    db.flush()
    _unlock(db, row.id)
    db.commit()
    return _credentials(db)


@router.get("/credentials")
def list_credentials(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _credentials(db)


@router.post("/credentials", status_code=201)
def add_credential(payload: CredentialIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_credential(db, ServerCredential(), payload)


@router.put("/credentials/{credential_id}")
def update_credential(credential_id: int, payload: CredentialIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _save_credential(db, _get(db, ServerCredential, credential_id), payload)


@router.delete("/credentials/{credential_id}")
def remove_credential(credential_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, ServerCredential, credential_id)
    if db.query(ServerSource.id).filter(ServerSource.credential_id == credential_id).first():
        raise HTTPException(409, "Esta credencial está em uso. Troque a credencial das fontes antes de remover.")
    if db.query(ServerScan.id).filter(ServerScan.status == "running").first():
        raise HTTPException(409, "Há uma varredura em andamento. Espere terminar ou cancele.")
    db.delete(row)
    db.commit()
    return _credentials(db)


# --- sources ---


def _check_source(db: Session, payload: SourceIn, but: int = 0) -> dict:
    credential = db.get(ServerCredential, payload.credential_id)
    if credential is None or credential.kind != KINDS[payload.kind].credential:
        raise HTTPException(422, "Escolha uma credencial do mesmo tipo da fonte")
    if db.query(ServerSource.id).filter(ServerSource.host == payload.host, ServerSource.port == payload.port, ServerSource.kind == payload.kind, ServerSource.id != but).first():
        raise HTTPException(409, "Já existe uma fonte com este endereço")
    return payload.model_dump() | {"device": (payload.device or "server") if payload.kind == "snmp" else None}


@router.post("/sources", status_code=201)
def add_source(payload: SourceIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = ServerSource(**_check_source(db, payload))
    db.add(row)
    db.commit()
    if row.enabled:
        collect(row.id)
    db.expire_all()
    return overview(db, True)


@router.put("/sources/{source_id}")
def update_source(source_id: int, payload: SourceIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, ServerSource, source_id)
    values = _check_source(db, payload, source_id)
    if row.kind != payload.kind:
        raise HTTPException(409, "O tipo da fonte não muda. Crie outra.")
    if (row.host, row.port) != (payload.host, payload.port):
        row.fingerprint = None
    for key, value in values.items():
        setattr(row, key, value)
    row.paused = False
    db.commit()
    if row.enabled:
        collect(source_id)
    db.expire_all()
    return overview(db, True)


@router.post("/sources/{source_id}/collect")
def collect_now(source_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, ServerSource, source_id)
    if not row.enabled:
        raise HTTPException(409, "A coleta desta fonte está desligada")
    db.commit()
    collect(source_id)
    db.expire_all()
    return overview(db, True)


@router.post("/sources/{source_id}/accept-certificate")
def accept_certificate(source_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, ServerSource, source_id)
    row.fingerprint = None
    db.commit()
    log_event(level="warning", source="servers", message=f"{user.username} aceitou um novo certificado da fonte {row.name}.")
    collect(source_id)
    db.expire_all()
    return overview(db, True)


@router.delete("/sources/{source_id}")
def remove_source(source_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, ServerSource, source_id)
    ids = [i for (i,) in db.query(Machine.id).filter(Machine.source_id == source_id)]
    # What people wrote stays with the server, if another source also reads it.
    other = {}
    for child, root in db.query(Machine.id, Machine.same_as_id).filter(Machine.same_as_id.in_(ids), Machine.source_id != source_id).order_by(Machine.gone_at.isnot(None), Machine.id):
        other.setdefault(root, child)
    noted = {i.machine_id for i in db.query(MachineInfo)}
    for info in db.query(MachineInfo).filter(MachineInfo.machine_id.in_(list(other))):
        if other[info.machine_id] not in noted:
            info.machine_id = other[info.machine_id]
    db.flush()
    db.delete(row)
    db.flush()
    db.expire_all()
    link(db)
    db.commit()
    return overview(db, True)


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if payload.disk_critical_pct < payload.disk_warn_pct:
        raise HTTPException(422, "O limite crítico do disco não pode ser menor que o de atenção")
    row = get_settings(db)
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    db.commit()
    return overview(db, True)


# --- scans ---


def _scan_out(db: Session, row: ServerScan) -> dict:
    names = dict(db.query(ServerCredential.id, ServerCredential.name))
    order = ["found", "error", "refused", "untried", "known"]
    hits = sorted(db.query(ServerScanHit).filter(ServerScanHit.scan_id == row.id), key=lambda h: (order.index(h.status), h.id))
    return {f: getattr(row, f) for f in ("id", "created_at", "created_by", "targets", "credential_ids", "max_refusals", "status", "total", "done", "message", "finished_at")} | {
        "hits": [{f: getattr(h, f) for f in ("id", "host", "kind", "port", "status", "device", "name", "os", "model", "detail")} | {"credential": names.get(h.credential_id)} for h in hits],
    }


@router.get("/scans/last")
def last_scan(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = db.query(ServerScan).order_by(ServerScan.id.desc()).first()
    return _scan_out(db, row) if row else None


@router.post("/scans", status_code=201)
def start_scan(payload: ScanIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if db.query(ServerScan.id).filter(ServerScan.status == "running").first():
        raise HTTPException(409, "Já há uma varredura em andamento")
    ids = list(dict.fromkeys(payload.credential_ids))
    if db.query(ServerCredential.id).filter(ServerCredential.id.in_(ids)).count() != len(ids):
        raise HTTPException(422, "Uma das credenciais não existe mais")
    try:
        row = scan.start(db, payload.targets, ids, payload.max_refusals, user.username)
    except ValueError as exc:
        raise HTTPException(422, f"Confira os endereços: {exc}") from exc
    return _scan_out(db, row)


@router.post("/scans/{scan_id}/cancel")
def cancel_scan(scan_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _get(db, ServerScan, scan_id)
    scan.cancel(scan_id)
    return _scan_out(db, row)


@router.post("/scans/{scan_id}/add")
def add_from_scan(scan_id: int, payload: ScanAddIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """They are read in the next round of the collection, in a few seconds."""
    _get(db, ServerScan, scan_id)
    for item in payload.items:
        hit = db.get(ServerScanHit, item.hit_id)
        if hit is None or hit.scan_id != scan_id or hit.status != "found" or hit.credential_id is None:
            continue
        if not db.query(ServerSource.id).filter(ServerSource.host == hit.host, ServerSource.kind == hit.kind, ServerSource.port == hit.port).first():
            db.add(ServerSource(name=item.name, kind=hit.kind, host=hit.host, port=hit.port, credential_id=hit.credential_id, fingerprint=hit.fingerprint, device=(item.device or hit.device or "server") if hit.kind == "snmp" else None))
        hit.status, hit.detail = "known", "Adicionado."
    db.commit()
    return overview(db, True)


# --- one machine ---


@router.get("/{machine_id}")
def get_machine(machine_id: int, hours: int = Query(24, ge=1, le=720), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    fleet = Fleet(db)
    row = _get(db, Machine, machine_id)
    if row.same_as_id:
        row = _get(db, Machine, row.same_as_id)
    now, size, m = datetime.utcnow(), bucket_seconds_for(hours), MachineSample
    since, bucket = now - timedelta(hours=hours), _bucket_col(m.recorded_at, size)
    points = {t: {"t": t, "cpu": None, "mem": None, "disk": None} for t in _bucket_range(since, now, size)}
    ids = [row.id, *(x.id for x in fleet.also[row.id])]
    # The reading from inside the system, when there is one, over the hypervisor's.
    ids.sort(key=lambda i: fleet.sources[db.get(Machine, i).source_id].kind in ("linux", "windows"))
    for i in ids:
        for t, *values in db.query(bucket, func.avg(m.cpu_pct), func.avg(m.mem_pct), func.max(m.disk_pct)).filter(m.machine_id == i, m.recorded_at >= since).group_by(bucket):
            if t in points:
                points[t] |= {k: round(float(v), 1) for k, v in zip(("cpu", "mem", "disk"), values) if v is not None}
    return fleet.out(row, full=True) | {"bucket_seconds": size, "series": list(points.values())}


@router.put("/{machine_id}/info")
def update_info(machine_id: int, payload: InfoIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    machine = _get(db, Machine, machine_id)
    machine_id = machine.same_as_id or machine.id
    row = db.query(MachineInfo).filter(MachineInfo.machine_id == machine_id).first() or MachineInfo(machine_id=machine_id)
    for f in INFO:
        setattr(row, f, getattr(payload, f))
    db.add(row)
    db.commit()
    return Fleet(db).out(db.get(Machine, machine_id), full=True)


@router.delete("/{machine_id}")
def forget_machine(machine_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Only one that no source has any more."""
    row = _get(db, Machine, machine_id)
    if row.gone_at is None and not is_demo_address(db.get(ServerSource, row.source_id).host):
        raise HTTPException(409, "Este servidor ainda aparece na fonte. Ele voltaria na próxima leitura.")
    db.delete(row)
    db.commit()
    return overview(db, True)
