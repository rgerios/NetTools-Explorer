"""Demo environment: a believable week of data with a few real-world problems in it."""

import math
import random
from datetime import datetime, timedelta
from ipaddress import ip_address, ip_network
from typing import Any

from sqlalchemy.orm import Session

from app.collectors.config_collector import _diff_counts, _hash_config
from app.collectors.parsers import normalize_port_name
from app.crypto import encrypt_secret
from app.capacity.days import get_settings as capacity_settings
from app.models import (
    ArpEntry,
    Asset,
    ChangeLog,
    Circuit,
    Contact,
    Datastore,
    DetectionSettings,
    Firewall,
    FirewallLog,
    FlowRecord,
    InterfaceDay,
    InterfaceTraffic,
    IpAddress,
    IpMac,
    IpRange,
    IpSighting,
    KnownNetwork,
    Machine,
    MachineSample,
    MacEntry,
    ManualTopology,
    ManualTopologyEdge,
    ManualTopologyNode,
    PingSample,
    PingTarget,
    Rack,
    ServerCredential,
    ServerSource,
    RollupState,
    SflowExporter,
    SflowExporterHour,
    SflowInterface,
    Site,
    StpPortState,
    StpRootChange,
    StpVlanInstance,
    Switch,
    SwitchConfigSnapshot,
    SwitchHardware,
    SwitchMetric,
    SwitchNeighbor,
    SwitchPort,
    SyslogMessage,
    Vlan,
    WifiAp,
    WifiClient,
    WifiController,
    WifiSample,
)
from app.syslog.parser import SEVERITY_LABELS

# RFC 5737 documentation range: never a real device, so monitors skip it
# instead of marking the whole demo offline within a minute.
_DEMO_NETWORK = ip_network("192.0.2.0/24")

# name, last octet, site, vendor, model, uplink to, base latency, base cpu, active ports
_SPECS = [
    ("SW-HOSP-CORE-01", 1, "Hospital", "cisco_ios", "Catalyst 9500-24Y4C", None, 1.1, 34, 18),
    ("SW-HOSP-DIST-01", 2, "Hospital", "cisco_ios", "Catalyst 9300-48P", "SW-HOSP-CORE-01", 1.6, 27, 20),
    ("SW-HOSP-ACC-01", 11, "Hospital", "cisco_ios", "Catalyst 2960X-24PS", "SW-HOSP-DIST-01", 2.3, 21, 23),
    ("SW-HOSP-ACC-02", 12, "Hospital", "cisco_ios", "Catalyst 2960X-24PS", "SW-HOSP-DIST-01", 2.5, 48, 15),
    ("SW-CLIN-DIST-01", 21, "Clínica X", "dell_os6", "Dell N3024", "SW-HOSP-CORE-01", 6.2, None, 14),
    ("SW-CLIN-ACC-02", 22, "Clínica X", "dell_os6", "Dell N1524P", "SW-CLIN-DIST-01", 7.0, None, 11),
    ("SW-ADM-DIST-01", 31, "Sede Adm", "extreme_exos", "ExtremeXOS X440-G2", "SW-HOSP-CORE-01", 9.4, None, 16),
    ("SW-ADM-ACC-01", 32, "Sede Adm", "extreme_exos", "ExtremeXOS X440-G2", "SW-ADM-DIST-01", 10.1, None, 9),
]
_POSITIONS = [(50, 12), (22, 38), (10, 68), (34, 68), (50, 38), (56, 68), (78, 38), (84, 68)]


def is_demo_address(ip: str) -> bool:
    try:
        return ip_address(ip) in _DEMO_NETWORK
    except ValueError:
        return False


def _add_ports(db: Session, rng: random.Random, sw: Switch, uplink: str | None, active: int) -> None:
    for i in range(1, 25):
        name = f"Gi1/0/{i}"
        is_uplink = i == 24
        up = is_uplink or i < active
        status = "up" if up else "down"
        speed, duplex = ("a-1000", "a-full") if up else ("auto", "auto")
        if sw.name == "SW-HOSP-ACC-02" and i == 20:
            status = "err-disabled"
        if sw.name == "SW-ADM-ACC-01" and i == 5:
            speed, duplex = "a-100", "a-half"
        kind = None
        if up and not is_uplink:
            kind = ["phone", "host", "host", None][i % 4]
        db.add(
            SwitchPort(
                switch_id=sw.id,
                name=name,
                description="Uplink" if is_uplink else (f"Ponto {i:02d}" if up else None),
                status=status,
                port_type="trunk" if is_uplink else "access",
                native_vlan=99 if is_uplink else (20 if kind == "phone" else 10),
                speed=speed,
                duplex=duplex,
                is_uplink=is_uplink,
                uplink_remote_device=uplink if is_uplink else None,
                uplink_remote_port=f"Te1/1/{sw.id % 8 + 1}" if is_uplink and uplink else None,
                connected_device_type=kind,
                connected_device_name={"phone": "Cisco IP Phone 8841", "host": f"PC-{sw.name[3:7]}-{i:02d}"}.get(kind),
                connected_device_ip=f"192.0.2.{100 + i}" if kind else None,
            )
        )
        if up and not is_uplink:
            hub = sw.name == "SW-CLIN-ACC-02" and i == 7
            for _ in range(9 if hub else 1):
                mac = f"{rng.getrandbits(48):012x}"
                db.add(
                    MacEntry(
                        switch_id=sw.id,
                        mac_address=f"{mac[:4]}.{mac[4:8]}.{mac[8:]}",
                        vlan_id=20 if kind == "phone" else 10,
                        port_name=name,
                        entry_type="dynamic",
                    )
                )


def _add_hardware(db: Session, rng: random.Random, sw: Switch, now: datetime) -> None:
    """What SNMP would bring, with a power supply, an optical signal and a link aggregation in trouble."""
    core, clinic = sw.name == "SW-HOSP-CORE-01", sw.name == "SW-CLIN-DIST-01"
    has_poe = sw.model.endswith(("P", "PS"))
    db.flush()
    rows = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id).order_by(SwitchPort.id).all()
    ports, used = [], 0.0
    for p in rows:
        up = p.status == "up"
        item = {
            "names": [normalize_port_name(p.name)], "changed_seconds": rng.randrange(3600, 40 * 86400),
            "counters": {"errors": rng.randrange(0, 40), "discards": rng.randrange(0, 90), "packets": rng.randrange(10**6, 10**9)}, "growth": {"errors": 0, "discards": 0, "packets": 10**6, "hours": 1.0},
        }
        if has_poe and not p.is_uplink:
            watts = round(rng.uniform(3.5, 12.5), 1) if up and p.connected_device_type != "host" else 0.0
            used += watts
            item["poe"] = {"supported": True, "status": "delivering" if watts else "fault" if p.status == "err-disabled" else "off", "watts": watts, "max_watts": 30.0, "pd_class": "Classe 3" if watts else None}
        if p.is_uplink:
            item["sfp"] = {"present": True, "model": "SFP-10G-LR", "serial": f"DEMO{sw.id:04d}", "tx_dbm": -2.1, "rx_dbm": -19.4 if clinic else round(rng.uniform(-8, -4), 1), "temp_c": 41.0, "status": "warn" if clinic else "ok"}
        ports.append(item)
    members = [{"port": n, "speed_mbps": 1000, "status": s, "lacp_state": t} for n, s, t in (("Gi1/0/22", "bundled", "Em sincronia"), ("Gi1/0/23", "suspended", "O outro lado não responde LACP"))]
    data = {
        "description": f"{sw.model} (demonstração)", "system_name": sw.name, "uptime_seconds": rng.randrange(5, 300) * 86400, "firmware_version": sw.os_version, "serial_number": f"DEMO{sw.id:06d}", "model": sw.model,
        "temperatures": [{"name": "Entrada de ar", "celsius": 34 + sw.id % 6, "status": "ok"}], "temperature_c": 34 + sw.id % 6, "temp_status": "ok",
        "fans": [{"name": f"Ventoinha {n}", "status": "ok", "rpm": 4200 + 90 * n} for n in (1, 2)], "power_supplies": [{"name": "Fonte A", "status": "ok"}, {"name": "Fonte B", "status": "fault" if core else "absent"}],
        "poe": {"supported": has_poe, "budget_watts": 370 if has_poe else 0, "used_watts": round(used), "fault": False}, "stack": [], "ports": ports, "failed": [],
        "lags": [{"name": "Po1", "description": "Servidores", "protocol": "LACP", "mode": "active", "status": "degraded", "aggregate_mbps": 1000, "members": members}] if core else [],
    }
    sw.snmp_version, sw.snmp_port, sw.snmp_community = "2c", 161, encrypt_secret("demo")
    sw.serial_number = data["serial_number"]
    db.add(SwitchHardware(switch_id=sw.id, data=data, read_at=now, tried_at=now))
    if core:
        for n, (mac, vlan) in enumerate(db.query(MacEntry.mac_address, MacEntry.vlan_id).filter(MacEntry.switch_id == sw.id).order_by(MacEntry.id), 1):
            db.add(ArpEntry(switch_id=sw.id, ip_address=f"192.0.2.{100 + n}", mac=mac.replace(".", ""), interface=f"Vlan{vlan}", vlan_id=vlan))


