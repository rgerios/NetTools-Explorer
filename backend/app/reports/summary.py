"""What happened in a period, in words a manager understands."""

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.analytics.environment import _metric_summary, _up
from app.capacity.links import FINE_DAYS, links_usage
from app.detection.anomaly import alert_out
from app.flows.exporters import switches_by_agent
from app.models import Alert, Switch, SwitchMetric

TOP = 5


def _pt(value: float, digits: int | None = None) -> str:
    return (f"{value:g}" if digits is None else f"{value:.{digits}f}").replace(".", ",")


def _alerts(db: Session, start: datetime, end: datetime):
    """Incidents of the period, without the ones judged normal."""
    return db.query(Alert).filter(
        or_(Alert.links.any(), Alert.kind != "traffic"), Alert.started_at < end, or_(Alert.ended_at.is_(None), Alert.ended_at >= start),
        or_(Alert.verdict.is_(None), Alert.verdict != "expected"),
    )


def incident_title(a: dict, details: bool) -> str:
    if a["kind"] != "traffic":
        title = a["title"] or "Indício de ataque"
        return f"{title}: {a['subject_name'] or a['subject']}" if details else title
    if not details or not a["links"]:
        return "Tráfego acima do normal"
    return f"Tráfego acima do normal em {a['links'][0]['name']} de {a['links'][0]['switch_name']}"


def _availability(db: Session, start: datetime, end: datetime, now: datetime) -> list[dict]:
    rows = (
        db.query(Switch.name, func.avg(_up), func.count(SwitchMetric.id))
        .join(SwitchMetric, SwitchMetric.switch_id == Switch.id)
        .filter(SwitchMetric.recorded_at >= start, SwitchMetric.recorded_at < min(end, now)).group_by(Switch.id, Switch.name)
    )
    return sorted(({"name": n, "availability_pct": float(up) * 100, "readings": c} for n, up, c in rows if up is not None), key=lambda r: r["availability_pct"])


def _link_out(l: dict, limit: float) -> dict:
    side = l["sides"][l["worst"]]
    speed = l["capacity_bps"] or l["speed_bps"]
    return {
        "id": l["id"], "name": l["name"], "switch_name": l["switch_name"], "site_name": l["site_name"], "state": l["state"], "side": l["worst"], "limit_pct": limit,
        "p95_pct": 100 * side["p95_bps"] / speed if speed else None, "peak_pct": 100 * side["peak_bps"] / speed if speed else None, "above_pct": side["above_pct"],
        "p95_bps": side["p95_bps"], "projection": l["projection"],
    }


def _recommend(report: dict, details: bool) -> list[dict]:
    out = []

    def add(priority: str, title: str, why: str, tab: str) -> None:
        out.append({"priority": priority, "title": title, "why": why, "tab": tab})

    # Numbered as in the annex when the names are left out.
    places = {l["id"]: n for n, l in enumerate(report["links"], 1)}
    for l in report["critical_links"][:TOP]:
        name = f"{l['name']} de {l['switch_name']}" if details else f"Link {places[l['id']]}"
        p = l["projection"] or {}
        if l["state"] == "saturated":
            add("high", f"Avaliar aumento de capacidade em {name}", f"Em 5% do tempo o uso passou de {l['p95_pct']:.0f}% da velocidade.", "capacity")
        elif p.get("status") == "growing":
            add("medium", f"Planejar aumento de capacidade em {name}", f"No ritmo atual, chega a {l['limit_pct']:.0f}% por volta de {p['date']:%d/%m/%Y}.", "capacity")
        elif l["state"] == "peaks":
            add("low", f"Acompanhar os picos em {name}", f"O pico chegou a {l['peak_pct']:.0f}% da velocidade, por pouco tempo.", "capacity")
    for n, sw in enumerate(report["switches"][:TOP], 1):
        if sw["availability_pct"] < report["availability_goal"]:
            add("high", f"Verificar o switch {sw['name'] if details else n}", f"Respondeu em {_pt(sw['availability_pct'], 2)}% das verificações, abaixo da meta de {_pt(report['availability_goal'])}%.", "status")
    if report["incidents"]["security_open"]:
        n = report["incidents"]["security_open"]
        add("high", "Investigar os indícios de ataque ainda abertos", f"{n} {'indício aguarda' if n == 1 else 'indícios aguardam'} análise.", "alerts")
    if report["incidents"]["unjudged"]:
        n = report["incidents"]["unjudged"]
        add("low", "Classificar os alertas encerrados", f"{n} {'alerta ainda não foi marcado' if n == 1 else 'alertas ainda não foram marcados'} como anomalia ou esperado. Isso melhora os próximos avisos.", "alerts")
    return sorted(out, key=lambda r: ("high", "medium", "low").index(r["priority"]))


