"""Keeps the servers up to date and joins what each source says of the same one."""

import asyncio
import json
import logging
import re
import threading
from collections import defaultdict
from dataclasses import asdict, fields
from datetime import datetime, timedelta
from typing import Any, Callable, NamedTuple, Optional

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.applog import log_event
from app.crypto import decrypt_secret, encrypt_secret
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import Datastore, Machine, MachineInfo, MachineSample, ServerCredential, ServerSettings, ServerSource
from app.remote import LoginError, RemoteError
from app.servers import proxmox, redfish, snmp, ssh, vmware
from app.servers.reading import Access, MachineData, Reading, addresses

logger = logging.getLogger(__name__)

TICK_SECONDS = 15
AT_ONCE = 8


class Kind(NamedTuple):
    label: str
    credential: str
    port: int
    read: Callable[[Access], Reading]
    rank: int  # who names the server when two sources have it


KINDS = {
    "vcenter": Kind("VMware vCenter", "vmware", 443, vmware.read, 0),
    "esxi": Kind("VMware ESXi", "vmware", 443, vmware.read, 1),
    "proxmox": Kind("Proxmox VE", "proxmox", 8006, proxmox.read, 0),
    "linux": Kind("Linux (SSH)", "ssh", 22, ssh.read_linux, 2),
    "windows": Kind("Windows (SSH)", "ssh", 22, ssh.read_windows, 2),
    "snmp": Kind("SNMP", "snmp", 161, snmp.read, 3),
    "redfish": Kind("iDRAC, iLO e outras placas (Redfish)", "redfish", 443, redfish.read, 4),
}
# A machine that is off tells less: what was known stays.
_KEEP = ("annotation", "macs", "ips", "os", "kernel", "hostname", "disks", "services", "ports", "programs", "serial", "model", "manufacturer", "guest_tools", "parts")
_FIELDS = [f.name for f in fields(MachineData) if f.name != "key"]
_SIZES = {c.name: c.type.length for c in Machine.__table__.columns if isinstance(c.type, String) and c.type.length}

_locks: dict[int, threading.Lock] = defaultdict(threading.Lock)
_linking = threading.Lock()


def get_settings(db: Session) -> ServerSettings:
    if db.get(ServerSettings, 1) is None:
        db.execute(insert(ServerSettings).values(id=1).on_conflict_do_nothing())
        db.commit()
    return db.get(ServerSettings, 1)


def is_fresh(src: ServerSource, s: ServerSettings, now: datetime) -> bool:
    if is_demo_address(src.host):
        return True
    return src.enabled and src.last_ok_at is not None and now - src.last_ok_at <= max(timedelta(minutes=3 * s.interval_minutes), timedelta(minutes=15))


# --- credentials ---


def pack(secrets: dict[str, Optional[str]]) -> str:
    return encrypt_secret(json.dumps({k: v for k, v in secrets.items() if v}))


def access_with(c: ServerCredential, host: str, port: int, fingerprint: Optional[str] = None, device: Optional[str] = None) -> Access:
    secrets = json.loads(decrypt_secret(c.secret))
    extra = {**(c.options or {}), **{k: secrets.get(k) for k in ("auth_password", "priv_password")}, "device": device} if c.kind == "snmp" else {}
    return Access(host=host, port=port, username=c.username, password=secrets.get("password"), snmp=extra, fingerprint=fingerprint)


# --- the same server, seen by two sources ---


def _digits(uuid: Optional[str]) -> list[str]:
    """Also with the first three groups turned around, as some systems show it."""
    u = re.sub(r"[^0-9a-f]", "", (uuid or "").lower())
    if len(u) != 32 or len(set(u)) < 4:
        return []
    turned = "".join("".join(reversed(re.findall("..", u[a:b]))) for a, b in ((0, 8), (8, 12), (12, 16))) + u[16:]
    return [u, turned]


def _may_be(child: str, root: str) -> bool:
    """An ESXi that runs as a VM has the MAC of the VM, and is another thing."""
    if "ups" in (child, root):
        return False
    guests = ("vm", "container")
    return child == root or child == "server" or root == "server" or (child in guests and root in guests)


def link(db: Session) -> None:
    # Two sources finishing together would each point to the other.
    db.flush()
    sources = {s.id: s for s in db.query(ServerSource)}
    machines = sorted(db.query(Machine), key=lambda m: (m.gone_at is not None, KINDS[sources[m.source_id].kind].rank, m.id))
    roots: dict[str, set[int]] = defaultdict(set)
    by_id = {m.id: m for m in machines}
    for m in machines:
        host = sources[m.source_id].host
        strong = [f"mac/{x}" for x in m.macs] + [f"uuid/{x}" for x in _digits(m.uuid)] + ([f"serial/{m.serial.lower()}"] if m.serial else [])
        # The address that was typed to read it: only of the server itself.
        weak = [f"ip/{host}"] if m.key == "self" else []
        root = None
        for keys in (strong, weak):
            found = {r for k in keys for r in roots[k] if _may_be(m.kind, by_id[r].kind) and (by_id[r].source_id != m.source_id or m.gone_at)}
            if len(found) == 1:
                root = found.pop()
                break
        m.same_as_id = root
        for k in strong + ([f"ip/{ip}" for ip in m.ips] + weak if m.gone_at is None else []):
            roots[k].add(root or m.id)
    info = {i.machine_id: i for i in db.query(MachineInfo)}
    for m in machines:
        # What people wrote follows the server, also to another hypervisor.
        if m.same_as_id and m.id in info and m.same_as_id not in info:
            note = info.pop(m.id)
            note.machine_id = m.same_as_id
            info[m.same_as_id] = note