def _add_metrics(db: Session, rng: random.Random, sw: Switch, base_lat: float, base_cpu: float | None, now: datetime) -> None:
    rows = []
    for step in range(7 * 24 * 6, -1, -1):
        ts = now - timedelta(minutes=10 * step)
        hours_ago = step / 6
        # Peaks mid-afternoon in Brazil (UTC-3), quiet overnight.
        load = max(0.0, math.sin((ts.hour + ts.minute / 60 - 11) / 12 * math.pi))
        latency = base_lat * (1 + 0.5 * load) + rng.gauss(0, base_lat * 0.06)
        cpu = base_cpu + 22 * load + rng.gauss(0, 2.5) if base_cpu else None
        loss = 33.3 if rng.random() < 0.004 else 0.0
        up = True
        if sw.name == "SW-CLIN-ACC-02" and 9.0 <= hours_ago <= 10.5:
            up = False
        if sw.name == "SW-ADM-DIST-01" and hours_ago < 1.5:
            latency *= 3.4
        if sw.name == "SW-HOSP-ACC-02" and hours_ago < 3 and cpu:
            cpu = 84 + rng.gauss(0, 3)
        rows.append(
            SwitchMetric(
                switch_id=sw.id,
                latency_ms=round(max(latency, 0.2), 2) if up else None,
                packet_loss_pct=loss if up else 100.0,
                jitter_ms=round(abs(rng.gauss(0, latency * 0.08)), 2) if up else None,
                cpu_pct=round(min(max(cpu, 1), 99), 1) if up and cpu else None,
                reachable=up,
                recorded_at=ts,
            )
        )
    db.add_all(rows)


def _add_syslogs(db: Session, rng: random.Random, by_name: dict[str, Switch], now: datetime) -> None:
    def log(sw: Switch, when: datetime, severity: int, mnemonic: str, message: str) -> None:
        db.add(
            SyslogMessage(
                switch_id=sw.id,
                source_ip=sw.ip_address,
                facility=23,
                severity=severity,
                severity_label=SEVERITY_LABELS[severity],
                mnemonic=mnemonic,
                message=message,
                raw_message=f"<{184 + severity}>{sw.name}: %{mnemonic}: {message}",
                timestamp=when,
                received_at=when,
            )
        )

    routine = [
        (6, "SYS-6-LOGGINGHOST_STARTSTOP", "Logging to host started"),
        (5, "SYS-5-CONFIG_I", "Configured from console by admin on vty0"),
        (6, "SEC_LOGIN-6-LOGIN_SUCCESS", "Login Success [user: admin]"),
        (5, "LINEPROTO-5-UPDOWN", "Line protocol on Interface GigabitEthernet1/0/{p}, changed state to up"),
        (6, "ILPOWER-6-POWER_GRANTED", "Interface Gi1/0/{p}: Power granted"),
        (4, "CDP-4-NATIVE_VLAN_MISMATCH", "Native VLAN mismatch discovered on GigabitEthernet1/0/{p}"),
    ]
    for sw in by_name.values():
        for _ in range(130):
            when = now - timedelta(minutes=rng.uniform(5, 7 * 24 * 60))
            sev, mnem, msg = rng.choices(routine, weights=[2, 2, 5, 6, 4, 0.4])[0]
            log(sw, when, sev, mnem, msg.format(p=rng.randint(1, 23)))

    flapping = by_name["SW-HOSP-ACC-01"]
    for i in range(12):
        log(flapping, now - timedelta(minutes=200 - i * 6), 3, "LINK-3-UPDOWN",
            f"Interface GigabitEthernet1/0/8, changed state to {'down' if i % 2 == 0 else 'up'}")

    outage = now - timedelta(hours=10.5)
    log(by_name["SW-CLIN-DIST-01"], outage, 3, "LINK-3-UPDOWN", "Interface Gi1/0/3, changed state to down")
    log(by_name["SW-CLIN-DIST-01"], outage + timedelta(seconds=4), 4, "SPANTREE-4-TOPOCHANGE", "Topology change detected on VLAN 10")
    log(by_name["SW-HOSP-CORE-01"], outage + timedelta(seconds=9), 4, "SPANTREE-4-TOPOCHANGE", "Topology change detected on VLAN 10")
    log(by_name["SW-ADM-DIST-01"], outage + timedelta(seconds=15), 4, "SPANTREE-4-TOPOCHANGE", "Topology change detected on VLAN 10")

    disabled = by_name["SW-HOSP-ACC-02"]
    log(disabled, now - timedelta(hours=3), 4, "PM-4-ERR_DISABLE", "bpduguard error detected on Gi1/0/20, putting Gi1/0/20 in err-disable state")
    for i in range(9):
        log(disabled, now - timedelta(minutes=170 - i * 17), 4, "SW_MATM-4-MACFLAP_NOTIF",
            "Host 0011.2233.4455 in vlan 10 is flapping between port Gi1/0/20 and port Gi1/0/24")


_CORE_ROUTING = """ip dhcp excluded-address 10.20.10.1 10.20.10.49
ip dhcp excluded-address 10.20.10.240 10.20.10.254
!
ip dhcp pool USUARIOS
 network 10.20.10.0 255.255.255.0
 default-router 10.20.10.1
!
interface Vlan10
 ip address 10.20.10.1 255.255.255.0
!
interface Vlan20
 ip address 10.20.20.1 255.255.255.0
!
interface Vlan30
 ip address 10.20.30.1 255.255.255.0
!
interface Vlan40
 ip address 10.20.40.1 255.255.255.224
!
interface Vlan99
 ip address 10.20.99.1 255.255.255.240
!
"""


