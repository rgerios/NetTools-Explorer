"""What is wrong with the Wi-Fi now. The limits are in WifiSettings."""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, NamedTuple, Optional

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.demo_data import is_demo_address
from app.models import WifiAp, WifiClient, WifiController, WifiSample, WifiSettings

WINDOW = timedelta(hours=1)
MIN_SAMPLES = 3


class Problem(NamedTuple):
    kind: str
    text: str


# kind -> title for one access point, for several, what to do
KINDS = {
    "busy": ("Canal congestionado em 1 AP", "Canal congestionado em {n} APs", "Mude para um canal menos usado, reduza a largura do canal ou a potência dos APs vizinhos."),
    "retries": ("Muitas retransmissões em 1 AP", "Muitas retransmissões em {n} APs", "Procure interferência, canal repetido em APs vizinhos e clientes longe do AP."),
    "crowded": ("Clientes demais em 1 AP", "Clientes demais em {n} APs", "Distribua os clientes entre os APs próximos ou acrescente um AP na área."),
    "weak": ("Clientes com sinal fraco em 1 AP", "Clientes com sinal fraco em {n} APs", "Confira a cobertura no local. Os clientes podem estar presos a um AP distante."),
}


def get_settings(db: Session) -> WifiSettings:
    if db.get(WifiSettings, 1) is None:
        db.execute(insert(WifiSettings).values(id=1).on_conflict_do_nothing())
        db.commit()
    return db.get(WifiSettings, 1)


def is_fresh(c: WifiController, s: WifiSettings, now: datetime) -> bool:
    """Old data must not pass for the present."""
    if is_demo_address(c.host):
        return True
    return c.enabled and c.last_ok_at is not None and now - c.last_ok_at <= max(timedelta(seconds=3 * s.interval_seconds), timedelta(minutes=5))


def _n(value: float) -> str:
    return f"{value:.0f}"


def problems(db: Session, now: Optional[datetime] = None) -> dict[int, list[Problem]]:
    """By access point, for those online in controllers that are answering."""
    now, s = now or datetime.utcnow(), get_settings(db)
    fresh = [c.id for c in db.query(WifiController) if is_fresh(c, s, now)]
    ids = {i for (i,) in db.query(WifiAp.id).filter(WifiAp.controller_id.in_(fresh), WifiAp.state == "online")}
    out: dict[int, list[Problem]] = defaultdict(list)
    crowd: dict[int, float] = defaultdict(float)
    m = WifiSample
    rows = db.query(m.ap_id, m.band, func.count(m.id), func.avg(m.busy_pct), func.avg(m.retries_pct), func.avg(m.clients)).filter(m.recorded_at >= now - WINDOW).group_by(m.ap_id, m.band).order_by(m.ap_id, m.band)
    for ap, band, n, busy, retries, clients in rows:
        if ap not in ids or n < MIN_SAMPLES:
            continue
        crowd[ap] += float(clients or 0)
        if busy is not None and busy >= s.busy_pct:
            out[ap].append(Problem("busy", f"canal de {band} GHz ocupado {_n(busy)}% do tempo"))
        if retries is not None and retries >= s.retries_pct:
            out[ap].append(Problem("retries", f"{_n(retries)}% de retransmissões em {band} GHz"))
    for ap, clients in crowd.items():
        if clients >= s.max_clients:
            out[ap].append(Problem("crowded", f"{_n(clients)} clientes em média"))
    weak = db.query(WifiClient.ap_id, func.count(WifiClient.id)).filter(WifiClient.signal <= s.weak_signal_dbm).group_by(WifiClient.ap_id)
    for ap, n in weak:
        if ap in ids and n >= s.weak_clients:
            out[ap].append(Problem("weak", f"{n} clientes com {s.weak_signal_dbm} dBm ou menos"))
    return dict(out)


def wifi_findings(db: Session, now: datetime) -> list[dict[str, Any]]:
    s, out = get_settings(db), []

    def add(severity: str, category: str, title: str, detail: str, action: str) -> None:
        out.append({"severity": severity, "category": category, "title": title, "detail": detail, "action": action, "tab": "wifi"})

    for c in db.query(WifiController).filter(WifiController.enabled.is_(True)).order_by(WifiController.name):
        if not is_fresh(c, s, now) and c.last_error:
            add("warning", "wifi-controller", f"Sem leitura do controlador {c.name}", c.last_error, "Confira o controlador na tela Wi-Fi. Até voltar, o estado dos APs é desconhecido.")
    names = dict(db.query(WifiAp.id, WifiAp.name))
    by_kind: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for ap, found in problems(db, now).items():
        for p in found:
            by_kind[p.kind][ap].append(p.text)
    for kind, (one, many, action) in KINDS.items():
        aps = by_kind.get(kind)
        if aps:
            lines = sorted(f"{names[ap]}: {', '.join(texts)}" for ap, texts in aps.items())
            more = f" e mais {len(lines) - 3}" if len(lines) > 3 else ""
            when = "" if kind == "weak" else " Média da última hora."
            add("warning", f"wifi-{kind}", one if len(aps) == 1 else many.format(n=len(aps)), "; ".join(lines[:3]) + more + "." + when, action)
    return out
