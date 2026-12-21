import difflib
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.applog import log_event
from app.auth import get_current_user, require_admin
from app.collectors.config_collector import _diff_counts, _hash_config, capture_switch_config
from app.collectors.switch_collector import collect_switch_data, fetch_port_detail
from app.collectors.vendor_profiles import get_vendor_profile
from app.crypto import encrypt_secret
from app.database import get_db
from app.models import (
    MacEntry,
    ManualTopology,
    ManualTopologyEdge,
    ManualTopologyNode,
    Site,
    StpVlanInstance,
    Switch,
    SwitchConfigSnapshot,
    SwitchMetric,
    SwitchPort,
    User,
    Vlan,
)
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
    since = datetime.utcnow() - timedelta(days=days)
    q = db.query(SwitchMetric).filter(SwitchMetric.recorded_at >= since)
    if switch_id is not None:
        q = q.filter(SwitchMetric.switch_id == switch_id)
    rows = q.order_by(SwitchMetric.recorded_at.asc()).all()

    # Short windows bucket by hour so a chart isn't a single flat point when a
    # switch has only hours or a day of history; longer windows bucket by day.
    hourly = days <= 2
    bucket_fmt = "%Y-%m-%d %H:00" if hourly else "%Y-%m-%d"

    buckets: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        key = r.recorded_at.strftime(bucket_fmt)
        if key not in buckets:
            buckets[key] = {"lat": [], "loss": [], "cpu": []}
        if r.latency_ms is not None:
            buckets[key]["lat"].append(r.latency_ms)
        buckets[key]["loss"].append(r.packet_loss_pct)
        if r.cpu_pct is not None:
            buckets[key]["cpu"].append(r.cpu_pct)

    series = []
    for key, vals in sorted(buckets.items()):
        avg_lat = round(sum(vals["lat"]) / len(vals["lat"]), 2) if vals["lat"] else 0.0
        avg_loss = round(sum(vals["loss"]) / len(vals["loss"]), 2) if vals["loss"] else 0.0
        avg_cpu = round(sum(vals["cpu"]) / len(vals["cpu"]), 1) if vals["cpu"] else None
        series.append({
            "date": key,
            "latency_ms": avg_lat,
            "packet_loss_pct": avg_loss,
            "cpu_pct": avg_cpu,
        })

    all_lat = [r.latency_ms for r in rows if r.latency_ms is not None]
    all_loss = [r.packet_loss_pct for r in rows]
    all_cpu = [r.cpu_pct for r in rows if r.cpu_pct is not None]

    latest = rows[-1] if rows else None
    if switch_id is not None:
        sw_for_support = db.query(Switch).get(switch_id)
        has_cpu_support = bool(sw_for_support and get_vendor_profile(sw_for_support.vendor).parse_resource_usage)
    else:
        has_cpu_support = True

    return {
        "days": days,
        "hourly": hourly,
        "avg_latency_ms": round(sum(all_lat) / len(all_lat), 2) if all_lat else 0.0,
        "avg_packet_loss_pct": round(sum(all_loss) / len(all_loss), 2) if all_loss else 0.0,
        "avg_cpu_pct": round(sum(all_cpu) / len(all_cpu), 1) if all_cpu else 0.0,
        "has_cpu_support": has_cpu_support,
        "latest": {
            "latency_ms": latest.latency_ms if latest else None,
            "packet_loss_pct": latest.packet_loss_pct if latest else None,
            "cpu_pct": latest.cpu_pct if latest else None,
            "recorded_at": latest.recorded_at.isoformat() if latest else None,
        },
        "series": series,
    }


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

    sites = {s.name: s.id for s in db.query(Site).all()}
    demo_specs = [
        ("SW-HOSP-CORE-01", "10.10.0.1", sites.get("Hospital"), "cisco_ios", "Catalyst 9300-48P", "online"),
        ("SW-HOSP-ACC-01", "10.10.0.11", sites.get("Hospital"), "cisco_ios", "Catalyst 2960X-24PS", "online"),
        ("SW-CLIN-ACC-02", "10.20.0.12", sites.get("Clínica X"), "dell_os10", "PowerSwitch N3224P", "online"),
        ("SW-ADM-DIST-01", "10.30.0.5", sites.get("Sede Adm"), "extreme_exos", "ExtremeXOS X440-G2", "online"),
    ]
    created_switches: list[tuple[int, str]] = []
    for name, ip, site_id, vendor, model, st in demo_specs:
        sw = Switch(
            name=name,
            ip_address=ip,
            site_id=site_id,
            vendor=vendor,
            model=model,
            protocol="ssh",
            port=22,
            username="admin",
            password=encrypt_secret("demo"),
            status=st,
        )
        db.add(sw)
        db.flush()
        created_switches.append((sw.id, sw.name))
        for i in range(1, 25):
            is_up = i <= 16 or i == 24
            is_uplink = i == 24
            is_voice_port = is_up and not is_uplink and i % 2 != 0
            is_data_port = is_up and not is_uplink and i % 2 == 0
            db.add(
                SwitchPort(
                    switch_id=sw.id,
                    name=f"Gi1/0/{i}",
                    description="Uplink Core" if is_uplink else (f"Estação {i:02d}" if is_up else None),
                    status="up" if is_up else "down",
                    port_type="trunk" if is_uplink else "access",
                    native_vlan=None if is_uplink else (10 if i % 2 == 0 else 20),
                    speed="a-1000",
                    duplex="a-full",
                    is_uplink=is_uplink,
                    uplink_remote_device="SW-HOSP-CORE-01" if (is_uplink and name != "SW-HOSP-CORE-01") else None,
                    uplink_remote_port="Te1/1/1" if (is_uplink and name != "SW-HOSP-CORE-01") else None,
                    connected_device_type="phone" if is_voice_port else ("host" if is_data_port else None),
                    connected_device_name=(
                        "Cisco IP Phone 8841" if is_voice_port else (f"PC-{name[-2:]}-{i:02d}" if is_data_port else None)
                    ),
                    connected_device_ip=(
                        f"10.{sw.id}.{'50' if is_voice_port else '60'}.{i}" if (is_voice_port or is_data_port) else None
                    ),
                )
            )
        db.add(Vlan(switch_id=sw.id, vlan_id=10, name="CORP_DATA", status="active"))
        db.add(Vlan(switch_id=sw.id, vlan_id=20, name="VOIP_MED", status="active"))
        db.add(MacEntry(switch_id=sw.id, mac_address=f"0011.2233.{sw.id:02d}01", vlan_id=10, port_name="Gi1/0/2", entry_type="dynamic"))

        # Seed 7 days of ping latency, packet loss, and CPU metrics
        now = datetime.utcnow()
        for d in range(6, -1, -1):
            ts = now - timedelta(days=d)
            base_lat = 2.4 + (sw.id * 0.7) + ((d % 3) * 0.8)
            loss = 0.0 if d != 2 else 1.5
            cpu = 18.0 + (sw.id * 4.5) + ((6 - d) * 1.2)
            db.add(
                SwitchMetric(
                    switch_id=sw.id,
                    latency_ms=round(base_lat, 2),
                    packet_loss_pct=loss,
                    cpu_pct=round(cpu, 1),
                    recorded_at=ts,
                )
            )

        # Seed 7 days of daily config-version history, with one simulated change
        base_config = (
            f"! Running configuration for {name}\n"
            f"hostname {name}\n"
            "!\n"
            "vlan 10\n"
            " name CORP_DATA\n"
            "vlan 20\n"
            " name VOIP_MED\n"
            "!\n"
            "interface Gi1/0/1\n"
            " description Uplink Core\n"
            " switchport mode trunk\n"
            "!\n"
            "interface Gi1/0/2\n"
            " description Estacao 01\n"
            " switchport access vlan 10\n"
            "!\n"
            "ntp server 10.0.0.1\n"
            "!\n"
            "end"
        )
        changed_config = (
            base_config.replace(
                "interface Gi1/0/2\n description Estacao 01\n switchport access vlan 10",
                "interface Gi1/0/2\n description Estacao 01 - Setor Financeiro\n switchport access vlan 30",
            ).replace(
                "vlan 20\n name VOIP_MED\n!",
                "vlan 20\n name VOIP_MED\nvlan 30\n name FINANCEIRO\n!",
            )
        )
        prev_text = None
        for d in range(6, -1, -1):
            snap_date = (now - timedelta(days=d)).date()
            text = changed_config if d <= 1 else base_config
            lines_added, lines_removed = _diff_counts(prev_text, text)
            changed = prev_text is not None and prev_text != text
            db.add(
                SwitchConfigSnapshot(
                    switch_id=sw.id,
                    snapshot_date=snap_date,
                    raw_config=text,
                    config_hash=_hash_config(text),
                    changed_from_previous=changed,
                    lines_added=lines_added,
                    lines_removed=lines_removed,
                )
            )
            prev_text = text

    # Seed one example Manual Topology diagram wired to the demo switches
    diagram = ManualTopology(name="Topologia Geral (Demo)")
    db.add(diagram)
    db.flush()
    positions = [(50.0, 15.0), (20.0, 60.0), (50.0, 60.0), (80.0, 60.0)]
    node_ids = []
    for idx, (sw_id, sw_name) in enumerate(created_switches):
        x, y = positions[idx % len(positions)]
        node = ManualTopologyNode(diagram_id=diagram.id, switch_id=sw_id, label=sw_name, icon="switch", x=x, y=y)
        db.add(node)
        db.flush()
        node_ids.append(node.id)
    for nid in node_ids[1:]:
        db.add(ManualTopologyEdge(diagram_id=diagram.id, from_node_id=node_ids[0], to_node_id=nid))

    db.commit()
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
