from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.collectors.switch_collector import collect_switch_data
from app.database import get_db
from app.models import MacEntry, Site, Switch, SwitchPort, User, Vlan
from app.schemas import SwitchCreate, SwitchDetailOut, SwitchOut, SwitchUpdate

router = APIRouter(prefix="/api/switches", tags=["switches"])


@router.get("", response_model=list[SwitchOut])
def list_switches(
    site_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Switch)
    if site_id is not None:
        q = q.filter(Switch.site_id == site_id)
    return q.order_by(Switch.name).all()


@router.post("", response_model=SwitchOut, status_code=201)
def create_switch(
    payload: SwitchCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    existing = db.query(Switch).filter(Switch.ip_address == payload.ip_address).first()
    if existing:
        raise HTTPException(status_code=400, detail="Switch com este IP já existe")
    sw = Switch(**payload.model_dump())
    db.add(sw)
    db.commit()
    db.refresh(sw)
    return sw


@router.get("/status/summary")
def switches_status_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    switches = db.query(Switch).order_by(Switch.name).all()
    sites = {s.id: s.name for s in db.query(Site).all()}
    result = []
    for sw in switches:
        total_ports = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id).count()
        up_ports = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id, SwitchPort.status == "up").count()
        uplinks = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id, SwitchPort.is_uplink.is_(True)).count()
        macs = db.query(MacEntry).filter(MacEntry.switch_id == sw.id).count()
        vlans = db.query(Vlan).filter(Vlan.switch_id == sw.id).count()
        result.append({
            "id": sw.id,
            "name": sw.name,
            "ip_address": sw.ip_address,
            "site_id": sw.site_id,
            "site_name": sites.get(sw.site_id, "Sem Localidade"),
            "vendor": sw.vendor,
            "protocol": sw.protocol,
            "status": sw.status,
            "last_collected_at": sw.last_collected_at,
            "total_ports": total_ports,
            "up_ports": up_ports,
            "uplinks": uplinks,
            "macs": macs,
            "vlans": vlans,
        })
    return result


@router.get("/topology")
def switches_topology(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    switches = db.query(Switch).all()
    sites = {s.id: {"name": s.name, "color": s.color} for s in db.query(Site).all()}
    nodes = [
        {
            "id": sw.id,
            "name": sw.name,
            "ip_address": sw.ip_address,
            "status": sw.status,
            "site_name": sites.get(sw.site_id, {}).get("name", "Geral"),
            "site_color": sites.get(sw.site_id, {}).get("color", "#10b981"),
        }
        for sw in switches
    ]
    uplink_ports = db.query(SwitchPort).filter(SwitchPort.is_uplink.is_(True)).all()
    sw_map = {sw.id: sw.name for sw in switches}
    edges = [
        {
            "source_id": p.switch_id,
            "source_name": sw_map.get(p.switch_id, f"SW-{p.switch_id}"),
            "local_port": p.name,
            "target_device": p.uplink_remote_device or "Uplink Externo",
            "remote_port": p.uplink_remote_port or "-",
            "status": p.status,
        }
        for p in uplink_ports
    ]
    return {"nodes": nodes, "edges": edges}


@router.get("/macs/search")
def search_macs(
    q: str = Query(..., min_length=2),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    results = (
        db.query(MacEntry, Switch.name, Switch.ip_address)
        .join(Switch, MacEntry.switch_id == Switch.id)
        .filter(MacEntry.mac_address.ilike(f"%{q}%"))
        .limit(100)
        .all()
    )
    return [
        {
            "switch_id": entry.switch_id,
            "switch_name": sw_name,
            "switch_ip": sw_ip,
            "mac_address": entry.mac_address,
            "vlan_id": entry.vlan_id,
            "port_name": entry.port_name,
            "entry_type": entry.entry_type,
            "last_seen": entry.last_seen,
        }
        for entry, sw_name, sw_ip in results
    ]


@router.get("/{switch_id}", response_model=SwitchDetailOut)
def get_switch(
    switch_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    return sw


@router.patch("/{switch_id}", response_model=SwitchOut)
def update_switch(
    switch_id: int,
    payload: SwitchUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(sw, k, v)
    db.commit()
    db.refresh(sw)
    return sw


@router.delete("/{switch_id}", status_code=204)
def delete_switch(
    switch_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    db.delete(sw)
    db.commit()


@router.post("/{switch_id}/collect")
def trigger_collect(
    switch_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    try:
        return collect_switch_data(sw, db)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
