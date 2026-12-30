import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.flows.inventory import NetworkNames
from app.flows.names import dns_settings, host_names
from app.diagnostics.settings import get_settings as diagnostic_settings
from app.models import ToolSettings, User
from app.tools import lookup, traceroute
from app.tools.connect import run_tests
from app.tools.targets import MAX_HOSTS, MAX_TESTS, forbidden, parse_hosts, parse_ports, valid_host

router = APIRouter(prefix="/api/tools", tags=["tools"])

LOG_AGAIN = 600  # seconds; a test repeating every few seconds is one line in the log
_logged: dict[tuple, float] = {}
_traces = threading.BoundedSemaphore(3)


class SettingsIn(BaseModel):
    external_lookups: bool
    analysts_can_test: bool


class TestIn(BaseModel):
    hosts: str = Field(max_length=20_000)
    ports: str = Field(default="", max_length=500)
    mode: Literal["tcp", "ping", "both"] = "tcp"
    timeout: float = Field(default=1.5, ge=0.5, le=5)
    tls: bool = False


class TraceIn(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    mode: Literal["mtr", "traceroute"] = "mtr"
    count: int = Field(default=5, ge=1, le=20)
    max_hops: int = Field(default=20, ge=1, le=30)


def get_settings(db: Session) -> ToolSettings:
    row = db.get(ToolSettings, 1)
    if row is None:
        row = ToolSettings(id=1)
        db.add(row)
        db.commit()
    return row


def _out(row: ToolSettings) -> dict:
    return {"external_lookups": row.external_lookups, "analysts_can_test": row.analysts_can_test}


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _out(get_settings(db))


@router.put("/settings")
def save_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = get_settings(db)
    if payload.external_lookups != row.external_lookups:
        log_event(level="info", source="tools", message=f"{user.username} {'autorizou' if payload.external_lookups else 'desligou'} consultas a serviços externos")
    row.external_lookups, row.analysts_can_test = payload.external_lookups, payload.analysts_can_test
    db.commit()
    return _out(row)


@router.post("/connect")
def connect(payload: TestIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Streams one JSON per line. Changes nothing, so readers may use it too."""
    if user.role != "admin" and not get_settings(db).analysts_can_test:
        raise HTTPException(403, "O administrador desligou os testes para analistas")
    try:
        targets, ports = parse_hosts(payload.hosts), parse_ports(payload.ports)
    except ValueError as exc:
        raise HTTPException(422, str(exc).capitalize())
    if not targets:
        raise HTTPException(422, "Informe pelo menos um destino")
    hosts: dict[str, list[int]] = {}
    for host, port in targets:
        own = hosts.setdefault(host, [])
        if payload.mode != "ping":
            own.extend(p for p in ([port] if port else ports) if p not in own)
    if payload.mode != "ping" and any(not p for p in hosts.values()):
        raise HTTPException(422, "Informe as portas")
    ping = payload.mode != "tcp"
    total = sum(map(len, hosts.values())) + (len(hosts) if ping else 0)
    if len(hosts) > MAX_HOSTS or total > MAX_TESTS:
        raise HTTPException(422, f"São {len(hosts)} destinos e {total} testes. O limite é {MAX_HOSTS} destinos e {MAX_TESTS} testes por vez")

    key, now = (user.username, payload.mode, tuple(sorted(hosts)), payload.ports), time.time()
    if now - _logged.get(key, 0) > LOG_AGAIN:
        for old in [k for k, at in _logged.items() if now - at > LOG_AGAIN]:
            del _logged[old]
        _logged[key] = now
        names = ", ".join(list(hosts)[:5]) + (f" e mais {len(hosts) - 5}" if len(hosts) > 5 else "")
        log_event(level="info", source="tools", message=f"{user.username} testou {names} ({total} testes)")
    return StreamingResponse(run_tests(hosts, ping, payload.timeout, payload.tls), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


@router.post("/traceroute")
def trace(payload: TraceIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role != "admin" and not get_settings(db).analysts_can_test:
        raise HTTPException(403, "O administrador desligou os testes para analistas")
    host = payload.host.strip()
    if not valid_host(host):
        raise HTTPException(422, "Destino inválido")
    count = payload.count if payload.mode == "mtr" else 3
    if not _traces.acquire(blocking=False):
        raise HTTPException(429, "Já há testes de caminho em andamento. Tente em alguns segundos")
    try:
        ip = _answer(lambda: traceroute.resolve(host))
        answers = traceroute.probe(ip, count, payload.max_hops)
    except PermissionError:
        raise HTTPException(503, "O servidor não tem permissão para enviar pacotes ICMP")
    finally:
        _traces.release()
    log_event(level="info", source="tools", message=f"{user.username} testou o caminho até {host}")
    out = traceroute.summarize(ip, answers, count, diagnostic_settings(db).loss_warn_pct)
    names, networks = host_names(db, [h["ip"] for h in out["hops"]]), NetworkNames(db)
    for h in out["hops"]:
        network = networks.find(h["ip"]) if h["ip"] else None
        inside = bool(h["ip"]) and forbidden(h["ip"])
        h["name"] = "Rede interna deste servidor" if inside else names.get(h["ip"])
        h["network"] = network["name"] if network else None
    return {"target": host, "ip": ip, "mode": payload.mode, "sent": count, **out}


def _answer(work):
    try:
        return work()
    except lookup.NotAllowed as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except LookupError as exc:
        raise HTTPException(502, str(exc))


@router.get("/dns")
def dns_query(q: str = Query(min_length=1, max_length=300), type: Literal[lookup.TYPES + ("ALL",)] = "A", server: str = Query("system", max_length=45), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    configured, external = dns_settings(db).servers, get_settings(db).external_lookups
    return _answer(lambda: lookup.dns_lookup(q, type, server, configured, external))


@router.get("/whois")
def whois(q: str = Query(min_length=1, max_length=300), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    configured, external = dns_settings(db).servers, get_settings(db).external_lookups
    out = _answer(lambda: lookup.whois_lookup(q, configured, external))
    network = NetworkNames(db).find(out["ip"])
    return {**out, "known_name": host_names(db, [out["ip"]]).get(out["ip"]), "known_network": network["name"] if network else None}
