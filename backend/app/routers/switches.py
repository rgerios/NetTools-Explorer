import difflib
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.analytics.environment import metric_series, short_name, switch_ids_by_name
from app.collectors import hardware, neighbors
from app.collectors.config_collector import capture_switch_config
from app.collectors.config_secrets import hide_secrets
from app.collectors.switch_collector import collect_switch_data, fetch_port_detail, refresh_neighbors
from app.collectors.parsers import normalize_port_name
from app.collectors.vendor_profiles import get_vendor_profile
from app.crypto import encrypt_secret
from app.database import get_db
from app.models import (
    ArpEntry,
    MacEntry,
    Site,
    Switch,
    SwitchConfigSnapshot,
    SwitchHardware,
    SwitchPort,
    User,
    Vlan,
    WifiAp,
)
from app.demo_data import seed_demo
from app.schemas import (
    ConfigChangeFeedItemOut,
    ConfigDiffOut,
    ConfigSnapshotDetailOut,
    ConfigSnapshotOut,
    SnmpTest,
    SwitchCloneRequest,
    SwitchCreate,
    SwitchDetailOut,
    SwitchOut,
    SwitchUpdate,
)

router = APIRouter(prefix="/api/switches", tags=["switches"])

_SNMP_SECRETS = ("snmp_community", "snmp_auth_password", "snmp_priv_password")
_SNMP_FIELDS = ("snmp_version", "snmp_port", "snmp_username", "snmp_auth_protocol", "snmp_priv_protocol", *_SNMP_SECRETS)


def _apply_snmp(sw: Switch, values: dict) -> None:
    """Moves the SNMP fields out of values to the switch, and refuses half a login."""
    fields = {k: values.pop(k) for k in _SNMP_FIELDS if k in values}
    for k, v in fields.items():
        if k not in _SNMP_SECRETS:
            setattr(sw, k, v or None)
        elif v:
            setattr(sw, k, encrypt_secret(v))
    # What the chosen version does not use is not kept.
    unused = _SNMP_FIELDS if not sw.snmp_version else ("snmp_username", "snmp_auth_protocol", "snmp_priv_protocol", "snmp_auth_password", "snmp_priv_password") if sw.snmp_version == "2c" else ("snmp_community",)
    for k in (*unused, *(("snmp_auth_password",) if not sw.snmp_auth_protocol else ()), *(("snmp_priv_password",) if not sw.snmp_priv_protocol else ())):
        setattr(sw, k, None)
    if not sw.snmp_version:
        return
    sw.snmp_port = sw.snmp_port or 161
    problem = None
    if sw.snmp_version == "2c" and not sw.snmp_community:
        problem = "informe a community"
    elif sw.snmp_version == "3":
        if not sw.snmp_username:
            problem = "informe o usuário"
        elif sw.snmp_auth_protocol and not sw.snmp_auth_password:
            problem = "informe a senha de autenticação"
        elif sw.snmp_priv_protocol and not sw.snmp_auth_protocol:
            problem = "a criptografia exige também autenticação"
        elif sw.snmp_priv_protocol and not sw.snmp_priv_password:
            problem = "informe a senha de criptografia"
    if problem:
        raise HTTPException(status_code=422, detail=f"SNMP: {problem}.")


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
    snmp = {k: data.pop(k) for k in _SNMP_FIELDS}
    sw = Switch(**data)
    _apply_snmp(sw, snmp)
    db.add(sw)
    db.commit()
    db.refresh(sw)
    return sw


