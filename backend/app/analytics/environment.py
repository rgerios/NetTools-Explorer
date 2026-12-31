"""Environment-wide analysis: health score, time series and actionable findings."""

import re
from calendar import timegm
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import BigInteger, Float, and_, case, cast, extract, func, or_
from sqlalchemy.orm import Session

from app.analytics.syslog_insights import build_syslog_briefing
from app.collectors.parsers import normalize_port_name
from app.models import (
    MacEntry,
    Site,
    StpVlanInstance,
    Switch,
    SwitchConfigSnapshot,
    SwitchMetric,
    SwitchPort,
    SyslogMessage,
    Vlan,
    WifiAp,
)

_BUCKETS = [(6, 600), (12, 900), (24, 1800), (72, 7200), (168, 14400), (720, 43200)]
_SWITCH_PENALTY = {"critical": 35, "warning": 12, "info": 3}
_GLOBAL_PENALTY = {"critical": 10, "warning": 4, "info": 1}
_SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}

HUB_MAC_THRESHOLD = 5
STALE_COLLECTION_DAYS = 7
PORT_CAPACITY_WARN = 0.9
CPU_WARN, CPU_CRITICAL = 70, 90

# A sample taken before `reachable` existed with 100% ICMP loss is ambiguous
# (ICMP may just be filtered), so it stays NULL and is left out of averages.
_reachable = case(
    (SwitchMetric.reachable.isnot(None), SwitchMetric.reachable),
    (SwitchMetric.packet_loss_pct < 100, True),
    else_=None,
)
_up = case((_reachable.is_(True), 1.0), (_reachable.is_(False), 0.0), else_=None)
# Total ICMP loss on a device that answers on its management port is a filter,
# not packet loss.
_icmp_loss = case(
    (and_(SwitchMetric.packet_loss_pct >= 100, or_(SwitchMetric.reachable.is_(True), SwitchMetric.reachable.is_(None))), None),
    else_=SwitchMetric.packet_loss_pct,
)


def bucket_seconds_for(hours: int) -> int:
    return next((size for limit, size in _BUCKETS if hours <= limit), 43200)


def _bucket_col(column, size: int):
    return cast(func.floor(extract("epoch", column) / size), BigInteger) * size


def _bucket_range(since: datetime, now: datetime, size: int) -> list[int]:
    first = timegm(since.timetuple()) // size * size
    last = timegm(now.timetuple()) // size * size
    return list(range(first, last + 1, size))


def _r(value: Optional[float], digits: int = 1) -> Optional[float]:
    return round(float(value), digits) if value is not None else None


def metric_series(db: Session, hours: int, switch_id: Optional[int] = None) -> dict[str, Any]:
    now = datetime.utcnow()
    since = now - timedelta(hours=hours)
    size = bucket_seconds_for(hours)
    bucket = _bucket_col(SwitchMetric.recorded_at, size)
    q = db.query(
        bucket.label("t"),
        func.avg(SwitchMetric.latency_ms),
        func.max(SwitchMetric.latency_ms),
        func.avg(_icmp_loss),
        func.avg(SwitchMetric.cpu_pct),
        func.max(SwitchMetric.cpu_pct),
        func.avg(_up),
    ).filter(SwitchMetric.recorded_at >= since)
    if switch_id is not None:
        q = q.filter(SwitchMetric.switch_id == switch_id)
    rows = {r[0]: r for r in q.group_by(bucket).all()}

    series = []
    for t in _bucket_range(since, now, size):
        r = rows.get(t)
        series.append(
            {
                "t": t,
                "latency_ms": _r(r[1], 2) if r else None,
                "latency_max_ms": _r(r[2], 2) if r else None,
                "packet_loss_pct": _r(r[3], 2) if r else None,
                "cpu_pct": _r(r[4]) if r else None,
                "cpu_max_pct": _r(r[5]) if r else None,
                "availability_pct": _r(r[6] * 100, 2) if r and r[6] is not None else None,
            }
        )
    return {"bucket_seconds": size, "series": series}