def _add_ipam(db: Session, rng: random.Random, by_name: dict[str, Switch], now: datetime) -> None:
    """A plan of addresses with a DHCP running out, a full network, a conflict
    and one network nobody registered."""
    core = by_name["SW-HOSP-CORE-01"]
    db.query(ArpEntry).filter(ArpEntry.switch_id == core.id).update({"read_at": now})
    hosp = core.site_id
    for cidr, name, status, vlan, critical in (
        ("10.20.0.0/16", "Hospital", "container", None, False), ("10.20.10.0/24", "Usuários", "active", 10, False), ("10.20.20.0/24", "Telefonia", "active", 21, False),
        ("10.20.40.0/27", "Diagnóstico por imagem", "active", 40, True), ("10.20.99.0/28", "Gerência", "active", 99, False), ("10.20.50.0/24", "Câmeras (projeto)", "reserved", 50, False),
    ):
        db.add(KnownNetwork(cidr=cidr, name=name, status=status, vlan=vlan, critical=critical, site_id=hosp))
    db.add(IpRange(start_ip="10.20.20.100", end_ip="10.20.20.180", kind="dhcp", name="Ramais"))
    macs = {vlan: list(dict.fromkeys(m.replace(".", "") for (m,) in db.query(MacEntry.mac_address).filter(MacEntry.vlan_id == vlan).order_by(MacEntry.id))) for vlan in (10, 20)}

    def seen(ip: str, vlan: int, mac: str | None = None, ago: float = 0, since: float | None = None) -> str:
        mac = mac or f"02{rng.getrandbits(40):010x}"
        first = now - timedelta(days=since or rng.uniform(ago + 1, 300))
        db.add(IpSighting(ip=ip, first_seen=first, last_seen=now - timedelta(days=ago), source="arp", mac=mac, vlan=vlan))
        db.add(IpMac(ip=ip, mac=mac, first_seen=first, last_seen=now - timedelta(days=ago)))
        if ago < 0.2:
            db.add(ArpEntry(switch_id=core.id, ip_address=ip, mac=mac, interface=f"Vlan{vlan}", vlan_id=vlan, read_at=now))
        return mac

    for n, host in enumerate(sorted(rng.sample(range(50, 240), 165))):
        seen(f"10.20.10.{host}", 10, macs[10][n] if n < len(macs[10]) else None, 0 if n % 6 else rng.uniform(1, 25))
    for host in (12, 14, 15, 33):
        seen(f"10.20.10.{host}", 10, ago=rng.uniform(60, 200))
    for n, host in enumerate(range(100, 146)):
        seen(f"10.20.20.{host}", 20, macs[20][n] if n < len(macs[20]) else None)
    for host in range(10, 24):
        seen(f"10.20.30.{host}", 30)
    for n, name in enumerate(("PACS", "Tomografo-01", "Tomografo-02", "Ressonancia", "Raio-X-01", "Raio-X-02", "Raio-X-03", "Ultrassom-01", "Ultrassom-02", "Ultrassom-03", "Mamografo", "Densitometro",
                              *(f"Laudo-{k:02d}" for k in range(1, 13)), "Impressora-Filme", "Gravador-CD")):
        ip = f"10.20.40.{n + 2}"
        mac = None if name == "Densitometro" else seen(ip, 40)
        db.add(IpAddress(ip=ip, name=name, mac=mac, owner="Engenharia clínica" if n < 12 else "TI", status="active"))
    # Two devices with the same address, seen in turns.
    db.add(IpMac(ip="10.20.40.7", mac="02aabbccdd07", first_seen=now - timedelta(hours=5), last_seen=now - timedelta(minutes=20)))
    for n, (name, status) in enumerate((("Switch core (gerência)", "active"), ("Nobreak CPD", "active"), ("Controladora Wi-Fi", "active"), ("Firewall novo", "reserved"))):
        if n and status == "active":
            seen(f"10.20.99.{n + 1}", 99)
        if n:
            db.add(IpAddress(ip=f"10.20.99.{n + 1}", name=name, status=status, owner="Infraestrutura"))


def _add_inventory(db: Session, by_name: dict[str, Switch], now: datetime) -> None:
    """Racks, what is in them and the links of two operators, one with the contract about to end."""
    from app.inventory.assets import sync_assets

    db.flush()
    sync_assets(db)
    today = now.date()
    day = lambda n: today + timedelta(days=n)  # noqa: E731
    hosp, clin = by_name["SW-HOSP-CORE-01"].site_id, by_name["SW-CLIN-DIST-01"].site_id
    cpd, floor, clinic = Rack(name="CPD, rack 1", site_id=hosp, room="CPD", u_height=42), Rack(name="Rack do 2º andar", site_id=hosp, room="Sala técnica 2A", u_height=16), Rack(name="Rack da clínica", site_id=clin, room="Recepção", u_height=12)
    db.add_all([cpd, floor, clinic])
    db.flush()
    where = {"SW-HOSP-CORE-01": (cpd, 38, 700, None), "SW-HOSP-DIST-01": (cpd, 36, 45, None), "SW-HOSP-ACC-01": (floor, 12, -200, -60), "SW-HOSP-ACC-02": (floor, 10, 30, -60), "SW-CLIN-DIST-01": (clinic, 9, 400, None), "SW-CLIN-ACC-02": (clinic, 7, 400, None)}
    for n, (name, (rack, position, warranty, support)) in enumerate(where.items(), 1):
        a = db.query(Asset).filter_by(switch_id=by_name[name].id).one()
        a.rack_id, a.position, a.asset_tag, a.warranty_until, a.support_until, a.supplier = rack.id, position, f"PAT-{n:04d}", day(warranty), day(support) if support else None, "Integradora Exemplo"
    for kind, name, maker, model, rack, position, height, face, warranty in (
        ("dio", "DIO backbone", None, "24 fibras", cpd, 42, 1, "front", None), ("patch-panel", "Patch panel A", None, "24 portas Cat6", cpd, 40, 1, "front", None), ("pdu", "Régua 1", None, "12 tomadas", cpd, 40, 1, "rear", None),
        ("router", "Roteador da operadora", None, None, cpd, 34, 1, "both", None), ("server", "SRV-VM-01", "Dell", "PowerEdge R750", cpd, 24, 2, "both", 20), ("server", "SRV-VM-02", "Dell", "PowerEdge R750", cpd, 22, 2, "both", 900),
        ("storage", "STG-01", "Dell", "ME5024", cpd, 19, 2, "both", 900), ("ups", "Nobreak CPD", "APC", "SRT 10 kVA", cpd, 1, 6, "both", 250), ("patch-panel", "Patch panel 2A", None, "24 portas Cat6", floor, 14, 1, "front", None),
        ("ups", "Nobreak 2A", "APC", "SMT 1500", floor, 1, 2, "both", -30), ("patch-panel", "Patch panel clínica", None, "24 portas Cat6", clinic, 11, 1, "front", None),
    ):
        db.add(Asset(kind=kind, name=name, manufacturer=maker, model=model, rack_id=rack.id, site_id=rack.site_id, position=position, u_height=height, face=face, status="active", warranty_until=day(warranty) if warranty else None))
    db.add(Asset(kind="switch", name="Switch reserva", manufacturer="Cisco", model="Catalyst 2960X-24PS", serial="DEMO-RESERVA", asset_tag="PAT-0050", status="stock", site_id=hosp, u_height=1, face="both"))
    edge = {i.agent_ip: i.id for i in db.query(SflowInterface).filter(SflowInterface.if_index == 1)}
    ping = {t.name: t.id for t in db.query(PingTarget)}
    main = Circuit(provider="Operadora A", cid="IPD-000123", kind="internet", site_id=hosp, down_mbps=500, up_mbps=500, monthly_cost=2890, contract_until=day(40), public_ips="203.0.113.8/29", support="0800 000 0000, cliente 4455",
                   interface_id=edge.get(by_name["SW-HOSP-ACC-01"].ip_address), ping_target_id=ping.get("Internet (operadora)"))
    db.add_all([main, Circuit(provider="Operadora B", cid="MPLS-7788", kind="mpls", site_id=clin, down_mbps=250, up_mbps=250, monthly_cost=1450, contract_until=day(420), interface_id=edge.get(by_name["SW-CLIN-ACC-02"].ip_address), ping_target_id=ping.get("Filial Norte (VPN)")),
                Circuit(provider="Operadora B", cid="LTE-0099", kind="mobile", status="planned", site_id=hosp, down_mbps=50, up_mbps=20)])
    db.flush()
    db.add_all([Contact(name="Plantão da operadora", role="Suporte 24 horas", company="Operadora A", phone="0800 000 0000", circuit_id=main.id), Contact(name="Manutenção predial", role="Energia e ar-condicionado", phone="(11) 5555-0100", email="predial@example.com", site_id=hosp)])
    ups = db.query(Asset).filter_by(name="Nobreak CPD").one()
    acc = db.query(Asset).filter_by(switch_id=by_name["SW-HOSP-ACC-02"].id).one()
    for hours, action, asset, changes, note in ((74, "note", ups, None, "Troca preventiva das baterias. Teste de carga por 10 minutos, sem falha."), (50, "update", acc, {"rack_id": [None, "Rack do 2º andar"], "position": [None, 10]}, None), (5, "note", acc, None, "Trocado o cabo do uplink, que estava com mau contato.")):
        db.add(ChangeLog(at=now - timedelta(hours=hours), username="admin", action=action, kind="asset", object_id=asset.id, label=asset.name, changes=changes, note=note))


