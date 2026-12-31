"""Looks for servers in a range of the network, with the credentials a person
chose. Nothing enters the application before that person confirms it.

A password is only sent to who first answered like the kind of system it is
for, one login at a time, and an account refused a few times in a row is left
alone: otherwise a wrong password would lock it everywhere."""

import ipaddress
import logging
import re
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, NamedTuple, Optional

from sqlalchemy.orm import Session

from app.applog import log_event
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import Firewall, ServerCredential, ServerScan, ServerScanHit, ServerSource, Switch
from app.remote import Link, LoginError, RemoteError
from app.servers import redfish
from app.servers.reading import Reading
from app.servers.sync import KINDS, access_with
from app.tools.targets import forbidden

logger = logging.getLogger(__name__)

MAX_ADDRESSES = 1024
WORKERS = 32
PROBE_SECONDS = 2
_cancel: dict[int, threading.Event] = {}


class Door(NamedTuple):
    host: str
    kind: str  # of the source it would become
    port: int


def parse_targets(text: str) -> list[str]:
    """"10.0.0.0/24, 10.0.1.5-10.0.1.40, 10.0.2.8" """
    out: dict[str, None] = {}
    for item in (i.strip() for i in re.split(r"[,;\s]+", re.sub(r"\s*-\s*", "-", text.strip()))):
        if not item:
            continue
        try:
            if "-" in item:
                first, last = item.split("-", 1)
                a = ipaddress.ip_address(first)
                b = ipaddress.ip_address(last if "." in last or ":" in last else first.rsplit(".", 1)[0] + "." + last)
                if a.version != b.version or a > b:
                    raise ValueError
                size, found = int(b) - int(a) + 1, (type(a)(n) for n in range(int(a), int(b) + 1))
            else:
                net = ipaddress.ip_network(item, strict=False)
                size, found = net.num_addresses, net.hosts()
        except (ValueError, TypeError) as exc:
            raise ValueError(f"faixa inválida: {item[:60]}") from exc
        if size > MAX_ADDRESSES + 2 or len(out) + size > MAX_ADDRESSES + 2:
            raise ValueError(f"a varredura vai até {MAX_ADDRESSES} endereços por vez. Divida a faixa")
        out.update((str(ip), None) for ip in found)
    good = [ip for ip in out if not forbidden(ip) and not is_demo_address(ip)]
    if not good:
        raise ValueError("nenhum endereço que possa ser varrido")
    return good


def _ssh_banner(host: str) -> Optional[str]:
    try:
        with socket.create_connection((host, 22), timeout=PROBE_SECONDS) as s:
            s.settimeout(PROBE_SECONDS)
            line = s.recv(255).decode("latin-1", "replace")
            return line if line.startswith("SSH-") else None
    except OSError:
        return None


def _page(host: str, port: int, path: str) -> bytes:
    link = Link(host, port, timeout=PROBE_SECONDS)
    try:
        status, content, _ = link.send("GET", path)
        return content[:200_000] if status == 200 else b""
    except RemoteError:
        return b""
    finally:
        link.close()


def doors(host: str, kinds: set[str]) -> list[Door]:
    """What this address looks like, without sending any password."""
    out = []
    if "ssh" in kinds and (banner := _ssh_banner(host)):
        out.append(Door(host, "windows" if "windows" in banner.lower() else "linux", 22))
    if "proxmox" in kinds and b"Proxmox" in _page(host, 8006, "/"):
        out.append(Door(host, "proxmox", 8006))
    if "vmware" in kinds and b"urn:vim25" in _page(host, 443, "/sdk/vimServiceVersions.xml"):
        out.append(Door(host, "esxi", 443))
    if "redfish" in kinds and redfish.identify(host, 443, PROBE_SECONDS):
        out.append(Door(host, "redfish", 443))
    return out


def _account(c: ServerCredential) -> str:
    """The same user in two credentials is one account to lock."""
    return re.sub(r"^.*\\|@.*$", "", (c.username or f"#{c.id}").lower())


def _found(door: Door, credential_id: int, reading: Reading, device: Optional[str]) -> dict[str, Any]:
    m = reading.machines[0]
    kind = "vcenter" if door.kind == "esxi" and sum(x.kind == "host" for x in reading.machines) > 1 else door.kind
    detail = f"{len(reading.machines)} máquinas" if len(reading.machines) > 1 else None
    return {"kind": kind, "credential_id": credential_id, "status": "found", "device": device, "fingerprint": reading.fingerprint or None, "name": m.name[:120], "os": (m.os or "")[:160] or None,
            "model": " ".join(x for x in (m.manufacturer, m.model) if x)[:250] or None, "detail": detail}


def _snmp(host: str, credentials: list[ServerCredential]) -> Optional[dict[str, Any]]:
    """There is no way to ask who it is before: the question already takes the community."""
    door = Door(host, "snmp", KINDS["snmp"].port)
    for c in credentials:
        try:
            hit = _found(door, c.id, KINDS["snmp"].read(access_with(c, host, door.port, device="server")), "server")
        except RemoteError:
            continue
        try:
            return _found(door, c.id, KINDS["snmp"].read(access_with(c, host, door.port, device="ups")), "ups")
        except RemoteError:
            return hit  # it is not a UPS
    return None


