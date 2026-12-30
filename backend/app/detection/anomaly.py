"""Opens an alert when a link stays above its baseline, and closes it when
the traffic is back to normal. Works on closed five-minute windows."""

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.detection.baseline import METRICS, WINDOW, enough_days, get_settings, learned, limit_of, refresh_baselines, slot_of
from app.detection.evidence import collect, fingerprint, hypothesis
from app.detection.security import RULES
from app.flows.exporters import switches_by_agent
from app.models import (
    Alert,
    AlertLink,
    CalendarException,
    DetectionSettings,
    InterfaceBaseline,
    InterfaceTraffic,
    RollupState,
    SflowInterface,
)
from app.wifi import ALERT_KINDS as WIFI_KINDS

# After downtime only the recent past is worth evaluating.
MAX_CATCH_UP = timedelta(hours=1)
# An interface that stopped reporting cannot show it is back to normal.
NO_DATA_CLOSES = timedelta(hours=1)
# Links that rise together within this time may be the same incident.
SAME_INCIDENT = timedelta(minutes=15)
_ROLE_ORDER = {"edge": 0, "internal": 1, "access": 2}


def rates(row: InterfaceTraffic) -> dict[str, float]:
    s = row.counter_seconds
    return {"in_bps": row.in_bytes * 8 / s, "out_bps": row.out_bytes * 8 / s, "in_pps": row.in_packets / s, "out_pps": row.out_packets / s}


class _Window:
    """The latest windows of every learned interface against its baseline."""

    def __init__(self, db: Session, s: DetectionSettings, bucket: datetime):
        self.s, self.bucket = s, bucket
        count = max(s.open_windows, s.close_windows)
        self.buckets = [bucket - WINDOW * n for n in range(count)]  # newest first
        self.slots = {b: slot_of(b, s.timezone) for b in self.buckets}
        self.interfaces = {i.id: i for i in db.query(SflowInterface) if learned(i, s, bucket)}
        self.baselines = {
            (b.interface_id, b.metric, b.slot): b
            for b in db.query(InterfaceBaseline).filter(InterfaceBaseline.slot.in_(set(self.slots.values())))
            if enough_days(b, s)
        }
        self.rates: dict[int, dict[datetime, dict[str, float]]] = {}
        for t in db.query(InterfaceTraffic).filter(
            InterfaceTraffic.resolution == 300, InterfaceTraffic.bucket.in_(self.buckets), InterfaceTraffic.counter_seconds > 0
        ):
            if t.interface_id in self.interfaces:
                self.rates.setdefault(t.interface_id, {})[t.bucket] = rates(t)

    def exceeds(self, interface_id: int, bucket: datetime, metric: str) -> bool:
        value = self.rates.get(interface_id, {}).get(bucket)
        baseline = self.baselines.get((interface_id, metric, self.slots[bucket]))
        return bool(value and baseline and value[metric] > limit_of(baseline, self.s))

    def rising(self, interface_id: int) -> Optional[str]:
        """The metric above its limit in all the windows that open an alert.
        Volume first: it is what fills a link."""
        for kind in ("bps", "pps"):
            found = [
                m
                for m in METRICS
                if m.endswith(kind) and all(self.exceeds(interface_id, b, m) for b in self.buckets[: self.s.open_windows])
            ]
            if found:
                return max(found, key=lambda m: self.now(interface_id)[m])
        return None

    def calm(self, interface_id: int) -> bool:
        recent = self.buckets[: self.s.close_windows]
        have = self.rates.get(interface_id, {})
        return all(b in have for b in recent) and not any(self.exceeds(interface_id, b, m) for b in recent for m in METRICS)

    def now(self, interface_id: int) -> Optional[dict[str, float]]:
        return self.rates.get(interface_id, {}).get(self.bucket)

    def expected(self, interface_id: int, metric: str) -> Optional[float]:
        b = self.baselines.get((interface_id, metric, self.slots[self.bucket]))
        return b.median if b else None


def _severity(link: AlertLink, interface: SflowInterface, s: DetectionSettings) -> str:
    full = link.metric.endswith("bps") and interface.speed_bps and link.peak >= interface.speed_bps * s.critical_usage_pct / 100
    return "critical" if full else "warning"


