import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Optional

from netmiko import ConnectHandler
from netmiko.ssh_dispatcher import CLASS_MAPPER
from sqlalchemy.orm import Session

from app.applog import log_event
from app.collectors import hardware, legacy_ssh, neighbors  # noqa: F401  (legacy_ssh registers the PowerConnect driver)
from app.collectors.parsers import (
    classify_neighbor_capabilities,
    normalize_port_name,
    parse_arp,
    parse_stp_changes,
)
from app.collectors.vendor_profiles import get_vendor_profile
from app.crypto import decrypt_saved
from app.models import ArpEntry, MacEntry, StpPortState, StpRootChange, StpVlanInstance, Switch, SwitchPort, Vlan


# Netmiko drivers whose Telnet version has another name.
_TELNET = {"cisco_ios": "cisco_ios_telnet", "cisco_nxos": "cisco_nxos_telnet", "dell_os6": "dell_dnos6_telnet"}
# A stack takes longer than the 10 seconds of Netmiko to print its MAC table or configuration.
READ_TIMEOUT = 60


def fit(model, values: dict[str, Any]) -> dict[str, Any]:
    """Cuts texts to the size of their columns: one long name reported by a
    neighbor must not throw away the whole collection."""
    sizes = {c.key: getattr(c.type, "length", None) for c in model.__table__.columns}
    return {k: v[: sizes[k]] if isinstance(v, str) and sizes.get(k) else v for k, v in values.items()}


def _resolve_netmiko_device_type(vendor: str, protocol: str) -> str:
    if protocol.lower() != "telnet":
        return vendor
    device_type = _TELNET.get(vendor, f"{vendor}_telnet")
    if device_type not in CLASS_MAPPER:
        raise RuntimeError("a coleta por Telnet não existe para este fabricante; habilite SSH no switch e altere o cadastro")
    return device_type


def _build_conn_params(switch: Switch, timeout: int = 15) -> dict[str, Any]:
    device_type = _resolve_netmiko_device_type(switch.vendor, switch.protocol)
    conn_params: dict[str, Any] = {
        "device_type": device_type,
        "host": switch.ip_address,
        "username": switch.username,
        "password": decrypt_saved(switch.password),
        "port": switch.port,
        "timeout": timeout,
        "read_timeout_override": READ_TIMEOUT,
    }
    if switch.enable_secret:
        conn_params["secret"] = decrypt_saved(switch.enable_secret)
    return conn_params


def fetch_port_detail(switch: Switch, port_name: str) -> str:
    """Connect live and return the raw output of the vendor's full
    single-interface detail command (e.g. `show interface(s) <name>`),
    carrying every counter/error/status field the device reports."""
    profile = get_vendor_profile(switch.vendor)
    conn_params = _build_conn_params(switch, timeout=20)
    command = profile.interface_detail_cmd(port_name)
    with ConnectHandler(**conn_params) as conn:
        if switch.enable_secret:
            conn.enable()
        return "\n\n".join(conn.send_command(line) for line in command.splitlines())


def refresh_neighbors(switch: Switch, db: Session) -> None:
    """Asks the switch now, without waiting for the next collection."""
    profile = get_vendor_profile(switch.vendor)
    with _exclusive(switch):
        with ConnectHandler(**_build_conn_params(switch, timeout=20)) as conn:
            if switch.enable_secret:
                conn.enable()
            found = neighbors.read(conn, profile, switch)
        neighbors.store(db, switch, found, fit)
        db.commit()


def fetch_resource_usage(switch: Switch) -> Optional[dict[str, Any]]:
    """Connect live and return parsed CPU usage, for vendors with a verified
    command/parser; None (silently) for vendors that don't have one yet."""
    if switch.snmp_version:
        try:
            if (cpu := hardware.read_cpu(switch)) is not None:
                return {"cpu_pct": cpu}
        except RuntimeError:
            pass  # the collection already reports it; try the command
    profile = get_vendor_profile(switch.vendor)
    if not profile.resource_usage_cmd or not profile.parse_resource_usage:
        return None
    conn_params = _build_conn_params(switch, timeout=10)
    with ConnectHandler(**conn_params) as conn:
        if switch.enable_secret:
            conn.enable()
        output = conn.send_command(profile.resource_usage_cmd)
    return profile.parse_resource_usage(output)