def _login(door: Door, credentials: list[ServerCredential], refused: dict[str, int], limit: int) -> dict[str, Any]:
    tried = 0
    for c in credentials:
        account = _account(c)
        if refused.get(account, 0) >= limit:
            continue
        tried += 1
        try:
            reading = KINDS[door.kind].read(access_with(c, door.host, door.port))
            refused[account] = 0
            return _found(door, c.id, reading, None)
        except LoginError:
            refused[account] = refused.get(account, 0) + 1
        except RemoteError as exc:
            # It let us in or broke before that: another password changes nothing.
            return {"status": "error", "detail": str(exc)[:300], "credential_id": c.id}
    if not tried:
        return {"status": "untried", "detail": "Não testado: as contas escolhidas chegaram ao limite de recusas seguidas."}
    return {"status": "refused", "detail": "Nenhuma das credenciais testadas foi aceita."}


def _run(scan_id: int, hosts: list[str], stop: threading.Event) -> None:
    db = SessionLocal()
    try:
        scan = db.get(ServerScan, scan_id)
        limit = scan.max_refusals
        credentials = db.query(ServerCredential).filter(ServerCredential.id.in_(scan.credential_ids)).order_by(ServerCredential.name).all()
        by_kind: dict[str, list[ServerCredential]] = {}
        for c in credentials:
            by_kind.setdefault(c.kind, []).append(c)
        # The network equipment also answers SSH, and is not a server.
        skip = {ip for (ip,) in db.query(Switch.ip_address)} | {ip for (ip,) in db.query(Firewall.source_ip)}
        known = {(s.host, KINDS[s.kind].credential) for s in db.query(ServerSource)}
        hosts = [h for h in hosts if h not in skip]
        for c in credentials:
            db.expunge(c)  # used by the threads, away from this session
        db.commit()

        def save(door: Door, **values: Any) -> None:
            db.add(ServerScanHit(scan_id=scan_id, **({"host": door.host, "kind": door.kind, "port": door.port} | values)))

        def advance(message: Optional[str], total: Optional[int] = None) -> None:
            scan = db.get(ServerScan, scan_id)
            scan.done, scan.message = scan.done + 1, message
            scan.total = total or scan.total
            db.commit()

        def look(host: str) -> tuple[str, list[Door], Optional[dict[str, Any]]]:
            if stop.is_set():
                return host, [], None
            wanted = [c for c in by_kind.get("snmp", []) if (host, "snmp") not in known]
            return host, doors(host, set(by_kind)), _snmp(host, wanted) if wanted else None

        scan = db.get(ServerScan, scan_id)
        scan.total = len(hosts)
        db.commit()
        found: list[Door] = []
        with ThreadPoolExecutor(WORKERS) as pool:
            for host, open_doors, snmp in pool.map(look, hosts):
                for d in open_doors:
                    if (d.host, KINDS[d.kind].credential) in known:
                        save(d, status="known", detail="Já está cadastrado como fonte.")
                    else:
                        found.append(d)
                if snmp:
                    save(Door(host, "snmp", KINDS["snmp"].port), **snmp)
                advance("Procurando quem responde")
        refused: dict[str, int] = {}
        for n, d in enumerate(found, 1):
            if stop.is_set():
                break
            save(d, **_login(d, by_kind[KINDS[d.kind].credential], refused, limit))
            advance(f"Testando acesso {n} de {len(found)}", len(hosts) + len(found))
        scan = db.get(ServerScan, scan_id)
        scan.status, scan.finished_at, scan.message = "cancelled" if stop.is_set() else "done", datetime.utcnow(), None
        db.commit()
    except Exception as exc:
        logger.exception("server scan failed")
        db.rollback()
        scan = db.get(ServerScan, scan_id)
        if scan:
            scan.status, scan.finished_at, scan.message = "failed", datetime.utcnow(), f"Erro inesperado ({type(exc).__name__})."
            db.commit()
    finally:
        _cancel.pop(scan_id, None)
        db.close()


def start(db: Session, targets: str, credential_ids: list[int], max_refusals: int, username: str) -> ServerScan:
    hosts = parse_targets(targets)
    scan = ServerScan(created_by=username, targets=targets.strip()[:500], credential_ids=credential_ids, max_refusals=max_refusals, status="running", total=len(hosts), done=0)
    db.add(scan)
    db.commit()
    log_event(level="info", source="servers", message=f"{username} iniciou uma varredura de servidores em {scan.targets} ({len(hosts)} endereços).")
    stop = _cancel[scan.id] = threading.Event()
    threading.Thread(target=_run, args=(scan.id, hosts, stop), daemon=True, name=f"scan-{scan.id}").start()
    return scan


def cancel(scan_id: int) -> None:
    if stop := _cancel.get(scan_id):
        stop.set()


def recover_scans() -> None:
    """A scan does not survive the restart of the application."""
    db = SessionLocal()
    try:
        db.query(ServerScan).filter(ServerScan.status == "running").update({"status": "failed", "finished_at": datetime.utcnow(), "message": "Interrompida: a aplicação reiniciou."})
        db.commit()
    finally:
        db.close()