def _add_configs(db: Session, sw: Switch, now: datetime) -> None:
    base = (
        f"! Running configuration for {sw.name}\nhostname {sw.name}\n!\nvlan 10\n name CORP_DATA\nvlan 20\n name VOIP_MED\n!\n"
        "interface Gi1/0/2\n description Estacao 02\n switchport access vlan 10\n spanning-tree bpduguard enable\n!\nntp server 192.0.2.250\n!\nend"
    )
    if sw.name == "SW-HOSP-CORE-01":
        base = base.replace("ntp server", _CORE_ROUTING + "ntp server")
    guarded = 0 if sw.name == "SW-HOSP-ACC-02" else 21
    base = base.replace("ntp server", "".join(f"interface Gi1/0/{p}\n spanning-tree portfast\n spanning-tree bpduguard enable\n storm-control broadcast level 5\n!\n" for p in range(3, guarded)) + "ntp server")
    changed = base.replace("vlan 20\n name VOIP_MED\n", "vlan 20\n name VOIP_MED\nvlan 30\n name FINANCEIRO\n").replace(
        "Estacao 02\n switchport access vlan 10", "Financeiro 02\n switchport access vlan 30"
    )
    change_day = {"SW-HOSP-ACC-02": 0, "SW-HOSP-CORE-01": 3}.get(sw.name)
    previous = None
    for d in range(6, -1, -1):
        text = changed if change_day is not None and d <= change_day else base
        added, removed = _diff_counts(previous, text)
        when = now - timedelta(days=d)
        db.add(
            SwitchConfigSnapshot(
                switch_id=sw.id,
                snapshot_date=when.date(),
                raw_config=text,
                config_hash=_hash_config(text),
                changed_from_previous=previous is not None and previous != text,
                lines_added=added,
                lines_removed=removed,
                created_at=when,
            )
        )
        previous = text


def _add_stp(db: Session, sw: Switch, root: Switch, now: datetime) -> None:
    dell = sw.vendor == "dell_os6"
    for vlan in (0,) if dell else (10, 20):
        is_root = sw is root
        unstable = sw.name == "SW-HOSP-ACC-02"
        inst = StpVlanInstance(
            switch_id=sw.id,
            vlan_id=vlan,
            mode="rstp" if dell else "rapid-pvst",
            is_root_bridge=is_root,
            root_priority=32768 + vlan,
            root_address=f"0011.aaaa.{root.id:04d}",
            bridge_priority=32768 + vlan,
            bridge_address=f"0011.aaaa.{sw.id:04d}",
            root_port=None if is_root else "Gi1/0/24",
            topology_changes=412 if unstable else 6,
            changes_per_hour=18.0 if unstable else 0.1,
            last_change_at=now - (timedelta(minutes=9) if unstable else timedelta(hours=10.5)),
        )
        inst.ports = [
            StpPortState(
                interface=f"Gi1/0/{p}",
                role="root" if p == 24 and not is_root else "alternate" if p == 23 and unstable else "designated",
                state="blocking" if p == 23 and unstable else "forwarding",
                cost=4,
                priority=128,
            )
            for p in (1, 2, 23, 24)
        ]
        db.add(inst)


def _add_links(db: Session, by_name: dict[str, Switch]) -> None:
    """The other end of every uplink, one of them with another native VLAN."""
    for name, *_, uplink, _lat, _cpu, _active in _SPECS:
        if uplink:
            sw = by_name[name]
            db.add(SwitchPort(switch_id=by_name[uplink].id, name=f"Te1/1/{sw.id % 8 + 1}", description=f"Para {name}", status="up", port_type="trunk", speed="a-1000", duplex="a-full",
                              native_vlan=1 if name == "SW-HOSP-ACC-02" else 99, is_uplink=True, uplink_remote_device=name, uplink_remote_port="Gi1/0/24"))


_ABOUT = {"switch": None, "phone": "Cisco IP Phone 8841", "host": "Windows 11 Pro"}


def _add_neighbors(db: Session, now: datetime) -> None:
    """The same devices of the ports, as LLDP tells them. One PC in three does not announce itself."""
    db.flush()
    switches = {s.name: s for s in db.query(Switch) if is_demo_address(s.ip_address)}
    for sw in switches.values():
        sw.neighbors_at = now - timedelta(hours=2)
        for p in db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id):
            peer, kind = switches.get(p.uplink_remote_device), "switch" if p.uplink_remote_device else p.connected_device_type
            if kind is None or kind == "host" and p.id % 3 == 0:
                continue
            db.add(SwitchNeighbor(
                switch_id=sw.id, local_port=p.name, protocol="LLDP", kind=kind, remote_device=p.uplink_remote_device or p.connected_device_name,
                remote_port=p.uplink_remote_port or ("Port 1" if kind == "phone" else "eth0"), remote_ip=peer.ip_address if peer else p.connected_device_ip,
                chassis_id=f"02:00:00:00:{p.id // 256 % 256:02x}:{p.id % 256:02x}", description=peer.model if peer else _ABOUT[kind],
            ))


# name, last octet, latency, jitter, chance of losing one packet, limit in ms
_DESTINATIONS = [("Internet (operadora)", 201, 14, 1.5, 0.01, None), ("Filial Norte (VPN)", 202, 42, 6, 0.35, 80), ("Servidor do ERP", 203, 1.2, 0.2, 0.0, 20)]


