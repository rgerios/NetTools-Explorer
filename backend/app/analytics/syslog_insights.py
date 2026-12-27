import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models import Switch, SyslogMessage

# Matches common switch interface naming across vendors: Gi1/0/1, TenGigabitEthernet1/1/1,
# Te1/1, Fa0/1, Po12, Eth1/1, vlan10, etc.
_INTERFACE_RE = re.compile(
    r"\b((?:Gi|Te|Fa|Fo|Po|Eth|Vlan|Tu|Lo|Mgmt)[A-Za-z]*\s?\d+(?:/\d+){0,3})\b",
    re.IGNORECASE,
)
_UPDOWN_RE = re.compile(r"\b(up|down)\b", re.IGNORECASE)
_FLAP_MIN_OCCURRENCES = 4  # same interface changing state this many times in the window = flapping
_CORRELATION_WINDOW_MINUTES = 10
_CORRELATION_MIN_SWITCHES = 2
_CORRELATION_MIN_EVENTS = 3
MAX_ROWS = 50_000  # messages examined one by one


def _severity_bucket_label(severity: int) -> str:
    return {0: "EMERG", 1: "ALERT", 2: "CRIT", 3: "ERR", 4: "WARN", 5: "NOTICE", 6: "INFO", 7: "DEBUG"}.get(
        severity, "INFO"
    )


def _extract_interface(message: str) -> Optional[str]:
    match = _INTERFACE_RE.search(message)
    return match.group(1).strip() if match else None


def _detect_flapping_ports(rows: list[SyslogMessage], switch_names: dict[int, str]) -> list[dict[str, Any]]:
    groups: dict[tuple[Optional[int], str], list[SyslogMessage]] = defaultdict(list)
    for r in rows:
        if not _UPDOWN_RE.search(r.message):
            continue
        iface = _extract_interface(r.message)
        if not iface:
            continue
        groups[(r.switch_id, iface.upper())].append(r)

    flapping = []
    for (switch_id, iface), events in groups.items():
        if len(events) < _FLAP_MIN_OCCURRENCES:
            continue
        events.sort(key=lambda r: r.received_at)
        flapping.append(
            {
                "switch_id": switch_id,
                "switch_name": switch_names.get(switch_id, "IP desconhecido"),
                "interface": iface,
                "occurrences": len(events),
                "first_seen": events[0].received_at.isoformat(),
                "last_seen": events[-1].received_at.isoformat(),
                "sample_message": events[-1].message,
            }
        )
    flapping.sort(key=lambda f: f["occurrences"], reverse=True)
    return flapping[:10]


def _detect_ip_mismatches(sources: list[tuple[int, str]], switches: list[Switch]) -> list[dict[str, Any]]:
    """Flag a switch whose syslog is arriving from an IP other than the one
    registered for it (it was still linked, by hostname/name fallback). This
    usually means the device logs from a different interface/VRF than the one
    used to manage it, sits behind a relay/NAT, or its registered IP is
    simply stale — all worth a quick look during troubleshooting."""
    switches_by_id = {sw.id: sw for sw in switches}
    ips_by_switch: dict[int, set[str]] = defaultdict(set)
    for switch_id, source_ip in sources:
        ips_by_switch[switch_id].add(source_ip)

    mismatches = []
    for switch_id, ips in ips_by_switch.items():
        sw = switches_by_id.get(switch_id)
        if not sw:
            continue
        unexpected = sorted(ips - {sw.ip_address})
        if unexpected:
            mismatches.append(
                {
                    "switch_id": switch_id,
                    "switch_name": sw.name,
                    "registered_ip": sw.ip_address,
                    "seen_from_ips": unexpected,
                }
            )
    return mismatches


def _detect_correlated_events(rows: list[SyslogMessage], switch_names: dict[int, str]) -> list[dict[str, Any]]:
    """Group warning-or-worse events into fixed time windows; a window touching
    several distinct switches at once usually points to a shared root cause
    (a core switch reboot, an uplink flap, a power or WAN event) rather than
    isolated per-device issues."""
    notable = [r for r in rows if r.severity <= 4]
    if not notable:
        return []

    window_td = timedelta(minutes=_CORRELATION_WINDOW_MINUTES)
    notable.sort(key=lambda r: r.received_at)

    windows: list[dict[str, Any]] = []
    i = 0
    while i < len(notable):
        start = notable[i].received_at
        bucket = [notable[i]]
        j = i + 1
        while j < len(notable) and notable[j].received_at - start <= window_td:
            bucket.append(notable[j])
            j += 1

        distinct_switches = {r.switch_id for r in bucket if r.switch_id is not None}
        if len(distinct_switches) >= _CORRELATION_MIN_SWITCHES and len(bucket) >= _CORRELATION_MIN_EVENTS:
            windows.append(
                {
                    "window_start": bucket[0].received_at.isoformat(),
                    "window_end": bucket[-1].received_at.isoformat(),
                    "switch_count": len(distinct_switches),
                    "event_count": len(bucket),
                    "switches": sorted({switch_names.get(sid, "IP desconhecido") for sid in distinct_switches}),
                    "sample_messages": [
                        {
                            "switch_name": switch_names.get(r.switch_id, "IP desconhecido"),
                            "severity_label": r.severity_label,
                            "message": r.message,
                        }
                        for r in bucket[:5]
                    ],
                }
            )
        i = j

    windows.sort(key=lambda w: w["event_count"], reverse=True)
    return windows[:8]