def _in_maintenance(db: Session, bucket: datetime) -> tuple[bool, set[str]]:
    """Whether everything is in maintenance, or else the agents that are."""
    rows = (
        db.query(CalendarException.switch_id)
        .filter(CalendarException.kind == "maintenance", CalendarException.starts_at < bucket + WINDOW, CalendarException.ends_at > bucket)
        .all()
    )
    stopped = {sid for (sid,) in rows}
    return None in stopped, {ip for ip, s in switches_by_agent(db).items() if s.id in stopped} if stopped else set()


def _describe(db: Session, alert: Alert, link: AlertLink, until: datetime) -> None:
    evidence = collect(db, link.interface, link.metric, link.started_at, until)
    if evidence["samples"] or not alert.evidence:
        alert.evidence = {**evidence, "fingerprint": fingerprint(evidence)}
        alert.hypothesis = hypothesis(evidence, link.metric)


def _update_open(db: Session, w: _Window) -> set[int]:
    end = w.bucket + WINDOW
    busy = set()
    for link in db.query(AlertLink).filter(AlertLink.ended_at.is_(None)):
        now = w.now(link.interface_id)
        if now:
            link.last_data_at = end
            link.current = now[link.metric]
            link.peak = max(link.peak, link.current)
            link.expected = w.expected(link.interface_id, link.metric) or link.expected
        if any(w.exceeds(link.interface_id, w.bucket, m) for m in METRICS):
            link.last_exceeded_at = end
        if w.calm(link.interface_id) or end - link.last_data_at >= NO_DATA_CLOSES:
            link.ended_at = link.last_exceeded_at
        else:
            busy.add(link.interface_id)
    db.flush()
    for alert in db.query(Alert).filter(Alert.kind == "traffic", Alert.ended_at.is_(None)):
        active = [k for k in alert.links if k.ended_at is None]
        for k in alert.links:
            if _severity(k, k.interface, w.s) == "critical":
                alert.severity = "critical"
        if not active:
            alert.ended_at = max((k.ended_at for k in alert.links), default=end)
        elif active[0].last_exceeded_at == end:
            _describe(db, alert, active[0], end)
    return busy


def _open_new(db: Session, w: _Window, busy: set[int]) -> None:
    rising = [(w.interfaces[i], m) for i in w.rates if i not in busy and (m := w.rising(i))]
    if not rising:
        return
    everything, agents = _in_maintenance(db, w.bucket)
    if everything:
        return
    end = w.bucket + WINDOW
    # The link that matters most names the alert; the others join it.
    rising.sort(key=lambda r: (_ROLE_ORDER.get(r[0].role, 3), r[0].id))
    for interface, metric in rising:
        if interface.agent_ip in agents:
            continue
        values = [w.rates[interface.id][b][metric] for b in w.buckets[: w.s.open_windows]]
        link = AlertLink(
            interface=interface,
            metric=metric,
            current=values[0],
            expected=w.expected(interface.id, metric) or 0.0,
            peak=max(values),
            started_at=w.buckets[w.s.open_windows - 1],
            last_exceeded_at=end,
            last_data_at=end,
        )
        evidence = collect(db, interface, metric, link.started_at, end)
        mark = fingerprint(evidence)
        severity = _severity(link, interface, w.s)
        alert = None
        if mark:
            for a in db.query(Alert).filter(Alert.kind == "traffic", Alert.ended_at.is_(None), Alert.started_at >= link.started_at - SAME_INCIDENT):
                if a.evidence.get("fingerprint") == mark:
                    alert = a
        if alert is None:
            alert = Alert(
                severity=severity,
                started_at=link.started_at,
                evidence={**evidence, "fingerprint": mark},
                hypothesis=hypothesis(evidence, metric),
            )
            db.add(alert)
        elif severity == "critical":
            alert.severity = severity
        alert.links.append(link)
        db.flush()


def evaluate(db: Session) -> None:
    s = get_settings(db)
    done = db.query(RollupState.done_until).filter(RollupState.resolution == 300).scalar()
    if done is None or not s.enabled:
        return
    bucket = max(s.evaluated_until or done - MAX_CATCH_UP, done - MAX_CATCH_UP)
    while bucket < done:
        w = _Window(db, s, bucket)
        _open_new(db, w, _update_open(db, w))
        bucket += WINDOW
        s.evaluated_until = bucket
        db.commit()


