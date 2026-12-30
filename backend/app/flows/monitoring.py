"""Is the sFlow collection itself healthy, and do its numbers add up?"""

import math
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.demo_data import is_demo_address
from app.detection.baseline import expected_series
from app.flows.exporters import switches_by_agent
from app.models import AutomationSettings, InterfaceTraffic, SflowExporter, SflowExporterHour, SflowInterface

# Loss above this share of the datagrams is worth a warning.
LOSS_WARN_PCT = 1.0
# With fewer samples the estimate is too uncertain to be compared.
MIN_SAMPLES = 30
# Counters and samples are never read at the same instant.
TIMING_TOLERANCE_PCT = 5.0


def _silent_after(db: Session) -> int:
    row = db.get(AutomationSettings, 1)
    return row.sflow_silent_minutes if row else 10


def _status(e: SflowExporter, accepted: bool, silent_after: int, now: datetime) -> str:
    if not accepted:
        return "blocked" if e.authorized is False else "pending"
    if not is_demo_address(e.agent_ip) and now - e.last_seen > timedelta(minutes=silent_after):
        return "silent"
    return "ok"


def exporters_health(db: Session, now: datetime) -> list[dict[str, Any]]:
    switches = switches_by_agent(db)
    silent_after = _silent_after(db)
    hours = {
        r[0]: r[1:]
        for r in db.query(
            SflowExporterHour.agent_ip,
            func.sum(SflowExporterHour.datagrams),
            func.sum(SflowExporterHour.lost),
            func.sum(SflowExporterHour.flow_samples),
            func.sum(SflowExporterHour.counter_samples),
            func.sum(SflowExporterHour.agent_drops),
            func.sum(SflowExporterHour.restarts),
        )
        .filter(SflowExporterHour.hour >= now - timedelta(hours=24))
        .group_by(SflowExporterHour.agent_ip)
    }
    out = []
    for e in db.query(SflowExporter).order_by(SflowExporter.agent_ip):
        sw = switches.get(e.agent_ip)
        if sw is None and is_demo_address(e.agent_ip):
            continue  # left over from a demo switch that was deleted
        accepted = sw is not None if e.authorized is None else e.authorized
        datagrams, lost, flows, counters, drops, restarts = (max(int(v), 0) for v in hours.get(e.agent_ip, (0,) * 6))
        out.append(
            {
                "id": e.id,
                "agent_ip": e.agent_ip,
                "source_ip": e.source_ip,
                "switch_id": sw.id if sw else None,
                "switch_name": sw.name if sw else None,
                "registered": sw is not None and sw.ip_address == e.agent_ip,
                "status": _status(e, accepted, silent_after, now),
                "accepted": accepted,
                "last_seen": e.last_seen,
                "last_flow_at": e.last_flow_at,
                "last_counter_at": e.last_counter_at,
                "sampling_rate": e.sampling_rate,
                "datagrams": datagrams,
                "lost": lost,
                "lost_pct": 100 * lost / (datagrams + lost) if datagrams + lost else 0.0,
                "flow_samples": flows,
                "counter_samples": counters,
                "agent_drops": drops,
                "restarts": restarts,
            }
        )
    return out


def compare(measured: int, estimated: int, samples: int) -> dict[str, Any]:
    """Flow estimate against the counters. The margin is the 95% error that
    sampling alone explains (sflow.org/packetSamplingBasics) plus a fixed
    tolerance."""
    if not measured or samples < MIN_SAMPLES:
        return {"diff_pct": None, "margin_pct": None, "result": "few-samples" if measured else "no-counters"}
    diff = 100 * (estimated - measured) / measured
    margin = 196 / math.sqrt(samples) + TIMING_TOLERANCE_PCT
    return {"diff_pct": diff, "margin_pct": margin, "result": "ok" if abs(diff) <= margin else "off"}


def interfaces_health(db: Session, now: datetime, hours: int) -> list[dict[str, Any]]:
    t = InterfaceTraffic
    sums = {
        r[0]: r[1:]
        for r in db.query(
            t.interface_id,
            func.sum(t.counter_seconds),
            func.sum(t.in_bytes),
            func.sum(t.out_bytes),
            func.sum(t.check_bytes),
            func.sum(t.check_samples),
            func.sum(t.in_samples),
            func.sum(t.out_samples),
            func.sum(t.errors),
            func.sum(t.discards),
            func.max(t.max_in_bps),
            func.max(t.max_out_bps),
        )
        .filter(t.resolution == 60, t.bucket >= now - timedelta(hours=hours))
        .group_by(t.interface_id)
    }
    switches = {ip: s.name for ip, s in switches_by_agent(db).items()}
    out = []
    for i in db.query(SflowInterface).order_by(SflowInterface.agent_ip, SflowInterface.if_index):
        if i.agent_ip not in switches and is_demo_address(i.agent_ip):
            continue
        seconds, in_b, out_b, est, est_n, in_n, out_n, errors, discards, peak_in, peak_out = sums.get(i.id, (0,) * 11)
        seconds = float(seconds)

        def bps(value) -> Optional[float]:
            return float(value) * 8 / seconds if seconds else None

        peak = max(peak_in, peak_out)
        out.append(
            {
                "id": i.id,
                "agent_ip": i.agent_ip,
                "switch_name": switches.get(i.agent_ip),
                "if_index": i.if_index,
                "name": i.name,
                "name_source": i.name_source,
                "speed_bps": i.speed_bps,
                "oper_up": i.oper_up,
                "role": i.role,
                "role_auto": i.role_auto,
                "role_manual": i.role_manual,
                "last_counter_at": i.last_counter_at,
                "in_bps": bps(in_b),
                "out_bps": bps(out_b),
                "est_in_bps": bps(est),
                "peak_pct": 100 * peak / i.speed_bps if i.speed_bps and seconds else None,
                "samples": int(in_n + out_n),
                "errors": int(errors),
                "discards": int(discards),
                "check": compare(int(in_b), int(est), int(est_n)),
            }
        )
    return out