def build_syslog_briefing(db: Session, hours: int = 24) -> dict[str, Any]:
    since = datetime.utcnow() - timedelta(hours=hours)
    m = SyslogMessage
    recent = m.received_at >= since
    switches = db.query(Switch).all()
    switch_names = {sw.id: sw.name for sw in switches}

    # Counted by the database: a month of a busy network has millions of messages.
    by_severity: dict[str, int] = {}
    counts_by_switch: Counter = Counter()
    worst_by_switch: dict[Optional[int], int] = {}
    for sid, severity, count in db.query(m.switch_id, m.severity, func.count(m.id)).filter(recent).group_by(m.switch_id, m.severity):
        label = _severity_bucket_label(severity)
        by_severity[label] = by_severity.get(label, 0) + count
        counts_by_switch[sid] += count
        worst_by_switch[sid] = min(severity, worst_by_switch.get(sid, severity))
    critical_count = sum(by_severity.get(lbl, 0) for lbl in ("EMERG", "ALERT", "CRIT", "ERR"))
    top_switches = [
        {
            "switch_id": sid,
            "switch_name": switch_names.get(sid, "IP desconhecido"),
            "count": cnt,
            "worst_severity_label": _severity_bucket_label(worst_by_switch[sid]),
        }
        for sid, cnt in counts_by_switch.most_common(8)
    ]
    total = func.count(m.id)
    top_mnemonics = [
        {"mnemonic": name, "count": count}
        for name, count in db.query(m.mnemonic, total).filter(recent, m.mnemonic.isnot(None)).group_by(m.mnemonic).order_by(total.desc(), m.mnemonic).limit(8)
    ]
    sources = db.query(m.switch_id, m.source_ip).filter(recent, m.switch_id.isnot(None)).distinct().all()

    # Only what the patterns below look at, the newest first when there is too much.
    rows = (
        db.query(m.id, m.switch_id, m.severity, m.severity_label, m.message, m.received_at)
        .filter(recent, or_(m.severity <= 4, m.message.op("~*")(r"\m(up|down)\M")))
        .order_by(m.received_at.desc())
        .limit(MAX_ROWS)
        .all()
    )
    rows.reverse()

    flapping_ports = _detect_flapping_ports(rows, switch_names)
    correlated_events = _detect_correlated_events(rows, switch_names)
    ip_mismatches = _detect_ip_mismatches(sources, switches)

    last_seen_by_switch = (
        db.query(SyslogMessage.switch_id, func.max(SyslogMessage.received_at))
        .group_by(SyslogMessage.switch_id)
        .all()
    )
    last_seen_map = {sid: ts for sid, ts in last_seen_by_switch if sid is not None}
    silent_switches = []
    for sw in switches:
        last_seen = last_seen_map.get(sw.id)
        if last_seen is None or last_seen < since:
            silent_switches.append(
                {
                    "switch_id": sw.id,
                    "switch_name": sw.name,
                    "last_seen": last_seen.isoformat() if last_seen else None,
                }
            )

    headline_events = [
        {
            "id": r.id,
            "switch_name": switch_names.get(r.switch_id, "IP desconhecido"),
            "severity_label": r.severity_label,
            "message": r.message,
            "received_at": r.received_at.isoformat(),
        }
        for r in sorted([r for r in rows if r.severity <= 4], key=lambda r: r.received_at, reverse=True)[:15]
    ]

    findings_count = len(flapping_ports) + len(correlated_events) + len(ip_mismatches)

    return {
        "hours": hours,
        "generated_at": datetime.utcnow().isoformat(),
        "total_messages": sum(counts_by_switch.values()),
        "by_severity": dict(by_severity),
        "critical_count": critical_count,
        "findings_count": findings_count,
        "top_switches": top_switches,
        "top_mnemonics": top_mnemonics,
        "flapping_ports": flapping_ports,
        "correlated_events": correlated_events,
        "ip_mismatches": ip_mismatches,
        "silent_switches": silent_switches,
        "headline_events": headline_events,
    }