def _add_destinations(db: Session, rng: random.Random, now: datetime) -> None:
    for name, octet, latency, jitter, chance, limit in _DESTINATIONS:
        target = PingTarget(name=name, address=f"192.0.2.{octet}", latency_limit_ms=limit)
        db.add(target)
        db.flush()
        db.add_all(
            PingSample(target_id=target.id, recorded_at=now - timedelta(minutes=5 * n), latency_ms=round(latency * rng.uniform(0.9, 1.25), 2), jitter_ms=round(jitter * rng.uniform(0.5, 1.6), 2),
                       packet_loss_pct=20.0 if rng.random() < chance else 0.0)
            for n in range(7 * 24 * 12)
        )


# (server ip, protocol, port, mean bytes per 10 minutes per client, clients share)
_SERVICES = [
    ("10.0.0.10", 17, 53, 2e5, 1.0),
    ("10.0.0.10", 6, 445, 3e7, 0.6),
    ("10.0.0.11", 6, 88, 1e5, 0.8),
    ("10.0.0.20", 6, 104, 4e8, 0.15),
    ("10.0.0.30", 6, 1433, 6e7, 0.3),
    ("200.160.2.3", 6, 443, 9e7, 0.9),
    ("142.250.79.46", 6, 443, 1.2e8, 0.7),
    ("10.0.0.40", 17, 5060, 2e6, 0.4),
    ("52.95.163.20", 6, 443, 5e7, 0.3),  # S3 in sa-east-1
]