def run_detection(now: Optional[datetime] = None) -> None:
    db = SessionLocal()
    try:
        refresh_baselines(db, now or datetime.utcnow())
        evaluate(db)
    finally:
        db.close()


METRIC_LABEL = {"in_bps": "entrada", "out_bps": "saída", "in_pps": "pacotes de entrada", "out_pps": "pacotes de saída"}


def format_value(value: float, metric: str) -> str:
    if metric.endswith("pps"):
        return f"{value:,.0f} pacotes/s".replace(",", ".")
    scale, unit = (1e9, "Gbit/s") if value >= 1e9 else (1e6, "Mbit/s")
    return f"{value / scale:.1f} {unit}".replace(".", ",")


def alert_out(alert: Alert, switches: dict[str, Any], detail: bool = False) -> dict[str, Any]:
    links = [
        {
            "interface_id": k.interface_id,
            "name": k.interface.name or f"Interface {k.interface.if_index}",
            "switch_id": getattr(switches.get(k.interface.agent_ip), "id", None),
            "switch_name": getattr(switches.get(k.interface.agent_ip), "name", k.interface.agent_ip),
            "site_name": getattr(getattr(switches.get(k.interface.agent_ip), "site", None), "name", None),
            "speed_bps": k.interface.speed_bps,
            "metric": k.metric,
            "metric_label": METRIC_LABEL[k.metric],
            "current": k.current,
            "expected": k.expected,
            "peak": k.peak,
            "started_at": k.started_at,
            "ended_at": k.ended_at,
        }
        for k in alert.links
    ]
    out = {
        "id": alert.id,
        "kind": alert.kind,
        "title": RULES[alert.kind].title if alert.kind in RULES else WIFI_KINDS.get(alert.kind),
        "subject": alert.subject,
        "subject_name": alert.evidence.get("subject_name"),
        "severity": alert.severity,
        "started_at": alert.started_at,
        "ended_at": alert.ended_at,
        "verdict": alert.verdict,
        "hypothesis": alert.hypothesis,
        "links": links,
    }
    if detail:
        out["evidence"] = {k: v for k, v in alert.evidence.items() if k != "fingerprint"}
    return out


def alert_findings(db: Session) -> list[dict[str, Any]]:
    switches = switches_by_agent(db)
    out = []
    # Traffic already accepted as normal is not a problem to act on.
    for a in db.query(Alert).filter(Alert.ended_at.is_(None), or_(Alert.verdict.is_(None), Alert.verdict != "expected")).order_by(Alert.started_at):
        if a.kind in WIFI_KINDS:
            out.append(
                {
                    "severity": a.severity,
                    "category": "wifi-ap",
                    "title": f"{WIFI_KINDS[a.kind]}: {a.evidence.get('subject_name') or a.subject}",
                    "detail": a.hypothesis,
                    "action": a.evidence.get("action", ""),
                    "switch_id": None,
                    "tab": "wifi",
                }
            )
            continue
        if a.kind != "traffic":
            host = a.evidence.get("subject_name")
            out.append(
                {
                    "severity": a.severity,
                    "category": "security",
                    "title": f"{RULES[a.kind].title if a.kind in RULES else 'Indício de ataque'}: {f'{host} ({a.subject})' if host else a.subject}",
                    "detail": a.hypothesis,
                    "action": "É um indício a investigar. Se for esperado, crie uma exceção na tela Alertas.",
                    "switch_id": None,
                    "tab": "alerts",
                }
            )
            continue
        if not a.links:
            continue
        k = alert_out(a, switches)["links"][0]
        out.append(
            {
                "severity": a.severity,
                "category": "traffic-anomaly",
                "title": f"Tráfego acima do normal em {k['name']} de {k['switch_name']}",
                "detail": f"{k['metric_label'].capitalize()} em {format_value(k['current'], k['metric'])}; o normal neste horário é {format_value(k['expected'], k['metric'])}.",
                "action": a.hypothesis,
                "switch_id": k["switch_id"],
                "tab": "alerts",
            }
        )
    return out
