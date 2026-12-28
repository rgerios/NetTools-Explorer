import re
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.analytics.environment import _bucket_col, _bucket_range, bucket_seconds_for
from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.crypto import encrypt_secret
from app.database import get_db
from app.demo_data import is_demo_address
from app.models import Alert, Switch, SwitchPort, User, WifiAp, WifiClient, WifiController, WifiSample
from app.wifi.health import get_settings, is_fresh, problems
from app.wifi.sync import KIND, collect, colon, forget_session

router = APIRouter(prefix="/api/wifi", tags=["wifi"])

MAX_CLIENTS = 300


class ControllerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    username: str = Field(min_length=1, max_length=120)
    password: Optional[str] = Field(default=None, max_length=300)
    enabled: bool = True

    @field_validator("host")
    @classmethod
    def _host(cls, v: str) -> str:
        v = v.strip()
        if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?|[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*", v):
            raise ValueError("informe só o IP ou o nome do servidor, sem https:// nem porta")
        return v


class SettingsIn(BaseModel):
    interval_seconds: int = Field(ge=30, le=3600)
    offline_minutes: int = Field(ge=0, le=1440)
    offline_severity: Literal["warning", "critical"]
    busy_pct: int = Field(ge=1, le=100)
    retries_pct: int = Field(ge=1, le=100)
    max_clients: int = Field(ge=1, le=1000)
    weak_signal_dbm: int = Field(ge=-100, le=-30)
    weak_clients: int = Field(ge=1, le=1000)


def _get(db: Session, controller_id: int) -> WifiController:
    row = db.get(WifiController, controller_id)
    if row is None:
        raise HTTPException(404, "Controlador não encontrado")
    return row


def _overview(db: Session, user: User) -> dict:
    s, now, admin = get_settings(db), datetime.utcnow(), user.role == "admin"
    controllers = db.query(WifiController).order_by(WifiController.name, WifiController.id).all()
    fresh = {c.id: is_fresh(c, s, now) for c in controllers}
    names = {c.id: c.name for c in controllers}
    switches = {i: (name, status) for i, name, status in db.query(Switch.id, Switch.name, Switch.status)}
    rows = db.query(WifiAp).order_by(WifiAp.name, WifiAp.id).all()
    ports = {(i, name): status for i, name, status in db.query(SwitchPort.switch_id, SwitchPort.name, SwitchPort.status).filter(SwitchPort.switch_id.in_({a.switch_id for a in rows if a.switch_id}))}
    parents = {(a.controller_id, a.mac): a.name for a in rows}
    wrong = problems(db, now)
    aps = [
        {
            "id": a.id, "name": a.name, "mac": colon(a.mac), "model": a.model, "version": a.version, "ip": a.ip, "site": a.site, "controller": names[a.controller_id],
            # What the controller last said is not the state of now.
            "state": a.state if fresh[a.controller_id] else "unknown", "offline_since": a.offline_since,
            "uptime": a.uptime, "clients": a.clients, "satisfaction": a.satisfaction, "cpu_pct": a.cpu_pct, "mem_pct": a.mem_pct,
            "mesh": a.mesh, "parent": parents.get((a.controller_id, a.parent_mac)) if a.mesh else None,
            "switch_id": a.switch_id, "switch_name": switches[a.switch_id][0] if a.switch_id in switches else None, "switch_port": a.switch_port,
            "port_status": ports.get((a.switch_id, a.switch_port)),
            "radios": a.radios, "problems": [p.text for p in wrong.get(a.id, [])],
        }
        for a in rows
    ]
    live = [a for a in aps if a["state"] != "unknown"]
    return {
        "controllers": [
            {
                "id": c.id, "name": c.name, "host": c.host, "port": c.port, "enabled": c.enabled, "version": c.version, "read_only": c.read_only, "clients_read": c.clients_read,
                "paused": c.paused, "last_ok_at": c.last_ok_at, "last_error": c.last_error, "fresh": fresh[c.id], "demo": is_demo_address(c.host),
            } | ({"username": c.username, "fingerprint": c.fingerprint} if admin else {})
            for c in controllers
        ],
        "totals": {
            "aps": len(aps), "online": sum(a["state"] == "online" for a in live), "offline": sum(a["state"] == "offline" for a in live), "unknown": len(aps) - len(live),
            "clients": sum(a["clients"] or 0 for a in live), "with_problems": sum(bool(a["problems"]) for a in live),
        },
        "aps": aps,
        "settings": {f: getattr(s, f) for f in SettingsIn.model_fields},
    }


def _client_out(c: WifiClient, ap_name: str) -> dict:
    return {f: getattr(c, f) for f in ("id", "ap_id", "name", "ip", "ssid", "band", "channel", "signal", "vlan", "satisfaction", "uptime")} | {"mac": colon(c.mac), "ap": ap_name}


@router.get("")
def overview(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _overview(db, user)


@router.get("/clients")
def clients(q: str = Query("", max_length=120), ap_id: Optional[int] = None, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(WifiClient, WifiAp.name).join(WifiAp)
    if ap_id is not None:
        rows = rows.filter(WifiClient.ap_id == ap_id)
    if text := q.strip():
        match = [f.icontains(text, autoescape=True) for f in (WifiClient.name, WifiClient.ip, WifiClient.ssid, WifiAp.name)]
        if digits := re.sub(r"[:.\- ]", "", text.lower()):
            match.append(WifiClient.mac.contains(digits, autoescape=True))
        rows = rows.filter(or_(*match))
    return {"total": rows.count(), "clients": [_client_out(c, name) for c, name in rows.order_by(WifiClient.signal.asc().nulls_last(), WifiClient.id).limit(MAX_CLIENTS)]}


@router.get("/aps/{ap_id}/history")
def history(ap_id: int, hours: int = Query(24, ge=1, le=720), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    if db.get(WifiAp, ap_id) is None:
        raise HTTPException(404, "AP não encontrado")
    now, size = datetime.utcnow(), bucket_seconds_for(hours)
    since, m = now - timedelta(hours=hours), WifiSample
    bucket = _bucket_col(m.recorded_at, size)
    points = {t: {"t": t} for t in _bucket_range(since, now, size)}
    bands = set()
    for t, band, clients_avg, busy, retries in db.query(bucket, m.band, func.avg(m.clients), func.avg(m.busy_pct), func.avg(m.retries_pct)).filter(m.ap_id == ap_id, m.recorded_at >= since).group_by(bucket, m.band):
        if t in points:
            bands.add(band)
            for key, value in (("clients", clients_avg), ("busy", busy), ("retries", retries)):
                points[t][f"{key}_{band}"] = None if value is None else round(float(value), 1)
    return {"bucket_seconds": size, "bands": sorted(bands, key=float), "series": list(points.values())}


def _same_place(db: Session, payload: ControllerIn, but: Optional[int] = None) -> None:
    if db.query(WifiController).filter(WifiController.host == payload.host, WifiController.port == payload.port, WifiController.id != (but or 0)).first():
        raise HTTPException(409, "Já existe um controlador com este endereço")


@router.post("/controllers", status_code=201)
def add_controller(payload: ControllerIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if not payload.password:
        raise HTTPException(422, "Informe a senha")
    _same_place(db, payload)
    row = WifiController(**payload.model_dump(exclude={"password"}), password=encrypt_secret(payload.password))
    db.add(row)
    db.commit()
    log_event(level="info", source="wifi", message=f"{user.username} cadastrou o controlador {row.name}.")
    collect(row.id)
    db.expire_all()
    return _overview(db, user)


@router.put("/controllers/{controller_id}")
def update_controller(controller_id: int, payload: ControllerIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, controller_id)
    _same_place(db, payload, controller_id)
    if (row.host, row.port) != (payload.host, payload.port):
        if not payload.password:
            raise HTTPException(422, "Digite a senha para mudar o endereço")  # it would go to another server
        row.fingerprint = None
    for key, value in payload.model_dump(exclude={"password"}).items():
        setattr(row, key, value)
    if payload.password:
        row.password = encrypt_secret(payload.password)
    row.paused = False
    db.commit()
    forget_session(controller_id)
    if row.enabled:
        collect(controller_id)
    db.expire_all()
    return _overview(db, user)


@router.post("/controllers/{controller_id}/collect")
def collect_now(controller_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, controller_id)
    if not row.enabled:
        raise HTTPException(409, "A coleta deste controlador está desligada")
    db.commit()
    collect(controller_id)
    db.expire_all()
    return _overview(db, user)


@router.post("/controllers/{controller_id}/accept-certificate")
def accept_certificate(controller_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, controller_id)
    row.fingerprint = None
    db.commit()
    log_event(level="warning", source="wifi", message=f"{user.username} aceitou um novo certificado do controlador {row.name}.")
    forget_session(controller_id)
    collect(controller_id)
    db.expire_all()
    return _overview(db, user)


@router.delete("/controllers/{controller_id}")
def remove_controller(controller_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _get(db, controller_id)
    name = row.name
    for alert in db.query(Alert).filter(Alert.kind == KIND, Alert.ended_at.is_(None)):
        if alert.evidence.get("controller_id") == controller_id:
            alert.ended_at = datetime.utcnow()
    db.delete(row)
    db.commit()
    forget_session(controller_id)
    log_event(level="info", source="wifi", message=f"{user.username} removeu o controlador {name}.")
    return _overview(db, user)


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = get_settings(db)
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    db.commit()
    return _overview(db, user)
