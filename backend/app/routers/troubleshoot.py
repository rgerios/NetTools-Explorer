"""Search of equipment, path between switches, VLANs and configurations.
Everything here only reads."""

import difflib

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics.paths import Network
from app.applog import log_event
from app.auth import get_current_user
from app.collectors.config_secrets import hide_secrets
from app.collectors.port_help import commands, parse_counters
from app.collectors.switch_collector import fetch_port_detail
from app.database import get_db
from app.models import Site, Switch, SwitchConfigSnapshot, SwitchPort, User

router = APIRouter(prefix="/api/switches", tags=["troubleshoot"])
HITS = 40  # lines shown of each switch


@router.get("/macs/search")
def search_macs(q: str = Query("", max_length=120), edge_only: bool = False, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return Network(db).search(q, edge_only, 200)


@router.get("/path-trace")
def path_trace(source: str = Query(alias="from", min_length=1, max_length=120), to: str = Query(min_length=1, max_length=120), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    try:
        return Network(db).trace(source, to)
    except LookupError as exc:
        raise HTTPException(404, str(exc))


@router.get("/vlans/explorer")
def vlan_explorer(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return Network(db).vlan_report()


def _latest(db: Session, ids: list[int] | None = None) -> dict[int, SwitchConfigSnapshot]:
    s = SwitchConfigSnapshot
    newest = db.query(s.switch_id, func.max(s.snapshot_date).label("day")).group_by(s.switch_id).subquery()
    rows = db.query(s).join(newest, (s.switch_id == newest.c.switch_id) & (s.snapshot_date == newest.c.day))
    return {r.switch_id: r for r in (rows.filter(s.switch_id.in_(ids)) if ids is not None else rows)}


@router.get("/configs/search")
def search_configs(q: str = Query(min_length=2, max_length=200), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    text = q.strip().lower()
    if len(text) < 2:
        raise HTTPException(422, "Digite pelo menos 2 caracteres")
    sites, latest, results = {s.id: s.name for s in db.query(Site)}, _latest(db), []
    for sw in db.query(Switch).order_by(Switch.name):
        snap = latest.get(sw.id)
        if snap is None:
            continue
        lines = snap.raw_config.splitlines()
        # Hidden before searching, or guesses would find out a password.
        if user.role != "admin":
            lines = hide_secrets(lines)
        hits = [{"line_number": n, "text": line} for n, line in enumerate(lines, 1) if text in line.lower()]
        if hits:
            results.append({
                "switch_id": sw.id, "switch_name": sw.name, "switch_ip": sw.ip_address, "site_name": sites.get(sw.site_id, "Sem localidade"),
                "snapshot_date": snap.snapshot_date, "count": len(hits), "hits": hits[:HITS],
            })
    return {"query": q.strip(), "searched": len(latest), "total_switches": len(results), "total_matches": sum(r["count"] for r in results), "results": results}


@router.get("/configs/compare")
def compare_configs(left_id: int, right_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sides, latest = [db.get(Switch, i) for i in (left_id, right_id)], _latest(db, [left_id, right_id])
    if None in sides:
        raise HTTPException(404, "Switch não encontrado")
    for sw in sides:
        if sw.id not in latest:
            raise HTTPException(404, f"{sw.name} ainda não tem configuração guardada")
    left, right = (latest[sw.id].raw_config.splitlines() for sw in sides)
    codes = difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
    if user.role != "admin":
        left, right = hide_secrets(left), hide_secrets(right)
    lines = []
    for op, i1, i2, j1, j2 in codes:
        if op == "equal":
            lines += [{"op": "ctx", "text": x} for x in left[i1:i2]]
        else:
            lines += [{"op": "del", "text": x} for x in left[i1:i2]] + [{"op": "add", "text": x} for x in right[j1:j2]]
    return {
        **{k: {"id": sw.id, "name": sw.name, "model": sw.model, "date": latest[sw.id].snapshot_date} for k, sw in zip(("left", "right"), sides)},
        "added": sum(x["op"] == "add" for x in lines), "removed": sum(x["op"] == "del" for x in lines), "lines": lines,
    }


def _port(db: Session, switch_id: int, port_id: int) -> tuple[Switch, SwitchPort]:
    port = db.query(SwitchPort).filter(SwitchPort.id == port_id, SwitchPort.switch_id == switch_id).first()
    if port is None:
        raise HTTPException(404, "Porta não encontrada")
    return db.get(Switch, switch_id), port


@router.get("/{switch_id}/ports/{port_id}/counters")
def port_counters(switch_id: int, port_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    sw, port = _port(db, switch_id, port_id)
    try:
        output = fetch_port_detail(sw, port.name)
    except Exception as exc:
        log_event(level="error", source="port_live_detail", switch_id=sw.id, message=f"Falha ao ler contadores da porta {port.name} em {sw.name} ({sw.ip_address}): {exc}")
        raise HTTPException(502, f"Falha ao ler os contadores: {exc}")
    counters = parse_counters(output)
    if counters is None:
        raise HTTPException(422, "Os contadores deste modelo não foram reconhecidos. Use a saída completa, abaixo")
    return counters


@router.get("/{switch_id}/ports/{port_id}/remediation")
def port_commands(switch_id: int, port_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    sw, port = _port(db, switch_id, port_id)
    return commands(sw.vendor, port)