def build_health(db: Session, hours: int) -> dict[str, Any]:
    now = datetime.utcnow()
    recent = (
        db.query(func.sum(SflowExporterHour.flow_samples + SflowExporterHour.counter_samples), func.min(SflowExporterHour.hour))
        .filter(SflowExporterHour.hour >= now - timedelta(hours=1))
        .one()
    )
    seconds = (now - recent[1]).total_seconds() if recent[1] else 0
    return {
        "generated_at": now,
        "hours": hours,
        "silent_minutes": _silent_after(db),
        "samples_per_second": float(recent[0]) / seconds if seconds else 0.0,
        "exporters": exporters_health(db, now),
        "interfaces": interfaces_health(db, now, hours),
    }


def sflow_findings(db: Session, now: datetime) -> list[dict[str, Any]]:
    findings = []
    pending = 0
    for e in exporters_health(db, now):
        name = e["switch_name"] or e["agent_ip"]
        base = {"tab": "sflow", "switch_id": e["switch_id"]}
        if e["status"] == "pending":
            pending += 1
        elif e["status"] == "silent":
            findings.append(
                {
                    **base,
                    "severity": "warning",
                    "category": "sflow-silent",
                    "title": f"{name} parou de enviar sFlow",
                    "detail": f"Sem dados há mais de {_silent_after(db)} minutos. O tráfego dele não aparece nas análises.",
                    "action": "Confira a conectividade e o coletor no switch. No OS6, veja se o tempo do receptor expirou.",
                }
            )
        elif e["accepted"] and e["lost_pct"] >= LOSS_WARN_PCT:
            findings.append(
                {
                    **base,
                    "severity": "info",
                    "category": "sflow-loss",
                    "title": f"Perda de dados de sFlow de {name}",
                    "detail": f"{e['lost_pct']:.1f}% dos datagramas não chegaram nas últimas 24h.".replace(".", ",", 1),
                    "action": "Verifique congestionamento no caminho até o servidor ou reduza a taxa de amostragem.",
                }
            )
    if pending:
        findings.append(
            {
                "severity": "info",
                "category": "sflow-pending",
                "title": "Um equipamento envia sFlow sem autorização" if pending == 1 else f"{pending} equipamentos enviam sFlow sem autorização",
                "detail": "Os dados estão sendo ignorados porque o endereço não é de um switch cadastrado.",
                "action": "Cadastre o switch ou autorize o endereço na tela de coleta sFlow.",
                "tab": "sflow",
            }
        )
    return findings


def interface_series(db: Session, interface: SflowInterface, hours: int, size: int) -> list[dict[str, Any]]:
    from app.analytics.environment import _bucket_col, _bucket_range

    now = datetime.utcnow()
    since = now - timedelta(hours=hours)
    t = InterfaceTraffic
    resolution = 60 if hours <= 24 else 300 if hours <= 168 else 3600
    col = _bucket_col(t.bucket, size)
    rows = (
        db.query(col.label("b"), func.sum(t.counter_seconds), func.sum(t.in_bytes), func.sum(t.out_bytes))
        .filter(t.interface_id == interface.id, t.resolution == resolution, t.bucket >= since)
        .group_by("b")
    )
    found = {int(b): (float(s), float(i), float(o)) for b, s, i, o in rows}
    out = []
    buckets = _bucket_range(since, now, size)
    bands = {side: expected_series(db, interface, f"{side}_bps", buckets, size) for side in ("in", "out")}
    for n, b in enumerate(buckets):
        seconds, inside, outside = found.get(b, (0, 0, 0))
        out.append(
            {
                "t": b,
                "in_mbps": inside * 8 / seconds / 1e6 if seconds else None,
                "out_mbps": outside * 8 / seconds / 1e6 if seconds else None,
                **{f"{side}_{k}": v for side, band in bands.items() if band[n] for k, v in band[n].items()},
            }
        )
    return out