def compare_stp(db: Session, switch_id: int, fresh: list[dict[str, Any]], now: datetime) -> None:
    """Notes what changed in the trees since the previous collection."""
    before = {i.vlan_id: i for i in db.query(StpVlanInstance).filter(StpVlanInstance.switch_id == switch_id)}
    for inst in fresh:
        old = before.get(inst["vlan_id"])
        if old is None:
            continue
        if old.root_address and inst["root_address"] and old.root_address != inst["root_address"]:
            db.add(StpRootChange(switch_id=switch_id, vlan_id=inst["vlan_id"], old_root=old.root_address, new_root=inst["root_address"], seen_at=now))
        hours = (now - old.collected_at).total_seconds() / 3600
        count = inst.get("topology_changes")
        # A smaller counter means that the switch restarted.
        if count is not None and old.topology_changes is not None and count >= old.topology_changes and hours > 0.1:
            inst["changes_per_hour"] = (count - old.topology_changes) / hours


_collecting: set[int] = set()
_collecting_guard = threading.Lock()


@contextmanager
def _exclusive(switch: Switch):
    """Two collections of one switch at once (scheduled and manual) would
    both replace its rows and leave duplicates."""
    with _collecting_guard:
        if switch.id in _collecting:
            raise RuntimeError(f"Já existe uma coleta em andamento para {switch.name}")
        _collecting.add(switch.id)
    try:
        yield
    finally:
        with _collecting_guard:
            _collecting.discard(switch.id)


def collect_switch_data(switch: Switch, db: Session) -> dict[str, Any]:
    with _exclusive(switch):
        try:
            result = _collect(switch, db)
        finally:
            # Apart from SSH: each one still brings its part when the other fails.
            snmp = hardware.collect(switch, db) if switch.snmp_version else None
        return {**result, "snmp": snmp}


