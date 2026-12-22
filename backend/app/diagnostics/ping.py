"""Latency, loss and jitter of every switch and registered destination."""

import shutil
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics.environment import _bucket_col, _bucket_range, _icmp_loss, _r, bucket_seconds_for
from app.diagnostics.settings import get_settings
from app.models import DiagnosticSettings, PingSample, PingTarget, Switch, SwitchMetric

NOW_WINDOW = timedelta(minutes=15)


def judge(limits: DiagnosticSettings, latency: Optional[float], jitter: Optional[float], loss: Optional[float], limit_ms: Optional[float] = None) -> str:
    if loss is None:
        return "no_data"
    if loss >= 100:
        return "down"
    if loss >= limits.loss_critical_pct:
        return "loss_critical"
    if loss >= limits.loss_warn_pct:
        return "loss"
    if latency is not None and latency > (limit_ms or limits.latency_limit_ms):
        return "slow"
    if jitter is not None and jitter > limits.jitter_limit_ms:
        return "jitter"
    return "ok"


def ping_overview(db: Session, hours: int) -> dict[str, Any]:
    now = datetime.utcnow()
    since = now - timedelta(hours=hours)
    size = bucket_seconds_for(hours)
    buckets = _bucket_range(since, now, size)
    limits = get_settings(db)

    def read(model, key, loss) -> tuple[dict, dict, dict]:
        t = _bucket_col(model.recorded_at, size)
        values = (func.avg(model.latency_ms), func.avg(model.jitter_ms), func.avg(loss))
        cells: dict[int, dict[int, Any]] = defaultdict(dict)
        for kid, at, *row in db.query(key, t, *values).filter(model.recorded_at >= since).group_by(key, t):
            cells[kid][at] = row
        totals = {r[0]: r[1:] for r in db.query(key, *values, func.percentile_cont(0.95).within_group(model.latency_ms.asc())).filter(model.recorded_at >= since).group_by(key)}
        recent = {r[0]: r[1:] for r in db.query(key, *values, func.min(model.packet_loss_pct)).filter(model.recorded_at >= now - NOW_WINDOW).group_by(key)}
        return cells, totals, recent

    def item(kind: str, row, data: tuple[dict, dict, dict], limit_ms: Optional[float] = None) -> dict[str, Any]:
        cells, totals, recent = (d.get(row.id) for d in data)
        cells, totals, recent = cells or {}, totals or (None,) * 4, recent or (None,) * 4
        return {
            "key": f"{kind}-{row.id}", "id": row.id, "kind": kind, "name": row.name,
            "address": row.ip_address if kind == "switch" else row.address,
            "status": judge(limits, *recent[:3], limit_ms),
            "now": {"latency_ms": _r(recent[0], 2), "jitter_ms": _r(recent[1], 2), "loss_pct": _r(recent[2], 1)},
            "latency_ms": _r(totals[0], 2), "jitter_ms": _r(totals[1], 2), "loss_pct": _r(totals[2], 2), "latency_p95_ms": _r(totals[3], 2),
            "series": [
                {"t": t, "latency_ms": _r(c[0], 2), "jitter_ms": _r(c[1], 2), "loss_pct": _r(c[2], 2)} if (c := cells.get(t)) else {"t": t, "latency_ms": None, "jitter_ms": None, "loss_pct": None}
                for t in buckets
            ],
        }

    items = []
    data = read(PingSample, PingSample.target_id, PingSample.packet_loss_pct)
    for t in db.query(PingTarget).order_by(PingTarget.name):
        out = item("target", t, data, t.latency_limit_ms)
        out.update(enabled=t.enabled, latency_limit_ms=t.latency_limit_ms)
        items.append({**out, "status": out["status"] if t.enabled else "paused"})
    data = read(SwitchMetric, SwitchMetric.switch_id, _icmp_loss)
    for sw in db.query(Switch).order_by(Switch.name):
        out = item("switch", sw, data)
        recent = data[2].get(sw.id)
        if out["status"] == "no_data" and recent and recent[3] == 100:
            out["status"] = "blocked"  # answers on the management port, not to ping
        items.append(out)
    return {"available": shutil.which("ping") is not None, "bucket_seconds": size, "items": items}


def ping_findings(db: Session, now: datetime, limits: DiagnosticSettings) -> tuple[list[dict[str, Any]], int]:
    """Problems of the destinations (switches are judged with their own
    findings), and how many destinations have fresh measures."""
    out, covered = [], 0

    def add(severity: str, title: str, detail: str, action: str) -> None:
        out.append({"category": "ping-target", "severity": severity, "title": title, "detail": detail, "action": action, "tab": "diagnostics"})

    for t in db.query(PingTarget).filter(PingTarget.enabled.is_(True)):
        rows = (
            db.query(PingSample.latency_ms, PingSample.jitter_ms, PingSample.packet_loss_pct)
            .filter(PingSample.target_id == t.id, PingSample.recorded_at >= now - timedelta(hours=1))
            .order_by(PingSample.recorded_at.desc())
            .all()
        )
        if not rows:
            continue
        covered += 1
        if all(r[2] >= 100 for r in rows[:3]):
            answered = db.query(PingSample.id).filter(PingSample.target_id == t.id, PingSample.packet_loss_pct < 100).first()
            if answered:
                add("critical", f"{t.name} não responde", f"As últimas medições de {t.address} perderam todos os pacotes.", "Verifique o caminho até o destino e se ele está no ar.")
            else:
                add("info", f"{t.name} nunca respondeu ao ping", f"{t.address} pode estar bloqueando ping.", "Confira o endereço e se o destino aceita ping.")
            continue

        def mean(i: int) -> Optional[float]:
            values = [r[i] for r in rows if r[i] is not None]
            return sum(values) / len(values) if values else None

        latency, jitter, loss = mean(0), mean(1), mean(2)
        state = judge(limits, latency, jitter, loss, t.latency_limit_ms)
        if state in ("loss", "loss_critical"):
            add("critical" if state == "loss_critical" else "warning", f"Perda de pacotes até {t.name}", f"Média de {loss:.1f}% na última hora ({t.address}).".replace(".", ",", 1),
                "Compare com os outros destinos: se só este perde, o problema está depois da sua rede.")
        elif state == "slow":
            add("warning", f"Latência alta até {t.name}", f"Média de {latency:.0f} ms na última hora, acima do limite de {t.latency_limit_ms or limits.latency_limit_ms:.0f} ms.", "Veja se o link de saída está cheio na tela Capacidade.")
        elif state == "jitter":
            add("warning", f"Latência instável até {t.name}", f"Variação de {jitter:.0f} ms na última hora, acima do limite de {limits.jitter_limit_ms:.0f} ms.", "Afeta voz e vídeo. Procure link cheio ou enlace sem fio no caminho.")
    return out, covered