def _metric_summary(db: Session, start: datetime, end: datetime) -> dict[str, Any]:
    r = (
        db.query(func.avg(_up), func.avg(SwitchMetric.latency_ms), func.avg(_icmp_loss), func.avg(SwitchMetric.cpu_pct))
        .filter(SwitchMetric.recorded_at >= start, SwitchMetric.recorded_at < end)
        .one()
    )
    return {
        "availability_pct": _r(r[0] * 100, 2) if r[0] is not None else None,
        "latency_ms": _r(r[1], 2),
        "packet_loss_pct": _r(r[2], 2),
        "cpu_pct": _r(r[3]),
    }


def _event_counts(db: Session, start: datetime, end: datetime) -> dict[str, int]:
    total, critical = (
        db.query(func.count(SyslogMessage.id), func.count(case((SyslogMessage.severity <= 3, 1))))
        .filter(SyslogMessage.received_at >= start, SyslogMessage.received_at < end)
        .one()
    )
    return {"events": total, "critical_events": critical}


def _latency_anomalies(db: Session, now: datetime) -> dict[int, dict[str, float]]:
    """Compare each switch's last hour to its own previous 7 days."""
    recent_start = now - timedelta(hours=1)

    def stats(start: datetime, end: datetime):
        return {
            r[0]: r
            for r in db.query(
                SwitchMetric.switch_id,
                func.count(SwitchMetric.latency_ms),
                func.avg(SwitchMetric.latency_ms),
                cast(func.coalesce(func.stddev_samp(SwitchMetric.latency_ms), 0), Float),
            )
            .filter(SwitchMetric.recorded_at >= start, SwitchMetric.recorded_at < end)
            .group_by(SwitchMetric.switch_id)
        }

    baseline = stats(now - timedelta(days=7), recent_start)
    recent = stats(recent_start, now)
    out = {}
    for sid, (_, n, avg, _sd) in recent.items():
        base = baseline.get(sid)
        if not base or n < 3 or base[1] < 30:
            continue
        if avg > base[2] + 3 * base[3] and avg > base[2] * 1.5 and avg - base[2] > 5:
            out[sid] = {"now": round(avg, 1), "baseline": round(base[2], 1)}
    return out


def short_name(name: str) -> str:
    return name.strip().lower().split(".")[0]


def switch_ids_by_name(switches: list[Switch]) -> dict[str, int]:
    return {short_name(n): sw.id for sw in switches for n in (sw.name, sw.hostname) if n}


def blast_radius(
    switches: list[Switch], ports: list[SwitchPort], stp_roots: frozenset[int] = frozenset()
) -> dict[int, dict[str, Any]]:
    """For each switch, what loses connectivity if it fails.

    The best-connected switch of each connected group is taken as its core
    (the STP root bridge breaks ties);
    a switch is "isolated" when it can no longer reach that core. If the core
    itself fails, everything behind it is isolated."""
    ids_by_name = switch_ids_by_name(switches)
    neighbors: dict[int, set[int]] = {sw.id: set() for sw in switches}
    endpoints: Counter = Counter()
    for p in ports:
        if p.status == "up" and not p.is_uplink:
            endpoints[p.switch_id] += 1
        if p.is_uplink and p.uplink_remote_device:
            target = ids_by_name.get(short_name(p.uplink_remote_device))
            if target and target != p.switch_id:
                neighbors[p.switch_id].add(target)
                neighbors[target].add(p.switch_id)

    def reach(start: int, removed: Optional[int] = None) -> set[int]:
        seen, queue = {start}, deque([start])
        while queue:
            for n in neighbors[queue.popleft()]:
                if n != removed and n not in seen:
                    seen.add(n)
                    queue.append(n)
        return seen

    result = {}
    visited: set[int] = set()
    for sw in switches:
        if sw.id in visited:
            continue
        group = reach(sw.id)
        visited |= group
        core = max(group, key=lambda i: (len(neighbors[i]), i in stp_roots, endpoints[i], -i))
        for sid in group:
            isolated = group - {sid} if sid == core else group - {sid} - reach(core, removed=sid)
            result[sid] = {
                "is_core": sid == core and len(group) > 1,
                "isolated_ids": sorted(isolated),
                "ports_affected": endpoints[sid] + sum(endpoints[i] for i in isolated),
            }
    return result