def _collect(switch: Switch, db: Session) -> dict[str, Any]:
    """Connect to a switch via SSH or Telnet, collect state, and persist to PostgreSQL."""
    profile = get_vendor_profile(switch.vendor)
    conn_params = _build_conn_params(switch)

    try:
        with ConnectHandler(**conn_params) as conn:
            if switch.enable_secret:
                conn.enable()

            if switch.vendor.startswith(("cisco", "dell")):
                switch.hostname = conn.base_prompt or switch.hostname

            int_out = conn.send_command(profile.interfaces_status_cmd)
            vlan_out = conn.send_command(profile.vlan_cmd)
            macs_data = profile.parse_mac_table(conn.send_command(profile.mac_table_cmd))
            if not macs_data and profile.mac_table_alt_cmd:
                macs_data = profile.parse_mac_table(conn.send_command(profile.mac_table_alt_cmd))

            ports_data = profile.parse_interfaces_status(int_out)
            for command, complete in profile.port_extras if ports_data else ():
                try:
                    complete(ports_data, conn.send_command(command))
                except Exception as exc:
                    log_event(level="warning", source="collector", switch_id=switch.id, message=f"Falha em '{command}' de {switch.name}: {exc}")

            neighbors_raw = neighbors.read(conn, profile, switch)

            arp_data = None
            if profile.arp_cmd and not switch.snmp_version:  # SNMP brings the same table
                try:
                    arp_data = parse_arp(conn.send_command(profile.arp_cmd))
                except Exception as exc:
                    log_event(level="warning", source="collector", switch_id=switch.id, message=f"Falha em '{profile.arp_cmd}' de {switch.name}: {exc}")

            stp_data: list[dict[str, Any]] = []
            if profile.stp_cmd and profile.parse_stp:
                try:
                    stp_out = conn.send_command(profile.stp_cmd)
                    stp_data = profile.parse_stp(stp_out)
                    changes = parse_stp_changes(stp_out)
                    if stp_data and not changes and profile.stp_detail_cmd:
                        changes = parse_stp_changes(conn.send_command(profile.stp_detail_cmd))
                    for inst in stp_data:
                        inst["topology_changes"], since = changes.get(inst["vlan_id"], (None, None))
                        inst["last_change_at"] = datetime.utcnow() - timedelta(seconds=since) if since is not None else None
                    if not stp_data and stp_out.strip():
                        log_event(
                            level="warning",
                            source="collector",
                            switch_id=switch.id,
                            message=f"Spanning-Tree de {switch.name} sem árvore reconhecida. Pode estar desligado ou em um formato ainda não suportado. Início da resposta: {stp_out.strip()[:300]}",
                        )
                except Exception as exc:
                    # Non-fatal: STP support not being there/working shouldn't
                    # fail the whole collection (ports/vlans/MACs still matter).
                    log_event(
                        level="warning",
                        source="collector",
                        switch_id=switch.id,
                        message=f"Falha ao coletar Spanning-Tree de {switch.name}: {exc}",
                    )

        if not ports_data:
            log_event(
                level="warning",
                source="collector",
                switch_id=switch.id,
                message=f"Nenhuma porta reconhecida em {switch.name}. Confira o fabricante no cadastro. Início da resposta a '{profile.interfaces_status_cmd}': {int_out.strip()[:300] or 'vazia'}",
            )
        if not ports_data and db.query(SwitchPort.id).filter(SwitchPort.switch_id == switch.id).first():
            raise RuntimeError("nenhuma porta reconhecida na resposta; os dados anteriores foram mantidos")
        vlans_data = profile.parse_vlans(vlan_out)
        neighbors_by_port: dict[str, dict[str, Any]] = {}
        for n in neighbors_raw:
            # With a phone and the computer behind it, or a hub, the switch counts most.
            key = normalize_port_name(n["local_port"])
            if key not in neighbors_by_port or classify_neighbor_capabilities(n.get("capabilities", [])) == "switch":
                neighbors_by_port[key] = n

        for p in ports_data:
            neighbor = neighbors_by_port.get(normalize_port_name(p["name"]))
            if not neighbor:
                continue
            kind = classify_neighbor_capabilities(neighbor.get("capabilities", []))
            if kind == "switch":
                p["is_uplink"] = True
                p["uplink_remote_device"] = neighbor["remote_device"]
                p["uplink_remote_port"] = neighbor["remote_port"]
            elif kind in ("phone", "host", "ap"):
                p["connected_device_type"] = kind
                p["connected_device_name"] = neighbor.get("platform") or neighbor["remote_device"]
                p["connected_device_ip"] = neighbor.get("remote_ip")

        # Replace existing snapshot for this switch
        db.query(SwitchPort).filter(SwitchPort.switch_id == switch.id).delete()
        db.query(Vlan).filter(Vlan.switch_id == switch.id).delete()
        db.query(MacEntry).filter(MacEntry.switch_id == switch.id).delete()
        compare_stp(db, switch.id, stp_data, datetime.utcnow())
        db.query(StpVlanInstance).filter(StpVlanInstance.switch_id == switch.id).delete()

        if arp_data is not None:
            now = datetime.utcnow()
            db.query(ArpEntry).filter(ArpEntry.switch_id == switch.id).delete()
            db.add_all(ArpEntry(switch_id=switch.id, read_at=now, **fit(ArpEntry, a)) for a in arp_data)
        neighbors.store(db, switch, neighbors_raw, fit)
        for p in ports_data:
            db.add(SwitchPort(switch_id=switch.id, **fit(SwitchPort, p)))
        for v in vlans_data:
            db.add(Vlan(switch_id=switch.id, **fit(Vlan, v)))
        for m in macs_data:
            db.add(MacEntry(switch_id=switch.id, **fit(MacEntry, m)))
        for inst in stp_data:
            ports = inst.pop("ports", [])
            instance_row = StpVlanInstance(switch_id=switch.id, **fit(StpVlanInstance, inst))
            instance_row.ports = [StpPortState(**fit(StpPortState, p)) for p in ports]
            db.add(instance_row)

        switch.status = "online"
        switch.last_collected_at = datetime.utcnow()
        db.commit()

        return {
            "status": "online",
            "ports_collected": len(ports_data),
            "vlans_collected": len(vlans_data),
            "macs_collected": len(macs_data),
            "neighbors_collected": len(neighbors_raw),
            "stp_instances_collected": len(stp_data),
        }
    except Exception as exc:
        # Status is left to the ping monitor: a login failure is not an outage.
        db.rollback()
        log_event(
            level="error",
            source="collector",
            switch_id=switch.id,
            message=f"Falha ao coletar dados de {switch.name} ({switch.ip_address}): {exc}",
        )
        raise RuntimeError(f"Falha ao coletar de {switch.name} ({switch.ip_address}): {exc}") from exc