@router.post("/snmp/test")
def test_snmp(
    payload: SnmpTest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Reads everything once and tells what this switch offers. Stores nothing."""
    probe = Switch(name="teste", ip_address=payload.ip_address, vendor=payload.vendor)
    saved = db.get(Switch, payload.switch_id) if payload.switch_id else None
    if saved is not None and saved.ip_address == payload.ip_address:
        for k in _SNMP_SECRETS:
            setattr(probe, k, getattr(saved, k))
    _apply_snmp(probe, payload.model_dump(include=set(_SNMP_FIELDS)))
    try:
        data, arp = hardware.build(hardware.read(hardware.access_of(probe), payload.vendor))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"SNMP: {exc}.")
    return {"system_name": data["system_name"], "description": data["description"], "found": hardware.summary(data, arp)}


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
        **{k: getattr(source, k) for k in _SNMP_FIELDS},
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
    p = SwitchPort
    ports = {
        sid: counts
        for sid, *counts in db.query(
            p.switch_id, func.count(p.id), func.count(case((p.status == "up", 1))), func.count(case((p.is_uplink.is_(True), 1)))
        ).group_by(p.switch_id)
    }
    macs = dict(db.query(MacEntry.switch_id, func.count(MacEntry.id)).group_by(MacEntry.switch_id).all())
    vlans = dict(db.query(Vlan.switch_id, func.count(Vlan.id)).group_by(Vlan.switch_id).all())
    result = []
    for sw in switches:
        total_ports, up_ports, uplinks = ports.get(sw.id, (0, 0, 0))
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
            "macs": macs.get(sw.id, 0),
            "vlans": vlans.get(sw.id, 0),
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

    for ap in db.query(WifiAp).filter(WifiAp.switch_id.isnot(None)).order_by(WifiAp.switch_port):
        here = devices_by_switch.setdefault(ap.switch_id, [])
        # The access point says more than the neighbor announced on its port.
        here[:] = [d for d in here if d["port_name"] != ap.switch_port or d["device_type"] == "ap"]
        here.append({"port_name": ap.switch_port, "device_type": "ap", "device_name": ap.name, "device_ip": ap.ip})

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


@router.get("/insights")
def network_insights(
    hours: int = Query(168, ge=1, le=720),
    switch_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if switch_id is not None:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if not sw:
            raise HTTPException(status_code=404, detail="Switch não encontrado")
        has_cpu_support = bool(sw.snmp_version or get_vendor_profile(sw.vendor).parse_resource_usage)
    else:
        has_cpu_support = True
    return {"hours": hours, "has_cpu_support": has_cpu_support, **metric_series(db, hours, switch_id)}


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
    user: User = Depends(get_current_user),
):
    snap = (
        db.query(SwitchConfigSnapshot)
        .filter(SwitchConfigSnapshot.id == snapshot_id, SwitchConfigSnapshot.switch_id == switch_id)
        .first()
    )
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot de configuração não encontrado")
    detail = ConfigSnapshotDetailOut.model_validate(snap)
    if user.role != "admin":
        detail.raw_config = "\n".join(hide_secrets(snap.raw_config.splitlines()))
    return detail


@router.get("/{switch_id}/config/diff/{snapshot_id}", response_model=ConfigDiffOut)
def switch_config_diff(
    switch_id: int,
    snapshot_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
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

    # Not ndiff: it compares changed lines with each other, which takes
    # minutes when a large configuration changes a lot.
    opcodes = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes()
    # Hidden only after comparing, or a changed password would not show as a change.
    if user.role != "admin":
        old_lines, new_lines = hide_secrets(old_lines), hide_secrets(new_lines)
    diff_lines = []
    for op, i1, i2, j1, j2 in opcodes:
        if op == "equal":
            diff_lines += [{"op": "context", "text": line} for line in old_lines[i1:i2]]
        else:
            diff_lines += [{"op": "del", "text": line} for line in old_lines[i1:i2]]
            diff_lines += [{"op": "add", "text": line} for line in new_lines[j1:j2]]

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
    row = db.get(SwitchHardware, sw.id)
    out = SwitchDetailOut.model_validate(sw)
    out.snmp = row
    out.hardware, out.port_channels, extra = hardware.shown(sw, row)
    for p in out.ports:
        for k, v in extra.get(normalize_port_name(p.name), {}).items():
            setattr(p, k, v)
    return out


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
    if new_ip and new_ip != sw.ip_address:
        # A saved SNMP password is only ever sent to the address it was typed for.
        for k in _SNMP_SECRETS:
            if getattr(sw, k) and not updates.get(k) and updates.get("snmp_version", sw.snmp_version):
                raise HTTPException(status_code=422, detail="O IP mudou: digite de novo a community ou as senhas SNMP.")
    with db.no_autoflush:
        try:
            _apply_snmp(sw, updates)
        except HTTPException:
            db.rollback()
            raise
    if not sw.snmp_version:
        db.query(SwitchHardware).filter(SwitchHardware.switch_id == sw.id).delete()
        db.query(ArpEntry).filter(ArpEntry.switch_id == sw.id).delete()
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


def _switch(db: Session, switch_id: int) -> Switch:
    sw = db.get(Switch, switch_id)
    if sw is None:
        raise HTTPException(status_code=404, detail="Switch não encontrado")
    return sw


@router.get("/{switch_id}/neighbors")
def switch_neighbors(switch_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return neighbors.shown(db, _switch(db, switch_id))


@router.post("/{switch_id}/neighbors/refresh")
def ask_neighbors(switch_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    sw = _switch(db, switch_id)
    try:
        refresh_neighbors(sw, db)
    except Exception as exc:
        db.rollback()
        log_event(level="error", source="collector", switch_id=sw.id, message=f"Falha ao buscar vizinhos de {sw.name} ({sw.ip_address}): {exc}")
        raise HTTPException(status_code=502, detail=f"Não foi possível buscar os vizinhos: {(str(exc).strip() or type(exc).__name__).splitlines()[0]} Veja o detalhe em Logs da aplicação.")
    return neighbors.shown(db, sw)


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