def _add_flows(db: Session, rng: random.Random, by_name: dict[str, Switch], now: datetime) -> None:
    """Three days of sFlow aggregates from the access switches: business-hours
    traffic, a nightly PACS backup and a host scanning the server network."""
    hosts = []
    for sw in by_name.values():
        if "-ACC-" not in sw.name:
            continue
        for n, m in enumerate(db.query(MacEntry).filter(MacEntry.switch_id == sw.id).order_by(MacEntry.id).limit(6)):
            ip = f"10.10.{sw.id % 250}.{n + 10}"
            hosts.append((sw, ip, m.mac_address.replace(".", ""), m.vlan_id))
    rows = []
    for step in range(3 * 24 * 6, 0, -1):
        ts = (now - timedelta(minutes=10 * step)).replace(second=0, microsecond=0)
        local_hour = (ts.hour - 3) % 24
        load = max(0.05, math.sin((local_hour - 7) / 12 * math.pi)) if 7 <= local_hour <= 19 else 0.05
        for sw, ip, mac, vlan in hosts:
            for server, proto, port, volume, share in _SERVICES:
                if rng.random() > share * (0.3 + load):
                    continue
                b = int(volume * load * rng.uniform(0.4, 1.6))
                for src, dst, smac, amount in ((ip, server, mac, b // 8), (server, ip, None, b)):
                    rows.append(dict(bucket=ts, switch_id=sw.id, agent_ip=sw.ip_address, src_ip=src, dst_ip=dst,
                                     protocol=proto, service_port=port, vlan=vlan, src_mac=smac, dst_mac=None if smac else mac, to_service=bool(smac),
                                     input_if=3 if smac else 1, output_if=1 if smac else 3, bytes=amount, packets=max(1, amount // 900), samples=max(1, amount // 900 // 2048),
                                     sampling_rate=2048))
        if 1 <= local_hour <= 3:  # nightly PACS backup
            rows.append(dict(bucket=ts, switch_id=by_name["SW-HOSP-DIST-01"].id, agent_ip=by_name["SW-HOSP-DIST-01"].ip_address,
                             src_ip="10.0.0.20", dst_ip="10.0.0.50", protocol=6, service_port=445, vlan=30, src_mac=None, dst_mac=None, to_service=True,
                             input_if=None, output_if=None, bytes=int(6e9 * rng.uniform(0.8, 1.2)), packets=4_000_000, samples=2000, sampling_rate=2048))
    # Two weeks of history, and one conversation that only started now.
    for ago in range(3, 16):
        day = now - timedelta(days=ago, minutes=5)
        for sw, ip, mac, vlan in hosts:
            for server, proto, port, volume, _ in _SERVICES:
                rows.append(dict(bucket=day, switch_id=sw.id, agent_ip=sw.ip_address, src_ip=server, dst_ip=ip, protocol=proto, service_port=port, vlan=vlan,
                                 src_mac=None, dst_mac=mac, to_service=False, input_if=1, output_if=3, bytes=int(volume * 20), packets=int(volume // 45),
                                 samples=max(1, int(volume // 45 // 2048)), sampling_rate=2048))
    sw, ip, mac, vlan = hosts[-1]
    rows.append(dict(bucket=now - timedelta(hours=5), switch_id=sw.id, agent_ip=sw.ip_address, src_ip=ip, dst_ip="10.0.0.50", protocol=6, service_port=3389, vlan=vlan,
                     src_mac=mac, dst_mac=None, to_service=True, tcp_flags=24, input_if=3, output_if=1, bytes=4_000_000, packets=4096, samples=2, sampling_rate=2048))
    scanner_sw, scanner_ip, scanner_mac, _ = hosts[min(5, len(hosts) - 1)]
    for minute in range(40):
        ts = (now - timedelta(minutes=minute + 5)).replace(second=0, microsecond=0)
        for port in rng.sample(range(1, 1024), 3):
            rows.append(dict(bucket=ts, switch_id=scanner_sw.id, agent_ip=scanner_sw.ip_address, src_ip=scanner_ip,
                             dst_ip="10.0.0.30", protocol=6, service_port=port, vlan=10, src_mac=scanner_mac,
                             dst_mac=None, input_if=None, output_if=None, bytes=60 * 2048, packets=2048, samples=1, sampling_rate=2048, syn_packets=2048, tcp_flags=2, to_service=True))
    db.bulk_insert_mappings(FlowRecord, rows)
    _add_firewall(db, rows, scanner_ip, now)


def _add_firewall(db: Session, flows: list[dict], scanner_ip: str, now: datetime) -> None:
    """Logs of a firewall for the scan and for the web access of the last day."""
    for old in db.query(Firewall).filter(Firewall.serial == "DEMO"):
        db.query(FirewallLog).filter(FirewallLog.firewall_id == old.id).delete(synchronize_session=False)
        db.delete(old)
    db.flush()
    if db.query(Firewall.id).filter(Firewall.source_ip == "10.0.0.1").first():
        return
    firewall = Firewall(source_ip="10.0.0.1", vendor="fortigate", name="FW-HOSP-01", serial="DEMO", authorized=True, clock_offset=0.4,
                        first_seen=now - timedelta(days=3), last_seen=now, last_log_at=now)
    db.add(firewall)
    db.flush()
    logs = []
    for f in flows:
        web = f["dst_ip"] in ("200.160.2.3", "142.250.79.46")
        scan = f["src_ip"] == scanner_ip and f["dst_ip"] == "10.0.0.30" and f.get("to_service")
        if f["bucket"] < now - timedelta(days=1) or not (web or scan):
            continue
        logs.append(dict(firewall_id=firewall.id, bucket=f["bucket"], started_at=f["bucket"], last_at=f["bucket"] + timedelta(seconds=30), src_ip=f["src_ip"],
                         dst_ip=f["dst_ip"], protocol=6, dst_port=f["service_port"], nat_src_ip="203.0.113.10" if web else None,
                         action="allowed" if web else "blocked", rule="Internet (ID 12)" if web else "Bloqueio implícito (ID 0)",
                         user="recepcao03" if f["src_ip"] == scanner_ip else None, app="HTTPS" if web else None, clock_ok=True, records=1))
    db.bulk_insert_mappings(FirewallLog, logs)


def _add_sflow_health(db: Session, rng: random.Random, by_name: dict[str, Switch], now: datetime) -> None:
    """Counters next to sampled estimates for a day; one port is off on
    purpose, as if its sampling rate were wrong in the switch."""
    agents = [sw.ip_address for sw in by_name.values()]
    for model in (SflowExporter, SflowExporterHour, SflowInterface):
        db.query(model).filter(model.agent_ip.in_(agents)).delete(synchronize_session=False)
    traffic = []
    for sw in by_name.values():
        if "-ACC-" not in sw.name:
            continue
        db.add(SflowExporter(agent_ip=sw.ip_address, source_ip=sw.ip_address, first_seen=now - timedelta(days=3), last_seen=now,
                             last_flow_at=now, last_counter_at=now, sampling_rate=2048))
        for h in range(24):
            lost = rng.randint(20, 60) if sw.name == "SW-CLIN-ACC-02" else 0
            db.add(SflowExporterHour(agent_ip=sw.ip_address, hour=now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=h),
                                     datagrams=1800, lost=lost, flow_samples=5200, counter_samples=2400, agent_drops=0, restarts=0))
        ports = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id, SwitchPort.status == "up").order_by(SwitchPort.id).all()
        chosen = [p for p in ports if p.is_uplink][:2] + [p for p in ports if not p.is_uplink][:5]
        for index, p in enumerate(chosen, 1):
            i = SflowInterface(agent_ip=sw.ip_address, if_index=index, name=p.name, name_source="mac", speed_bps=10**9, oper_up=True,
                               role_auto="internal" if p.is_uplink else "access", last_counter_at=now, last_ingress_at=now)
            db.add(i)
            db.flush()
            base = 2e8 if p.is_uplink else rng.uniform(5e6, 6e7)
            if p.is_uplink:
                # Months of daily summaries, one link growing towards its contracted speed.
                growth = 0.6e6 if sw.name == "SW-CLIN-ACC-02" else 0
                i.capacity_bps = 400_000_000 if growth else None
                for ago in range(150, 28, -1):
                    day = (now - timedelta(days=ago)).date()
                    level = (2.16e8 - growth * ago) * rng.uniform(0.95, 1.05) * (0.4 if day.weekday() >= 5 else 1)
                    db.add(InterfaceDay(interface_id=i.id, day=day, seconds=86400, in_avg=level * 0.4, out_avg=level * 0.2, in_p95=level, out_p95=level * 0.6,
                                        in_max=level * 1.1, out_max=level * 0.7))
            wrong = sw.name == "SW-HOSP-ACC-02" and index == 2
            # Uplinks get enough history to have a baseline, and one a spike.
            for step in range((29 if p.is_uplink else 1) * 24 * 12):
                ts = (now - timedelta(minutes=5 * step)).replace(second=0, microsecond=0)
                hour = (ts.hour - 3) % 24
                load = max(0.05, math.sin((hour - 7) / 12 * math.pi)) if 7 <= hour <= 19 else 0.05
                inside, outside = (int(base * load * rng.uniform(0.7, 1.3) * share * 60 / 8) for share in (1, 0.6))
                if p.is_uplink and sw.name == "SW-HOSP-ACC-01" and step < 9:
                    inside = int(9e8 * rng.uniform(0.95, 1) * 60 / 8)
                    db.add(FlowRecord(bucket=ts, switch_id=sw.id, agent_ip=sw.ip_address, src_ip="10.0.0.20", dst_ip="10.10.3.12", protocol=6,
                                      service_port=445, vlan=10, to_service=False, input_if=index, output_if=4, bytes=int(inside * 0.9), packets=inside // 1000,
                                      samples=inside // 1000 // 2048, sampling_rate=2048, counted=False))
                samples = max(20, inside // 900 // 2048)
                estimate = int(inside * rng.gauss(1, 0.1) * (0.5 if wrong else 1))
                traffic.append(dict(interface_id=i.id, resolution=60, bucket=ts, counter_seconds=300.0, in_bytes=inside * 5, out_bytes=outside * 5,
                                    in_packets=inside // 180, out_packets=outside // 180, errors=0, discards=0,
                                    max_in_bps=inside * 8 / 60, max_out_bps=outside * 8 / 60,
                                    est_in_bytes=estimate * 5, est_out_bytes=0, check_bytes=estimate * 5, check_samples=samples,
                                    in_samples=samples, out_samples=0))
    db.bulk_insert_mappings(InterfaceTraffic, traffic)
    row = capacity_settings(db)
    row.days_until = (now - timedelta(days=29)).date()
    db.query(RollupState).delete()  # aggregate again from the first demo record
    db.query(DetectionSettings).update({"baseline_at": None, "evaluated_until": None})
    for cidr, name, critical in (("10.0.0.0/24", "Servidores", False), ("10.0.0.20/32", "PACS", True)):
        if not db.query(KnownNetwork.id).filter(KnownNetwork.cidr == cidr).first():
            db.add(KnownNetwork(cidr=cidr, name=name, critical=critical, site_id=by_name["SW-HOSP-CORE-01"].site_id, vlan=None if cidr.endswith("/32") else 30))


# name, switch, port, model, clients, busy % on 2.4 and 5 GHz
_APS = [
    ("AP-Recepcao", "SW-HOSP-ACC-01", 3, "U6-Pro", 31, 78, 34),
    ("AP-UTI", "SW-HOSP-ACC-01", 6, "U6-Pro", 18, 41, 22),
    ("AP-Pronto-Socorro", "SW-HOSP-ACC-02", 2, "U7-Pro", 47, 63, 55),
    ("AP-Farmacia", "SW-HOSP-ACC-02", 20, "U6-Lite", 0, 0, 0),
    ("AP-Clinica-Espera", "SW-CLIN-ACC-02", 7, "U6-Pro", 22, 52, 29),
    ("AP-Administrativo", "SW-ADM-ACC-01", 4, "U6-Lite", 12, 35, 18),
]


def _add_wifi(db: Session, rng: random.Random, by_name: dict[str, Switch], now: datetime) -> None:
    from app.wifi.sync import update_alerts

    c = WifiController(name="UniFi Demo", host="192.0.2.200", port=8443, username="leitura", password=encrypt_secret("demo"), version="9.4.19", read_only=True, last_try_at=now, last_ok_at=now, last_sample_at=now)
    db.add(c)
    db.flush()
    site_names = {s.id: s.name for s in db.query(Site)}
    for n, (name, switch, port, model, clients, *busy) in enumerate(_APS):
        sw, down = by_name[switch], clients == 0
        radios = [
            {"band": band, "channel": channel, "width": width, "clients": round(clients * share), "busy_pct": float(b), "retries_pct": round(b * 0.3, 1), "satisfaction": 100 - b // 3}
            for band, channel, width, share, b in (("2.4", (1, 6, 11)[n % 3], 20, 0.3, busy[0]), ("5", (36, 52, 149)[n % 3], 80, 0.7, busy[1]))
        ]
        ap = WifiAp(
            controller_id=c.id, mac=f"0c1122a0b0{n:02x}", name=name, site=site_names.get(sw.site_id, "Geral"), model=model, version="6.7.10", ip=f"192.0.2.{210 + n}", state="offline" if down else "online",
            offline_since=now - timedelta(minutes=42) if down else None, uptime=None if down else 86400 * (5 + n), clients=clients, satisfaction=None if down else 100 - busy[0] // 3,
            cpu_pct=None if down else 9.0 + n, mem_pct=None if down else 48.0 + n, radios=[] if down else radios, switch_id=sw.id, switch_port=f"Gi1/0/{port}",
        )
        db.add(ap)
        db.flush()
        for k in range(12 * 24):
            at = now - timedelta(minutes=5 * k)
            if down and k < 9:
                continue
            swing = 1 if k < 13 else 0.55 + 0.45 * rng.random()
            for r in radios:
                level = r["busy_pct"] or 25
                db.add(WifiSample(ap_id=ap.id, recorded_at=at, band=r["band"], clients=round((r["clients"] or 4) * swing), busy_pct=round(level * swing, 1), retries_pct=round(level * swing * 0.3, 1)))
        for k in range(clients):
            wide = k >= clients * 0.3
            db.add(WifiClient(
                ap_id=ap.id, mac=f"{rng.getrandbits(48):012x}", name=f"{('NB', 'CEL', 'TABLET')[k % 3]}-{switch[3:7]}-{n}{k:02d}", ip=f"192.0.2.{100 + k}", ssid="Hosp-Corporativo" if k % 3 else "Hosp-Visitantes", band="5" if wide else "2.4",
                channel=radios[wide]["channel"], signal=-79 if n == 2 and k < 5 else rng.randint(-70, -45), vlan=10 if k % 3 else 30, satisfaction=rng.randint(70, 100), uptime=rng.randint(300, 30000),
            ))
    db.flush()
    update_alerts(db, c.id, now)


def _add_servers(db: Session, rng: random.Random, now: datetime) -> None:
    """A vCenter with two hosts, a Proxmox, one server read from the inside, its
    management card and a UPS, with a few things to fix."""
    from app.inventory.assets import sync_assets
    from app.servers.sync import link

    gb, tb = 2**30, 2**40
    creds = {}
    for kind, name, user in (("vmware", "Leitura no vCenter", "leitura@vsphere.local"), ("proxmox", "Token do Proxmox", "leitura@pve!dctools"), ("ssh", "Leitura nos servidores", "svc-leitura"), ("redfish", "Leitura no iDRAC", "leitura"), ("snmp", "SNMP dos nobreaks", None)):
        creds[kind] = ServerCredential(name=name, kind=kind, username=user, secret=encrypt_secret('{"password": "demo"}'), options={"version": "2c", "auth_protocol": None, "priv_protocol": None} if kind == "snmp" else {})
        db.add(creds[kind])
    db.flush()

    def source(name: str, kind: str, last: int, credential: str, port: int, version: str | None = None, **more: Any) -> ServerSource:
        row = ServerSource(name=name, kind=kind, host=f"192.0.2.{last}", port=port, credential_id=creds[credential].id, version=version, warnings=[], last_try_at=now, last_ok_at=now, **more)
        db.add(row)
        db.flush()
        return row

    vc, pve = source("vCenter do CPD", "vcenter", 210, "vmware", 443, "8.0.3"), source("Proxmox da clínica", "proxmox", 211, "proxmox", 8006, "8.4.1", read_only=True)
    lin, idrac = source("SRV-ERP por dentro", "linux", 212, "ssh", 22, "5.4.0-216"), source("iDRAC do SRV-VM-02", "redfish", 213, "redfish", 443, "7.10")
    ups = source("Nobreak CPD", "snmp", 214, "snmp", 161, device="ups")

    def machine(src: ServerSource, key: str, kind: str, name: str, cpu: float | None, mem: int | None, used: float | None, **more: Any) -> Machine:
        state = more.pop("state", "on")
        row = Machine(source_id=src.id, key=key, kind=kind, name=name, state=state, cpu_pct=cpu if state == "on" else None, mem_total=mem, mem_used=int(mem * used) if mem and used and state == "on" else None,
                      first_seen=now - timedelta(days=200), **{f: more.pop(f, []) for f in ("macs", "ips", "disks", "services", "ports", "programs", "snapshots", "parts")}, **more)
        db.add(row)
        db.flush()
        if state == "on" and cpu is not None:
            full = max((100 * d["used"] / d["total"] for d in row.disks), default=None)
            for n in range(7 * 96):
                at = now - timedelta(minutes=15 * n)
                swing = 0.75 + 0.35 * math.sin((at.hour + at.minute / 60 - 9) / 24 * 2 * math.pi) + rng.uniform(-0.06, 0.06) if n > 5 else 1 + rng.uniform(-0.02, 0.02)
                db.add(MachineSample(machine_id=row.id, recorded_at=at, cpu_pct=round(min(100, cpu * swing), 1), mem_pct=round(100 * used * (0.97 + rng.uniform(0, 0.03)), 1) if used else None, disk_pct=round(full - n * 0.004, 1) if full else None))
        return row

    disk = lambda name, total, pct: {"name": name, "total": int(total * gb), "used": int(total * gb * pct / 100)}  # noqa: E731
    host = {"kind": "host", "cluster": "Produção", "os": "VMware ESXi 8.0.3 build-24022510", "kernel": "24022510", "manufacturer": "Dell Inc.", "model": "PowerEdge R750", "cpu_model": "Intel Xeon Gold 6338", "cpu_count": 64}
    machine(vc, "host-1", name="SRV-VM-01", cpu=46, mem=512 * gb, used=0.71, serial="DEMOVM1", uptime=86400 * 143, ips=["10.20.99.5"], macs=["025000000001"], health="ok", **host)
    machine(vc, "host-2", name="SRV-VM-02", cpu=58, mem=512 * gb, used=0.93, serial="DEMOVM2", uptime=86400 * 143, ips=["10.20.99.6"], macs=["025000000002"], health="ok", **host)
    part = lambda group, name, value, state="ok": {"group": group, "name": name, "state": state, "value": value}  # noqa: E731
    machine(idrac, "System.Embedded.1", "server", "SRV-VM-02", None, 512 * gb, None, virtual=False, manufacturer="Dell Inc.", model="PowerEdge R750", serial="DEMOVM2", health="warn", parts=[
        part("Fonte", "PSU 1", "1400 W"), part("Fonte", "PSU 2", "1400 W", "warn"), part("Temperatura", "Entrada de ar", "24 °C"), part("Temperatura", "CPU 1", "58 °C"), part("Energia", "Consumo", "412 W"),
        *(part("Ventoinha", f"Fan {k}", f"{7200 + 40 * k} RPM") for k in range(1, 5)), *(part("Disco", f"Disco {k}", "960 GB SSD") for k in range(4)), part("Firmware", "BIOS", "1.14.1", "unknown"), part("Firmware", "Placa de gerência", "7.10", "unknown"),
    ])
    old = (now - timedelta(days=48)).replace(microsecond=0).isoformat()
    for n, (name, parent, system, cpu, mem, used, vcpu, ips, note, disks, more) in enumerate((
        ("SRV-ERP", 1, "Ubuntu Linux (64-bit)", 34, 32, 0.4, 8, ["10.20.99.8"], "Aplicação: ERP hospitalar\nResponsável: Sistemas (TI)\nSetores: Faturamento, Recepção, Farmácia\nAmbiente: Produção\nCriticidade: alta", [disk("/", 80, 61)], {}),
        ("SRV-BANCO", 2, "Microsoft Windows Server 2019 (64-bit)", 61, 128, 0.88, 16, ["10.20.99.9"], "Aplicação: Banco de dados do ERP\nResponsável: Sistemas (TI)\nSetores: Todos, pelo ERP\nAmbiente: Produção\nCriticidade: alta", [disk("C:\\", 120, 54), disk("D:\\", 1800, 96)], {}),
        ("SRV-PACS", 1, "Microsoft Windows Server 2016 (64-bit)", 27, 64, 0.52, 8, ["10.20.40.2"], "Aplicação: PACS\nResponsável: Engenharia clínica\nSetores: Radiologia\nAmbiente: Produção", [disk("C:\\", 120, 44), disk("E:\\", 8000, 78)], {}),
        ("SRV-AD-01", 1, "Microsoft Windows Server 2022 (64-bit)", 8, 16, 0.35, 4, ["10.20.99.10"], "Aplicação: Active Directory e DNS\nResponsável: Infraestrutura\nSetores: Todos", [disk("C:\\", 100, 38)], {}),
        ("SRV-ARQUIVOS", 2, "Microsoft Windows Server 2012 (64-bit)", 12, 16, 0.44, 4, ["10.20.99.11"], None, [disk("C:\\", 100, 71), disk("F:\\", 4000, 88)], {"snapshots": [{"name": "antes da migração", "at": old}]}),
        ("SRV-HOMOLOGACAO", 2, "Debian GNU/Linux 12 (64-bit)", 4, 8, 0.2, 2, [], None, [], {"state": "off", "guest_tools": "stopped"}),
    ), 1):
        machine(vc, f"vm-{n}", "vm", name, cpu, mem * gb, used, parent_key=f"host-{parent}", virtual=True, os=system, cpu_count=vcpu, ips=ips, macs=[f"0250000001{n:02x}"], annotation=note, disks=disks, uptime=86400 * (20 + n), hostname=name.lower(), **{"guest_tools": "running"} | more)
    machine(lin, "self", "server", "srv-erp", 31, 32 * gb, 0.63, os="Ubuntu 20.04.6 LTS", kernel="Linux 5.4.0-216", virtual=True, manufacturer="VMware, Inc.", hostname="srv-erp", cpu_count=8, uptime=86400 * 21, ips=["10.20.99.8"], macs=["025000000101"],
            disks=[disk("/", 80, 61), disk("/var/lib/erp", 400, 72)], services=["cron", "erp-api", "erp-worker", "nginx", "postgresql", "rsyslog", "ssh"], ports=[22, 80, 443, 5432])
    machine(pve, "node/pve-clinica", "host", "pve-clinica", 22, 128 * gb, 0.41, os="Proxmox VE 8.4.1", kernel="6.8.12-9-pve", cpu_model="AMD EPYC 7313P", cpu_count=32, uptime=86400 * 64, ips=["10.20.99.12"], disks=[disk("/", 94, 23)])
    for vmid, kind, name, state, system, cpu, mem, ip, note in ((100, "vm", "clinica-agenda", "on", "Debian GNU/Linux 12 (bookworm)", 11, 8, "10.20.99.13", "Aplicação: Agenda\nResponsável: Coordenação da clínica\nSetores: Recepção"), (101, "vm", "clinica-backup", "on", "Debian GNU/Linux 10 (buster)", 6, 4, "10.20.99.14", None), (200, "container", "dns-clinica", "on", "Debian", 2, 1, "10.20.99.15", "Aplicação: DNS\nResponsável: Infraestrutura")):
        machine(pve, f"guest/{vmid}", kind, name, cpu, mem * gb, 0.45, state=state, parent_key="node/pve-clinica", virtual=True, os=system, cpu_count=2, ips=[ip], macs=[f"0250000002{vmid % 256:02x}"], annotation=note, uptime=86400 * 30, disks=[disk("/", 40, 52)], guest_tools=None if kind == "container" else "running")
    machine(ups, "self", "ups", "Nobreak CPD", None, None, None, manufacturer="APC", model="Smart-UPS SRT 10000", serial="DEMOUPS1", health="fault", uptime=86400 * 400, ips=["10.20.99.2"],
            power={"source": "mains", "charge_pct": 100, "minutes": 27, "load_pct": 58, "input_volts": 219, "temperature": 31, "battery_low": False, "replace_battery": True})
    for src, key, name, kind, total, pct, shared in ((vc, "ds-1", "STG-01-LUN0", "VMFS", 20, 91, True), (vc, "ds-2", "STG-01-LUN1", "VMFS", 20, 64, True), (vc, "ds-3", "local-srv-vm-01", "VMFS", 0.4, 12, False), (pve, "local-zfs", "local-zfs", "zfspool", 7, 48, False), (pve, "nfs-backup", "nfs-backup", "nfs", 12, 73, True)):
        db.add(Datastore(source_id=src.id, key=key, name=name, kind=kind, total=int(total * tb), used=int(total * tb * pct / 100), shared=shared, available=True))
    db.flush()
    link(db)
    db.commit()
    sync_assets(db)


def seed_demo(db: Session) -> None:
    rng = random.Random(42)
    now = datetime.utcnow()
    sites = {s.name: s.id for s in db.query(Site).all()}
    by_name: dict[str, Switch] = {}

    for name, octet, site, vendor, model, uplink, latency, cpu, active in _SPECS:
        sw = Switch(
            name=name,
            hostname=name,
            ip_address=f"192.0.2.{octet}",
            site_id=sites.get(site),
            vendor=vendor,
            model=model,
            username="admin",
            password=encrypt_secret("demo"),
            status="online",
            last_collected_at=now - timedelta(days=12 if name == "SW-ADM-ACC-01" else 0, hours=2),
        )
        db.add(sw)
        db.flush()
        by_name[name] = sw
        _add_ports(db, rng, sw, uplink, active)
        _add_hardware(db, random.Random(octet), sw, now)
        db.add(Vlan(switch_id=sw.id, vlan_id=10, name="CORP_DATA", status="active"))
        db.add(Vlan(switch_id=sw.id, vlan_id=20, name="VOZ" if site == "Sede Adm" else "VOIP_MED", status="active"))
        _add_metrics(db, rng, sw, latency, cpu, now)
        _add_configs(db, sw, now)
        if vendor != "extreme_exos":
            _add_stp(db, sw, by_name["SW-HOSP-CORE-01"], now)

    _add_links(db, by_name)
    _add_neighbors(db, now)
    _add_destinations(db, rng, now)
    core, dist = by_name["SW-HOSP-CORE-01"], by_name["SW-HOSP-DIST-01"]
    db.add(StpRootChange(switch_id=dist.id, vlan_id=10, old_root=f"0011.aaaa.{dist.id:04d}", new_root=f"0011.aaaa.{core.id:04d}", seen_at=now - timedelta(hours=10.4)))
    _add_syslogs(db, rng, by_name, now)
    db.flush()
    _add_flows(db, rng, by_name, now)
    _add_sflow_health(db, rng, by_name, now)
    _add_wifi(db, rng, by_name, now)
    _add_ipam(db, random.Random(7), by_name, now)
    _add_inventory(db, by_name, now)
    _add_servers(db, random.Random(11), now)

    diagram = ManualTopology(name="Topologia Geral (Demo)")
    db.add(diagram)
    db.flush()
    nodes: dict[str, int] = {}
    for spec, (x, y) in zip(_SPECS, _POSITIONS):
        node = ManualTopologyNode(diagram_id=diagram.id, switch_id=by_name[spec[0]].id, label=spec[0], icon="switch", x=x, y=y)
        db.add(node)
        db.flush()
        nodes[spec[0]] = node.id
    for spec in _SPECS:
        if spec[5]:
            db.add(ManualTopologyEdge(diagram_id=diagram.id, from_node_id=nodes[spec[5]], to_node_id=nodes[spec[0]]))
    db.commit()