def _port_usage(ports: list[SwitchPort]) -> dict[str, int]:
    usage = {"uplink": 0, "phone": 0, "host": 0, "other": 0, "free": 0, "error": 0}
    for p in ports:
        if p.status == "err-disabled":
            usage["error"] += 1
        elif p.status != "up":
            usage["free"] += 1
        elif p.is_uplink:
            usage["uplink"] += 1
        elif p.connected_device_type in ("phone", "host"):
            usage[p.connected_device_type] += 1
        else:
            usage["other"] += 1
    return usage


def _config_impact(db: Session, now: datetime, since: datetime) -> list[dict[str, Any]]:
    """Config versions whose switch logged clearly more warnings afterwards.

    Snapshots are daily, so the change itself happened up to 24h before the
    snapshot; both compared windows are 48h long, split at that point."""
    day = timedelta(hours=24)
    out = []
    snaps = (
        db.query(SwitchConfigSnapshot)
        .filter(SwitchConfigSnapshot.changed_from_previous.is_(True), SwitchConfigSnapshot.created_at >= since)
        .all()
    )
    for s in snaps:
        def count(start: datetime, end: datetime) -> int:
            return (
                db.query(func.count(SyslogMessage.id))
                .filter(
                    SyslogMessage.switch_id == s.switch_id,
                    SyslogMessage.severity <= 4,
                    SyslogMessage.received_at >= start,
                    SyslogMessage.received_at < end,
                )
                .scalar()
            )

        before = count(s.created_at - 3 * day, s.created_at - day)
        after = count(s.created_at - day, min(s.created_at + day, now))
        if after >= 5 and after >= 3 * max(before, 1):
            out.append({"snapshot": s, "before": before, "after": after})
    return out


def _is_half_or_slow(p: SwitchPort) -> bool:
    if p.status != "up":
        return False
    return "half" in (p.duplex or "").lower() or bool(re.fullmatch(r"(a-)?100?", (p.speed or "").lower()))


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _list(items: list[str], limit: int = 4) -> str:
    extra = len(items) - limit
    return ", ".join(items[:limit]) + (f" e mais {extra}" if extra > 0 else "")