def _story(r: dict) -> list[str]:
    i, before = r["incidents"], r["incidents"]["previous_total"]
    out = []
    a = r["availability_pct"]
    if a is None:
        out.append("Não há medições de disponibilidade neste período.")
    else:
        good = a >= r["availability_goal"]
        value, goal = _pt(a, 2), _pt(r["availability_goal"])
        out.append(f"Em média, os equipamentos responderam em {value}% das verificações, {'dentro da' if good else 'abaixo da'} meta de {goal}%.")
    if not i["total"]:
        out.append("Nenhum incidente foi registrado.")
    else:
        text = "Foi registrado 1 incidente" if i["total"] == 1 else f"Foram registrados {i['total']} incidentes"
        text += f", {i['critical']} {'crítico' if i['critical'] == 1 else 'críticos'}" if i["critical"] else ", nenhum crítico"
        if r["comparable"]:
            text += ", o mesmo que no período anterior" if i["total"] == before else f", contra {before} no período anterior"
        out.append(text + ".")
        if i["open"]:
            out.append(f"{i['open']} {'continua aberto' if i['open'] == 1 else 'continuam abertos'}.")
    full = sum(l["state"] == "saturated" for l in r["critical_links"])
    growing = sum((l["projection"] or {}).get("status") == "growing" for l in r["critical_links"])
    if not r["links_measured"]:
        out.append("Não há medições de uso dos links neste período.")
    elif full or growing:
        parts = [f"{full} {'link trabalhou' if full == 1 else 'links trabalharam'} no limite"] * bool(full) + [f"{growing} {'link deve' if growing == 1 else 'links devem'} chegar ao limite nos próximos meses"] * bool(growing)
        out.append(" e ".join(parts) + ".")
    else:
        out.append("Nenhum link trabalhou no limite.")
    return out


def build(db: Session, start: datetime, end: datetime, now: datetime, goal: float, details: bool = True) -> dict[str, Any]:
    until = min(end, now)
    switches = switches_by_agent(db)
    rows = _alerts(db, start, until).order_by(Alert.started_at.desc()).all()
    incidents = []
    for row in rows:
        a = alert_out(row, switches)
        # As it was when the period ended.
        ended = row.ended_at if row.ended_at and row.ended_at <= until else None
        incidents.append({
            "id": a["id"], "kind": a["kind"], "severity": a["severity"], "title": incident_title(a, details), "started_at": a["started_at"], "ended_at": ended,
            "minutes": round(((ended or until) - max(row.started_at, start)).total_seconds() / 60), "verdict": a["verdict"], "summary": a["hypothesis"] if details else "",
        })
    span = until - start
    previous = _alerts(db, start - span, start).filter(Alert.started_at >= start - span)
    first_alert_data = db.query(func.min(SwitchMetric.recorded_at)).scalar()
    usage = links_usage(db, max(1, round(span.total_seconds() / 86400)), until, fine=now - start <= timedelta(days=FINE_DAYS))
    current = now - until < timedelta(days=2)  # a projection is made today, not in a past month
    links = []
    for l in usage["links"]:
        if l["role"] == "access":
            continue
        links.append(_link_out(l, usage["limit_pct"]) | ({} if current else {"projection": None}))
    links.sort(key=lambda l: -(l["p95_pct"] or 0))
    critical = [l for l in links if l["state"] in ("saturated", "peaks") or (l["projection"] or {}).get("status") in ("growing", "reached")]
    order = {"saturated": 0, "peaks": 2}
    critical.sort(key=lambda l: min(order.get(l["state"], 9), 1 if (l["projection"] or {}).get("status") in ("growing", "reached") else 9))
    metrics, before = _metric_summary(db, start, until), _metric_summary(db, start - span, start)
    report = {
        "start": start, "end": until, "availability_goal": goal, "availability_pct": metrics["availability_pct"], "previous_availability_pct": before["availability_pct"],
        "measured_since": max(first_alert_data, start) if first_alert_data and first_alert_data < until else None,
        "comparable": first_alert_data is not None and first_alert_data <= start - span,
        "incidents": {
            "total": len(incidents), "critical": sum(i["severity"] == "critical" for i in incidents), "open": sum(i["ended_at"] is None for i in incidents),
            "security": sum(i["kind"] != "traffic" for i in incidents), "traffic": sum(i["kind"] == "traffic" for i in incidents),
            "security_open": sum(i["kind"] != "traffic" and i["ended_at"] is None for i in incidents),
            "unjudged": sum(i["ended_at"] is not None and i["verdict"] is None for i in incidents), "previous_total": previous.count(),
        },
        "incident_list": sorted(incidents, key=lambda i: (i["severity"] != "critical", i["ended_at"] is not None, -i["minutes"])),
        "critical_links": critical, "links": links, "links_measured": bool(links), "switches": _availability(db, start, end, now),
    }
    report["recommendations"] = _recommend(report, details)
    report["story"] = _story(report)
    return report


def month_range(month: str, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """Start and end of a local month (YYYY-MM), in UTC."""
    first = date.fromisoformat(f"{month}-01")
    after = (first + timedelta(days=32)).replace(day=1)
    return tuple(datetime(d.year, d.month, d.day, tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None) for d in (first, after))