# --- reading ---


def _cut(name: str, value: Any) -> Any:
    size = _SIZES.get(name)
    return value[:size] if size and isinstance(value, str) else value


def _pct(used: Optional[int], total: Optional[int]) -> Optional[float]:
    return round(100 * used / total, 1) if used is not None and total else None


def fullest(disks: list[dict[str, Any]]) -> Optional[float]:
    return max((p for d in disks if (p := _pct(d.get("used"), d.get("total"))) is not None), default=None)


def store(db: Session, src: ServerSource, reading: Reading, now: datetime) -> None:
    rows = {m.key: m for m in db.query(Machine).filter(Machine.source_id == src.id)}
    found = {m.key[:160]: m for m in reading.machines}
    for key, data in found.items():
        if src.kind in ("linux", "windows", "snmp") and not data.ips:
            data.ips = addresses([src.host])  # it answered there
        row = rows.get(key)
        if row is None:
            row = rows[key] = Machine(source_id=src.id, key=key, first_seen=now)
            db.add(row)
        for f in _FIELDS:
            value = getattr(data, f)
            if value in (None, []) and data.state != "on" and f in _KEEP and row.id:
                continue
            setattr(row, f, _cut(f, value))
        row.gone_at = None
    limit = now - timedelta(days=get_settings(db).gone_days)
    noted = {i for (i,) in db.query(MachineInfo.machine_id)}
    for key, row in rows.items():
        if key in found:
            continue
        if row.gone_at is None:
            row.gone_at, row.state = now, "unknown"
        elif row.gone_at < limit and row.id not in noted:
            db.delete(row)
    db.flush()
    db.add_all(MachineSample(machine_id=rows[k].id, recorded_at=now, cpu_pct=m.cpu_pct, mem_pct=_pct(m.mem_used, m.mem_total), disk_pct=fullest(m.disks)) for k, m in found.items() if m.state in ("on", "maintenance"))
    stores = {d.key: d for d in db.query(Datastore).filter(Datastore.source_id == src.id)}
    seen = {s.key[:255]: s for s in reading.storages}
    for key in stores.keys() - seen.keys():
        db.delete(stores[key])
    for key, s in seen.items():
        row = stores.get(key)
        if row is None:
            row = Datastore(source_id=src.id)
            db.add(row)
        for f, value in asdict(s).items():
            setattr(row, f, value)
        row.key, row.name = key, s.name[:255]
    src.version, src.read_only, src.warnings = (reading.version or "")[:32] or src.version, reading.read_only, reading.warnings
    src.fingerprint = reading.fingerprint or src.fingerprint
    src.last_ok_at, src.last_error, src.paused = now, None, False


def collect(source_id: int) -> None:
    """Reads one source. What fails is written in its row."""
    with _locks[source_id]:
        db = SessionLocal()
        try:
            src = db.get(ServerSource, source_id)
            if src is None or is_demo_address(src.host):
                return
            src.last_try_at = datetime.utcnow()
            had_error, name, kind = src.last_error, src.name, src.kind
            where = (src.host, src.port)
            try:
                access = access_with(db.get(ServerCredential, src.credential_id), *where, src.fingerprint, src.device)
                db.commit()  # no transaction open while waiting for the network
                reading = KINDS[kind].read(access)
                with _linking:
                    src = db.get(ServerSource, source_id, populate_existing=True)
                    if src is None or (src.host, src.port) != where:
                        return
                    store(db, src, reading, datetime.utcnow())
                    link(db)
                    db.commit()
            except Exception as exc:
                db.rollback()
                known = isinstance(exc, RemoteError)
                if not known:
                    logger.exception("server reading failed")
                error = str(exc) if known else f"Erro inesperado na leitura ({type(exc).__name__})."
                src = db.get(ServerSource, source_id, populate_existing=True)
                if src is None:
                    return
                src.last_error, src.paused = error[:300], isinstance(exc, LoginError)
                db.commit()
                if error != had_error:
                    log_event(level="error", source="servers", message=f"Fonte {name}: {error}")
        finally:
            db.close()


def _due() -> list[int]:
    db = SessionLocal()
    try:
        wait, now = timedelta(minutes=get_settings(db).interval_minutes), datetime.utcnow()
        rows = db.query(ServerSource).filter(ServerSource.enabled.is_(True), ServerSource.paused.is_(False))
        return [s.id for s in rows if not is_demo_address(s.host) and (s.last_try_at is None or now - s.last_try_at >= wait)]
    finally:
        db.close()


async def step() -> None:
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(source_id: int) -> None:
        async with gate:
            await asyncio.to_thread(collect, source_id)

    await asyncio.gather(*(one(i) for i in await asyncio.to_thread(_due)))
    await asyncio.sleep(TICK_SECONDS)
