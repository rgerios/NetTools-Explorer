import ipaddress
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.analytics.flows import Scope, build_flow_overview
from app.auth import get_current_user
from app.database import get_db
from app.flows.exporters import switches_by_agent
from app.models import SflowInterface, User

router = APIRouter(prefix="/api/flows", tags=["flows"])

MAX_HOURS = 2160


def _ip(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        raise HTTPException(status_code=400, detail="IP inválido")


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value and value.tzinfo else value


@router.get("/overview")
def flows_overview(
    hours: int = Query(24, ge=1, le=MAX_HOURS),
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    compare: Literal["previous", "day", "week"] = "previous",
    switch_id: Optional[int] = None,
    interface_id: Optional[int] = None,
    direction: Literal["in", "out", "both"] = "both",
    site_id: Optional[int] = None,
    vlan: Optional[int] = Query(None, ge=0, le=4095),
    service: Optional[str] = Query(None, pattern=r"^(app-\d{1,9}|(\d{1,3}|None)-(\d{1,5}|None))$"),
    ip: Optional[str] = None,
    peer: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    start, end = _utc(start), _utc(end)
    if (start is None) != (end is None):
        raise HTTPException(status_code=400, detail="Informe o início e o fim do período")
    if start and not timedelta(0) < end - start <= timedelta(hours=MAX_HOURS):
        raise HTTPException(status_code=400, detail="Período inválido")
    interface = db.get(SflowInterface, interface_id) if interface_id else None
    if interface_id and interface is None:
        raise HTTPException(status_code=404, detail="Link não encontrado")
    scope = Scope(switch_id, interface, direction, site_id, vlan, service, _ip(ip), _ip(peer))
    try:
        return build_flow_overview(db, hours, scope, start, end, compare)
    except ValueError:
        raise HTTPException(status_code=404, detail="Aplicação não encontrada")


@router.get("/links")
def links(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Interfaces that can be picked, links between equipment first."""
    switches = switches_by_agent(db)
    order = {"edge": 0, "internal": 1}
    rows = [
        {
            "id": i.id,
            "name": i.name or f"Interface {i.if_index}",
            "switch_id": getattr(switches.get(i.agent_ip), "id", None),
            "switch_name": getattr(switches.get(i.agent_ip), "name", i.agent_ip),
            "uplink": i.role in order,
        }
        for i in sorted(db.query(SflowInterface), key=lambda i: (order.get(i.role, 2), i.if_index))
    ]
    return sorted(rows, key=lambda r: r["switch_name"])
