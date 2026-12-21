import difflib
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.analytics.environment import metric_series, short_name, switch_ids_by_name
from app.collectors.config_collector import capture_switch_config
from app.collectors.switch_collector import collect_switch_data, fetch_port_detail
from app.collectors.vendor_profiles import get_vendor_profile
from app.crypto import encrypt_secret
from app.database import get_db
from app.models import (
    MacEntry,
    Site,
    StpVlanInstance,
    Switch,
    SwitchConfigSnapshot,
    SwitchPort,
    User,
    Vlan,
)
from app.demo_data import seed_demo
from app.schemas import (
    ConfigChangeFeedItemOut,
    ConfigDiffOut,
    ConfigSnapshotDetailOut,
    ConfigSnapshotOut,
    SwitchCloneRequest,
    SwitchCreate,
    SwitchDetailOut,
    SwitchOut,
    SwitchUpdate,
)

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
    data = payload.model_dump()
    data["password"] = encrypt_secret(data["password"])
    if data.get("enable_secret"):
        data["enable_secret"] = encrypt_secret(data["enable_secret"])
    sw = Switch(**data)
    db.add(sw)
    db.commit()
    db.refresh(sw)
    return sw


@router.post("/{switch_id}/clone", response_model=SwitchOut, status_code=201)
def clone_switch(
    switch_id: int,
    payload: SwitchCloneRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Duplicate every field of an existing switch (vendor, protocol, port,
    credentials, model, image) except name/IP/site, which the caller sets.
    Lets the operator add a near-identical switch (same credentials, same
    model) without retyping the password each time — useful since most
    environments have many switches sharing one admin login."""
    source = db.query(Switch).filter(Switch.id == switch_id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    if db.query(Switch).filter(Switch.ip_address == payload.ip_address).first():
        raise HTTPException(status_code=400, detail="Switch com este IP já existe")

    clone = Switch(
        name=payload.name,
        ip_address=payload.ip_address,
        site_id=payload.site_id if payload.site_id is not None else source.site_id,
        vendor=source.vendor,
        protocol=source.protocol,
        port=source.port,
        username=source.username,
        password=source.password,
        enable_secret=source.enable_secret,
        model=source.model,
        image_url=source.image_url,
    )
    db.add(clone)
    db.commit()
    db.refresh(clone)
    return clone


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

    devices_by_switch: dict[int, list[dict]] = {}
    for p in db.query(SwitchPort).filter(SwitchPort.connected_device_type.isnot(None)).all():
        devices_by_switch.setdefault(p.switch_id, []).append({
            "port_name": p.name,
            "device_type": p.connected_device_type,
            "device_name": p.connected_device_name,
            "device_ip": p.connected_device_ip,
        })

    nodes = [
        {
            "id": sw.id,
            "name": sw.name,
            "ip_address": sw.ip_address,
            "status": sw.status,
            "site_name": sites.get(sw.site_id, {}).get("name", "Geral"),
            "site_color": sites.get(sw.site_id, {}).get("color", "#10b981"),
            "connected_devices": devices_by_switch.get(sw.id, []),
        }
        for sw in switches
    ]
    uplink_ports = db.query(SwitchPort).filter(SwitchPort.is_uplink.is_(True)).all()
    sw_map = {sw.id: sw.name for sw in switches}
    ids_by_name = switch_ids_by_name(switches)
    edges = [
        {
            "source_id": p.switch_id,
            "source_name": sw_map.get(p.switch_id, f"SW-{p.switch_id}"),
            "local_port": p.name,
            "target_device": p.uplink_remote_device or "Uplink Externo",
            "target_id": ids_by_name.get(short_name(p.uplink_remote_device)) if p.uplink_remote_device else None,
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


@router.get("/stp/overview")
def stp_overview(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Cross-switch Spanning-Tree summary: who is the root bridge for each
    VLAN known to the environment, and whether two collected switches
    disagree about who that root is (which would point to a real
    misconfiguration or a segmented/partitioned STP topology)."""
    instances = (
        db.query(StpVlanInstance)
        .join(Switch, Switch.id == StpVlanInstance.switch_id)
        .order_by(StpVlanInstance.vlan_id)
        .all()
    )

    by_vlan: dict[int, list[StpVlanInstance]] = {}
    for inst in instances:
        by_vlan.setdefault(inst.vlan_id, []).append(inst)

    vlans_out = []
    inconsistent_count = 0
    for vlan_id, insts in sorted(by_vlan.items()):
        root_addresses = {i.root_address for i in insts if i.root_address}
        claimed_roots = [i for i in insts if i.is_root_bridge]
        inconsistent = len(root_addresses) > 1 or len(claimed_roots) > 1
        if inconsistent:
            inconsistent_count += 1
        vlans_out.append(
            {
                "vlan_id": vlan_id,
                "inconsistent": inconsistent,
                "root_switch_name": claimed_roots[0].switch.name if claimed_roots else None,
                "root_address": next(iter(root_addresses), None) if len(root_addresses) == 1 else None,
                "switches_reporting": len(insts),
                "claimed_roots": [c.switch.name for c in claimed_roots],
                "all_root_addresses": sorted(root_addresses),
            }
        )

    return {
        "vlans": vlans_out,
        "inconsistent_count": inconsistent_count,
        "switches_with_stp_data": len({i.switch_id for i in instances}),
    }


@router.get("/insights")
def network_insights(
    days: int = Query(7, ge=1, le=30),
    switch_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if switch_id is not None:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if not sw:
            raise HTTPException(status_code=404, detail="Switch não encontrado")
        has_cpu_support = bool(get_vendor_profile(sw.vendor).parse_resource_usage)
    else:
        has_cpu_support = True
    return {"days": days, "has_cpu_support": has_cpu_support, **metric_series(db, days * 24, switch_id)}


@router.get("/config-changes/recent", response_model=list[ConfigChangeFeedItemOut])
def recent_config_changes(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (
        db.query(SwitchConfigSnapshot, Switch.name)
        .join(Switch, SwitchConfigSnapshot.switch_id == Switch.id)
        .filter(SwitchConfigSnapshot.changed_from_previous.is_(True))
        .order_by(SwitchConfigSnapshot.snapshot_date.desc(), SwitchConfigSnapshot.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "snapshot_id": snap.id,
            "switch_id": snap.switch_id,
            "switch_name": name,
            "snapshot_date": snap.snapshot_date,
            "lines_added": snap.lines_added,
            "lines_removed": snap.lines_removed,
        }
        for snap, name in rows
    ]


@router.get("/{switch_id}/config/history", response_model=list[ConfigSnapshotOut])
def switch_config_history(
    switch_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    return (
        db.query(SwitchConfigSnapshot)
        .filter(SwitchConfigSnapshot.switch_id == switch_id)
        .order_by(SwitchConfigSnapshot.snapshot_date.desc())
        .all()
    )


@router.get("/{switch_id}/config/snapshots/{snapshot_id}", response_model=ConfigSnapshotDetailOut)
def switch_config_snapshot_detail(
    switch_id: int,
    snapshot_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    snap = (
        db.query(SwitchConfigSnapshot)
        .filter(SwitchConfigSnapshot.id == snapshot_id, SwitchConfigSnapshot.switch_id == switch_id)
        .first()
    )
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot de configuração não encontrado")
    return snap


@router.get("/{switch_id}/config/diff/{snapshot_id}", response_model=ConfigDiffOut)
def switch_config_diff(
    switch_id: int,
    snapshot_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    snap = (
        db.query(SwitchConfigSnapshot)
        .filter(SwitchConfigSnapshot.id == snapshot_id, SwitchConfigSnapshot.switch_id == switch_id)
        .first()
    )
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot de configuração não encontrado")

    previous = (
        db.query(SwitchConfigSnapshot)
        .filter(
            SwitchConfigSnapshot.switch_id == switch_id,
            SwitchConfigSnapshot.snapshot_date < snap.snapshot_date,
        )
        .order_by(SwitchConfigSnapshot.snapshot_date.desc())
        .first()
    )
    old_lines = previous.raw_config.splitlines() if previous else []
    new_lines = snap.raw_config.splitlines()

    diff_lines = []
    for line in difflib.ndiff(old_lines, new_lines):
        if line.startswith("?"):
            continue
        op = {"+": "add", "-": "del", " ": "context"}.get(line[0], "context")
        diff_lines.append({"op": op, "text": line[2:]})

    return {
        "switch_id": switch_id,
        "from_date": previous.snapshot_date if previous else None,
        "to_date": snap.snapshot_date,
        "lines": diff_lines,
    }


@router.post("/{switch_id}/config/capture", response_model=ConfigSnapshotOut)
def trigger_config_capture(
    switch_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    try:
        return capture_switch_config(sw, db)
    except Exception as exc:
        log_event(
            level="error",
            source="config_capture",
            switch_id=sw.id,
            message=f"Falha ao capturar configuração de {sw.name} ({sw.ip_address}): {exc}",
        )
        raise HTTPException(status_code=502, detail=f"Falha ao coletar configuração: {exc}")


@router.post("/demo/seed")
def seed_demo_switches(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if db.query(Switch).count() > 0:
        return {"message": "Já existem switches cadastrados"}

    seed_demo(db)
    return {"message": "Ambiente de demonstração criado com sucesso"}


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
    updates = payload.model_dump(exclude_unset=True)
    new_ip = updates.get("ip_address")
    if new_ip and db.query(Switch).filter(Switch.ip_address == new_ip, Switch.id != switch_id).first():
        raise HTTPException(status_code=400, detail="Switch com este IP já existe")
    if updates.get("password"):
        updates["password"] = encrypt_secret(updates["password"])
    if updates.get("enable_secret"):
        updates["enable_secret"] = encrypt_secret(updates["enable_secret"])
    for k, v in updates.items():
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


@router.get("/{switch_id}/ports/{port_id}/live-detail")
def port_live_detail(
    switch_id: int,
    port_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    sw = db.query(Switch).filter(Switch.id == switch_id).first()
    if not sw:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    port = db.query(SwitchPort).filter(SwitchPort.id == port_id, SwitchPort.switch_id == switch_id).first()
    if not port:
        raise HTTPException(status_code=404, detail="Porta não encontrada")
    try:
        raw_output = fetch_port_detail(sw, port.name)
    except Exception as exc:
        log_event(
            level="error",
            source="port_live_detail",
            switch_id=sw.id,
            message=f"Falha ao buscar detalhes ao vivo da porta {port.name} em {sw.name} ({sw.ip_address}): {exc}",
        )
        raise HTTPException(status_code=502, detail=f"Falha ao buscar detalhes da porta: {exc}")
    return {"port_name": port.name, "raw_output": raw_output}