def build_environment_overview(db: Session, hours: int = 24) -> dict[str, Any]:
    now = datetime.utcnow()
    since = now - timedelta(hours=hours)
    size = bucket_seconds_for(hours)
    buckets = _bucket_range(since, now, size)

    switches = db.query(Switch).order_by(Switch.name).all()
    sites = {s.id: s for s in db.query(Site).all()}
    by_id = {sw.id: sw for sw in switches}
    all_ports = db.query(SwitchPort).all()
    ports_by_switch: dict[int, list[SwitchPort]] = defaultdict(list)
    for p in all_ports:
        ports_by_switch[p.switch_id].append(p)

    from app.diagnostics.checks import checklist, run_checks
    from app.diagnostics.settings import get_settings as diagnostic_settings
    from app.detection.anomaly import alert_findings
    from app.flows.monitoring import sflow_findings
    from app.inventory.assets import inventory_findings
    from app.ipam.health import ipam_findings
    from app.servers.view import server_findings
    from app.wifi.health import wifi_findings

    limits = diagnostic_settings(db)
    findings: list[dict[str, Any]] = []

    def add(severity: str, category: str, title: str, detail: str, action: str, switch_id: Optional[int] = None, tab: str = "switches"):
        findings.append(
            {
                "id": f"{category}-{switch_id or 'env'}-{len(findings)}",
                "severity": severity,
                "category": category,
                "title": title,
                "detail": detail,
                "action": action,
                "switch_id": switch_id,
                "switch_name": by_id[switch_id].name if switch_id in by_id else None,
                "tab": tab,
            }
        )

    # --- metrics per switch and bucket ---
    m_bucket = _bucket_col(SwitchMetric.recorded_at, size)
    cells: dict[int, dict[int, Any]] = defaultdict(dict)
    for sid, t, up, lat, lost in (
        db.query(SwitchMetric.switch_id, m_bucket, func.avg(_up), func.avg(SwitchMetric.latency_ms), func.avg(_icmp_loss))
        .filter(SwitchMetric.recorded_at >= since)
        .group_by(SwitchMetric.switch_id, m_bucket)
    ):
        cells[sid][t] = (up, lat, lost)
    metric_totals = {
        r[0]: r
        for r in db.query(
            SwitchMetric.switch_id,
            func.avg(_up),
            func.avg(SwitchMetric.latency_ms),
            func.percentile_cont(0.95).within_group(SwitchMetric.latency_ms.asc()),
            func.avg(_icmp_loss),
            func.avg(SwitchMetric.cpu_pct),
        )
        .filter(SwitchMetric.recorded_at >= since)
        .group_by(SwitchMetric.switch_id)
    }
    # Loss/CPU alerts look at the last hour: a finding must describe the present.
    recent_health = {
        r[0]: r
        for r in db.query(SwitchMetric.switch_id, func.avg(_icmp_loss), func.avg(SwitchMetric.cpu_pct), func.avg(SwitchMetric.latency_ms), func.avg(SwitchMetric.jitter_ms))
        .filter(SwitchMetric.recorded_at >= now - timedelta(hours=1))
        .group_by(SwitchMetric.switch_id)
    }

    # --- events per switch and bucket ---
    e_bucket = _bucket_col(SyslogMessage.received_at, size)
    timeline = {t: [0, 0, 0] for t in buckets}
    events_grid: dict[Optional[int], Counter] = defaultdict(Counter)
    critical_by_switch: Counter = Counter()
    for sid, t, crit, warn, total in (
        db.query(
            SyslogMessage.switch_id,
            e_bucket,
            func.count(case((SyslogMessage.severity <= 3, 1))),
            func.count(case((SyslogMessage.severity == 4, 1))),
            func.count(SyslogMessage.id),
        )
        .filter(SyslogMessage.received_at >= since)
        .group_by(SyslogMessage.switch_id, e_bucket)
    ):
        events_grid[sid][t] = total
        critical_by_switch[sid] += crit
        if t in timeline:
            for i, v in enumerate((crit, warn, total - crit - warn)):
                timeline[t][i] += v

    stp_roots = frozenset(
        sid for (sid,) in db.query(StpVlanInstance.switch_id).filter(StpVlanInstance.is_root_bridge.is_(True))
    )
    impact = blast_radius(switches, all_ports, stp_roots)
    anomalies = _latency_anomalies(db, now)

    # --- findings: per switch ---
    for sw in switches:
        ports = ports_by_switch[sw.id]
        if sw.status == "offline":
            reach = impact[sw.id]["isolated_ids"]
            extra = f" Pode estar isolando {_list([by_id[i].name for i in reach])}." if reach else ""
            add("critical", "offline", f"{sw.name} está offline", f"Não responde em {sw.ip_address}.{extra}",
                "Verifique energia, uplink e o equipamento vizinho.", sw.id, "status")

        rh = recent_health.get(sw.id)
        if rh and sw.status != "offline":
            if rh[1] is not None and rh[1] >= limits.loss_warn_pct:
                add("critical" if rh[1] >= limits.loss_critical_pct else "warning", "loss", f"Perda de pacotes em {sw.name}",
                    f"Média de {rh[1]:.1f}% na última hora.", "Procure erros de CRC e saturação no uplink.", sw.id, "insights")
            if rh[2] is not None and rh[2] >= CPU_WARN:
                add("critical" if rh[2] >= CPU_CRITICAL else "warning", "cpu", f"CPU alta em {sw.name}",
                    f"Média de {rh[2]:.0f}% na última hora.", "Verifique processos, loops e tráfego de broadcast.", sw.id, "insights")
        if sw.id in anomalies:
            a = anomalies[sw.id]
            add("warning", "latency", f"Latência fora do padrão em {sw.name}",
                f"{a['now']} ms na última hora, contra {a['baseline']} ms habituais (média de 7 dias).",
                "Compare com a carga do uplink e mudanças recentes.", sw.id, "insights")
        elif rh and rh[3] is not None and rh[3] > limits.latency_limit_ms:
            add("warning", "latency", f"Latência alta em {sw.name}", f"Média de {rh[3]:.0f} ms na última hora, acima do limite de {limits.latency_limit_ms:.0f} ms.",
                "Compare com a carga do uplink e mudanças recentes.", sw.id, "insights")
        elif rh and rh[4] is not None and rh[4] > limits.jitter_limit_ms:
            add("warning", "latency", f"Latência instável em {sw.name}", f"Variação de {rh[4]:.0f} ms na última hora, acima do limite de {limits.jitter_limit_ms:.0f} ms.",
                "Procure link cheio ou CPU alta.", sw.id, "insights")

        err = [p.name for p in ports if p.status == "err-disabled"]
        if err:
            add("critical", "err-disabled", f"{_plural(len(err), 'porta', 'portas')} em err-disabled em {sw.name}", _list(err),
                "Descubra a causa (BPDU guard, port-security, link-flap) antes de reativar.", sw.id)

        slow = [f"{p.name} ({p.speed or '?'}, {p.duplex or '?'})" for p in ports if _is_half_or_slow(p)]
        if slow:
            add("info", "slow-port", f"{_plural(len(slow), 'porta lenta', 'portas lentas')} ou half-duplex em {sw.name}", _list(slow),
                "Costuma ser cabo ruim, dispositivo antigo ou negociação incorreta.", sw.id)

        up = sum(p.status == "up" for p in ports)
        if len(ports) >= 8 and up / len(ports) >= PORT_CAPACITY_WARN:
            add("warning", "capacity", f"{sw.name} quase sem portas livres", f"{up} de {len(ports)} portas em uso.",
                "Planeje expansão ou redistribuição de pontos.", sw.id)

        if sw.last_collected_at is None:
            add("info", "stale", f"{sw.name} nunca foi coletado", "Portas, VLANs e MACs ainda não estão documentados.",
                "Execute a coleta na tela Switches.", sw.id)
        elif now - sw.last_collected_at > timedelta(days=STALE_COLLECTION_DAYS):
            add("info", "stale", f"Documentação de {sw.name} desatualizada",
                f"Última coleta há {(now - sw.last_collected_at).days} dias.", "Execute uma nova coleta.", sw.id)

        if len(impact[sw.id]["isolated_ids"]) >= 2:
            names = [by_id[i].name for i in impact[sw.id]["isolated_ids"]]
            add("info", "spof", f"{sw.name} é ponto único de falha",
                f"Se cair, isola {len(names)} switches: {_list(names)}.",
                "Avalie um uplink redundante para os switches atrás dele.", sw.id, "topology")

    # --- findings: MAC table ---
    # Behind an access point there are many MACs, that move between them.
    with_ap = {(sid, normalize_port_name(port)) for sid, port in db.query(WifiAp.switch_id, WifiAp.switch_port).filter(WifiAp.switch_id.isnot(None))}
    access = {
        key: p.name
        for p in all_ports
        if p.port_type == "access" and not p.is_uplink and (key := (p.switch_id, normalize_port_name(p.name))) not in with_ap
    }
    macs_on_port: dict[tuple[int, str], set[str]] = defaultdict(set)
    switches_of_mac: dict[str, set[int]] = defaultdict(set)
    for sid, port_name, mac in db.query(MacEntry.switch_id, MacEntry.port_name, MacEntry.mac_address):
        key = (sid, normalize_port_name(port_name))
        if key in access:
            macs_on_port[key].add(mac)
            switches_of_mac[mac].add(sid)
    for (sid, port), macs in sorted(macs_on_port.items(), key=lambda kv: -len(kv[1])):
        if len(macs) >= HUB_MAC_THRESHOLD and sid in by_id:
            add("warning", "rogue", f"Possível switch não gerenciado em {by_id[sid].name}",
                f"{len(macs)} MACs diferentes na porta de acesso {access[(sid, port)]}.",
                "Confirme no local se há um hub, switch ou AP não documentado.", sid)
    duplicated = {m: s for m, s in switches_of_mac.items() if len(s) > 1}
    if duplicated:
        mac, sids = next(iter(duplicated.items()))
        add("warning", "mac-dup", f"{_plural(len(duplicated), 'MAC', 'MACs')} em portas de acesso de mais de um switch",
            f"Exemplo: {mac} em {_list([by_id[i].name for i in sids if i in by_id])}.",
            "Pode ser loop, dispositivo que mudou de lugar ou coleta antiga.", tab="macs")

    # --- findings: VLAN ---
    vlan_names: dict[int, set[str]] = defaultdict(set)
    for vid, name in db.query(Vlan.vlan_id, Vlan.name):
        if vid != 1 and not re.fullmatch(r"VLAN0*\d+", name, re.IGNORECASE):
            vlan_names[vid].add(name.upper())
    clashes = {v: sorted(n) for v, n in vlan_names.items() if len(n) > 1}
    if clashes:
        add("info", "vlan-names", f"{_plural(len(clashes), 'VLAN', 'VLANs')} com nomes diferentes entre switches",
            _list([f"VLAN {v}: {' / '.join(n)}" for v, n in sorted(clashes.items())], 3), "Padronize os nomes para evitar erro de operação.")

    # --- findings: syslog patterns and config changes ---
    briefing = build_syslog_briefing(db, hours=hours)
    for f in briefing["flapping_ports"]:
        add("critical" if f["occurrences"] >= 10 else "warning", "flapping", f"Porta {f['interface'].title().replace('Gigabitethernet', 'Gi')} oscilando em {f['switch_name']}",
            f"{f['occurrences']} mudanças de estado no período.", "Teste cabo, transceiver e o dispositivo conectado.", f["switch_id"], "syslogs")
    for c in briefing["correlated_events"][:2]:
        add("critical" if c["switch_count"] >= 3 else "warning", "correlated", f"{c['switch_count']} switches com falhas ao mesmo tempo",
            f"{c['event_count']} eventos em poucos minutos: {_list(c['switches'])}.",
            "Procure uma causa comum: core, uplink ou energia.", tab="syslogs")
    for m in briefing["ip_mismatches"]:
        add("info", "ip-mismatch", f"{m['switch_name']} envia syslog de outro IP",
            f"Cadastrado {m['registered_ip']}, recebido de {_list(m['seen_from_ips'])}.",
            "Confira a interface de origem do syslog ou o IP cadastrado.", m["switch_id"], "syslogs")
    for c in _config_impact(db, now, since - timedelta(days=1)):
        snap = c["snapshot"]
        if snap.switch_id in by_id:
            add("warning", "config-impact", f"Mais alertas após mudança de configuração em {by_id[snap.switch_id].name}",
                f"Avisos e erros foram de {c['before']} para {c['after']} (janelas de 48h). Versão de {snap.snapshot_date:%d/%m}: +{snap.lines_added}/-{snap.lines_removed} linhas.",
                "Revise o diff da configuração desse dia.", snap.switch_id)

    network, covered = run_checks(db, now, since, limits)
    for f in alert_findings(db) + sflow_findings(db, now) + wifi_findings(db, now) + ipam_findings(db, now) + inventory_findings(db) + server_findings(db, now) + network:
        add(f["severity"], f["category"], f["title"], f["detail"], f["action"], f.get("switch_id"), f.get("tab", "flows"))
        findings[-1]["ip"] = f.get("ip")

    findings.sort(key=lambda f: _SEVERITY_ORDER[f["severity"]])

    # --- scores ---
    # Repeated findings of one category count once, so ten hub ports don't
    # sink a switch further than one outage would.
    def penalty(items: list[dict[str, Any]], table: dict[str, int]) -> int:
        worst: dict[str, int] = {}
        for f in items:
            worst[f["category"]] = max(worst.get(f["category"], 0), table[f["severity"]])
        return sum(worst.values())

    switches_out = []
    for sw in switches:
        ports = ports_by_switch[sw.id]
        own = [f for f in findings if f["switch_id"] == sw.id]
        mt = metric_totals.get(sw.id)
        grid = cells.get(sw.id, {})
        imp = impact[sw.id]
        switches_out.append(
            {
                "id": sw.id,
                "name": sw.name,
                "ip_address": sw.ip_address,
                "site_id": sw.site_id,
                "site_name": sites[sw.site_id].name if sw.site_id in sites else "Sem localidade",
                "status": sw.status,
                "score": max(0, 100 - penalty(own, _SWITCH_PENALTY)),
                "findings_count": len(own),
                "availability_pct": _r(mt[1] * 100, 2) if mt and mt[1] is not None else None,
                "latency_ms": _r(mt[2], 1) if mt else None,
                "latency_p95_ms": _r(mt[3], 1) if mt else None,
                "packet_loss_pct": _r(mt[4], 2) if mt else None,
                "cpu_pct": _r(mt[5]) if mt else None,
                "ports_up": sum(p.status == "up" for p in ports),
                "ports_total": len(ports),
                "critical_events": critical_by_switch[sw.id],
                "uptime": [_r(grid[t][0], 3) if t in grid and grid[t][0] is not None else None for t in buckets],
                "latency_series": [_r(grid[t][1], 2) if t in grid else None for t in buckets],
                "loss_series": [_r(grid[t][2], 2) if t in grid else None for t in buckets],
                "events": [events_grid[sw.id][t] for t in buckets],
                "is_core": imp["is_core"],
                "isolates": [by_id[i].name for i in imp["isolated_ids"]],
                "ports_affected": imp["ports_affected"],
            }
        )

    scores = [s["score"] for s in switches_out]
    # A contract or a warranty about to end is a reminder, not a problem of the network.
    global_findings = [f for f in findings if f["switch_id"] is None and f["tab"] not in ("assets", "circuits")]
    average = sum(scores) / len(scores) if scores else 0
    shared = min(30, penalty(global_findings, _GLOBAL_PENALTY))
    score = max(0, round(0.7 * average + 0.3 * min(scores) - shared)) if scores else None

    sites_out = []
    for site_name in sorted({s["site_name"] for s in switches_out}):
        members = [s for s in switches_out if s["site_name"] == site_name]
        avail = [s["availability_pct"] for s in members if s["availability_pct"] is not None]
        sites_out.append(
            {
                "name": site_name,
                "switches": len(members),
                "online": sum(s["status"] == "online" for s in members),
                "score": round(sum(s["score"] for s in members) / len(members)),
                "availability_pct": round(sum(avail) / len(avail), 2) if avail else None,
                "ports_up": sum(s["ports_up"] for s in members),
                "ports_total": sum(s["ports_total"] for s in members),
            }
        )

    prev_start = since - timedelta(hours=hours)
    return {
        "hours": hours,
        "generated_at": now.isoformat(),
        "bucket_seconds": size,
        "buckets": buckets,
        "score": score,
        "score_parts": {"average": round(average), "worst": min(scores) if scores else None, "shared_penalty": shared},
        "totals": {
            "switches": len(switches),
            "online": sum(sw.status == "online" for sw in switches),
            "ports_up": sum(p.status == "up" for p in all_ports),
            "ports_total": len(all_ports),
        },
        "current": {**_metric_summary(db, since, now), **_event_counts(db, since, now)},
        "previous": {**_metric_summary(db, prev_start, since), **_event_counts(db, prev_start, since)},
        "timeline": [{"t": t, "critical": v[0], "warning": v[1], "info": v[2]} for t, v in timeline.items()],
        "unknown_source_events": sum(events_grid[None].values()),
        "port_usage": _port_usage(all_ports),
        "findings": findings,
        "checks": checklist(findings, covered),
        "switches": switches_out,
        "sites": sites_out,
        "top_mnemonics": briefing["top_mnemonics"],
        "headline_events": briefing["headline_events"],
        "silent_switches": briefing["silent_switches"],
    }
