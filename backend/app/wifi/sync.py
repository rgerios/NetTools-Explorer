"""Keeps the access points up to date, finds the switch port of each one and
opens the alert of those that went down."""

import asyncio
import logging
import re
import threading
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.applog import log_event
from app.collectors.parsers import normalize_port_name
from app.crypto import decrypt_secret
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import Alert, MacEntry, Switch, SwitchPort, SyslogMessage, WifiAp, WifiClient, WifiController, WifiSample
from app.wifi.health import get_settings
from app.wifi.unifi import Controller, LoginError, Snapshot, TooManyLogins, UnifiError

logger = logging.getLogger(__name__)

KIND = "wifi-ap-down"
TICK_SECONDS = 10
SAMPLE_EVERY = timedelta(minutes=5)
REST = timedelta(minutes=10)
REOPEN = timedelta(minutes=30)  # down again this soon is the same incident
AROUND = timedelta(minutes=10)  # log messages of the port near the moment it went down
_PORT = re.compile(r"\b[a-z][a-z-]*\s?\d+(?:/\d+){1,3}\b", re.IGNORECASE)
_PORT_EVENT = re.compile(r"down|disable|power|inline|poe", re.IGNORECASE)

_open: dict[int, Controller] = {}
_locks: dict[int, threading.RLock] = defaultdict(threading.RLock)


def colon(mac: str) -> str:
    return ":".join(re.findall("..", mac))


def forget_session(controller_id: int) -> None:
    with _locks[controller_id]:
        session = _open.pop(controller_id, None)
        if session:
            session.close()


# --- where each access point is connected ---


def locate(db: Session, aps: list[WifiAp]) -> dict[int, tuple[int, str]]:
    """Access point -> (switch, port). Its MAC shows up in every switch on the
    way, so the ports between switches do not count."""
    wired = {a.mac: a for a in aps if not a.mesh}
    ports = {(p.switch_id, normalize_port_name(p.name)): p for p in db.query(SwitchPort)}
    # An access point that announces itself as a bridge is taken for a switch.
    by_name: dict[str, list[SwitchPort]] = defaultdict(list)
    for p in ports.values():
        if name := p.uplink_remote_device or (p.connected_device_name if p.connected_device_type == "ap" else None):
            by_name[name.strip().lower()].append(p)
    seen: dict[str, list[tuple[int, str]]] = defaultdict(list)
    crowd: Counter = Counter()
    for switch_id, mac, port in db.query(MacEntry.switch_id, MacEntry.mac_address, MacEntry.port_name):
        key = (switch_id, normalize_port_name(port))
        crowd[key] += 1
        digits = re.sub(r"[^0-9a-f]", "", mac.lower())
        if digits in wired:
            seen[digits].append(key)
    out = {}
    for mac, ap in wired.items():
        named = by_name.get(ap.name.strip().lower(), [])
        if len(named) == 1:
            out[ap.id] = (named[0].switch_id, named[0].name)
            continue
        direct = [k for k in seen[mac] if k in ports and not ports[k].is_uplink]
        if direct:
            best = min(direct, key=lambda k: (crowd[k], k))
            out[ap.id] = (best[0], ports[best].name)
    return out


# --- alerts ---


def _port_log(db: Session, ap: WifiAp, since: datetime) -> Optional[str]:
    wanted, m = normalize_port_name(ap.switch_port), SyslogMessage
    rows = db.query(m.message).filter(m.switch_id == ap.switch_id, m.received_at >= since - AROUND, m.received_at <= since + AROUND).order_by(m.received_at.desc()).limit(500)
    for (text,) in rows:
        if _PORT_EVENT.search(text) and any(normalize_port_name(p) == wanted for p in _PORT.findall(text)):
            return text[:300]
    return None


def explain(db: Session, ap: WifiAp, since: datetime) -> tuple[str, str, list[dict]]:
    """Hypothesis, next step and the facts behind them."""
    facts = [{"label": "Local", "text": ap.site}] + [{"label": k, "text": v} for k, v in (("IP", ap.ip), ("Modelo", ap.model)) if v]
    if ap.mesh:
        parent = db.query(WifiAp.name, WifiAp.state).filter(WifiAp.controller_id == ap.controller_id, WifiAp.mac == ap.parent_mac).first()
        facts.append({"label": "Ligação", "text": f"sem fio, por {parent[0]}" if parent else "sem fio"})
        if parent and parent[1] == "offline":
            return f"O AP que leva a rede até ele, {parent[0]}, também está fora do ar.", f"Recupere {parent[0]} primeiro.", facts
        return "Ele chega à rede por outro AP, sem cabo. Pode ser falta de energia ou perda do sinal entre os dois.", "Confira a energia do AP e a distância até o AP que o alimenta.", facts
    sw = db.get(Switch, ap.switch_id) if ap.switch_id else None
    if sw is None:
        return "O controlador não recebe resposta dele. A porta do switch não é conhecida.", "Confira energia e cabo no local. Coletar os switches ajuda a achar a porta.", facts
    where = f"{ap.switch_port} de {sw.name}"
    facts.append({"label": "Porta do switch", "text": where})
    if sw.status == "offline":
        return f"O switch {sw.name}, onde ele está ligado, também não responde.", f"Recupere {sw.name} primeiro.", facts
    if log := _port_log(db, ap, since):
        facts.append({"label": "Syslog do switch", "text": log})
        return f"O switch registrou um evento na porta {where} perto do horário da queda. Isso aponta para cabo, energia (PoE) ou bloqueio da porta.", "Confira a porta, o PoE e o cabo.", facts
    port = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id, SwitchPort.name == ap.switch_port).first()
    if port is None or sw.last_collected_at is None or sw.last_collected_at < since:
        return f"Ele estava na porta {where}. A última coleta do switch é anterior à queda, então o estado da porta não é conhecido.", f"Colete {sw.name} para ver se a porta está ativa.", facts
    if port.status != "up":
        state = "bloqueada por proteção" if port.status == "err-disabled" else "sem link"
        return f"A porta {where} está {state}. Isso aponta para cabo, energia (PoE) ou a própria porta.", "Confira a porta, o PoE e o cabo.", facts
    return f"A porta {where} está ativa, então o AP tem link. O problema pode ser no AP, na VLAN ou no caminho até o controlador.", "Teste o ping até o AP e, se não responder, reinicie-o no local.", facts


def _close(alert: Alert, now: datetime) -> None:
    alert.ended_at = max(now, alert.started_at)


def update_alerts(db: Session, controller_id: int, now: datetime) -> None:
    s = get_settings(db)
    aps = {a.mac: a for a in db.query(WifiAp).filter(WifiAp.controller_id == controller_id)}
    mine = [a for a in db.query(Alert).filter(Alert.kind == KIND, (Alert.ended_at.is_(None)) | (Alert.ended_at >= now - REOPEN)).order_by(Alert.id) if a.evidence.get("controller_id") == controller_id]
    latest = {a.subject: a for a in mine}
    for mac, ap in aps.items():
        alert = latest.pop(colon(mac), None)
        if ap.state != "offline":
            if alert and alert.ended_at is None:
                _close(alert, now)
            continue
        since = ap.offline_since or now
        if (alert is None or alert.ended_at) and now - since < timedelta(minutes=s.offline_minutes):
            continue
        if alert is None:
            alert = Alert(kind=KIND, subject=colon(mac), started_at=since)
            db.add(alert)
        text, action, facts = explain(db, ap, since)
        alert.ended_at, alert.last_seen_at, alert.severity, alert.hypothesis = None, now, s.offline_severity, text
        alert.evidence = {"controller_id": controller_id, "switch_id": ap.switch_id, "subject_name": ap.name, "ip": ap.ip, "action": action, "facts": facts}
    for alert in latest.values():  # removed from the controller
        if alert.ended_at is None:
            _close(alert, now)


# --- reading ---


def store(db: Session, c: WifiController, snap: Snapshot, now: datetime) -> None:
    rows = {a.mac: a for a in db.query(WifiAp).filter(WifiAp.controller_id == c.id)}
    found = {a.mac: a for a in snap.aps}
    for mac in rows.keys() - found.keys():
        db.delete(rows.pop(mac))
    sample = c.last_sample_at is None or now - c.last_sample_at >= SAMPLE_EVERY
    for mac, ap in found.items():
        row = rows.get(mac)
        if row is None:
            row = rows[mac] = WifiAp(controller_id=c.id, mac=mac)
            db.add(row)
        for key in ("name", "site", "model", "version", "ip", "state", "cpu_pct", "mem_pct"):
            setattr(row, key, getattr(ap, key))
        alive = ap.state == "online"
        # Down, the controller repeats the last numbers it had.
        row.uptime, row.clients, row.satisfaction = (ap.uptime, ap.clients, ap.satisfaction) if alive else (None, 0 if ap.state == "offline" else None, None)
        row.radios = [asdict(r) for r in ap.radios] if alive else []
        if alive or row.parent_mac is None:
            row.mesh, row.parent_mac = ap.mesh, ap.parent_mac
        if ap.state == "offline":
            if row.offline_since is None:
                seen = datetime.utcfromtimestamp(ap.last_seen) if ap.last_seen else now
                row.offline_since = seen if datetime(2015, 1, 1) < seen <= now else now
        else:
            row.offline_since = None
    db.flush()
    for ap_id, (switch_id, port) in locate(db, list(rows.values())).items():
        row = next(r for r in rows.values() if r.id == ap_id)
        row.switch_id, row.switch_port = switch_id, port
    if sample:
        c.last_sample_at = now
        for row in rows.values():
            db.add_all(WifiSample(ap_id=row.id, recorded_at=now, band=r["band"], clients=r["clients"], busy_pct=r["busy_pct"], retries_pct=r["retries_pct"]) for r in row.radios)
    db.query(WifiClient).filter(WifiClient.ap_id.in_([r.id for r in rows.values()])).delete(synchronize_session=False)
    for st in snap.stations or []:
        if st.ap_mac in rows:
            db.add(WifiClient(ap_id=rows[st.ap_mac].id, **{k: v for k, v in asdict(st).items() if k != "ap_mac"}))
    c.version, c.read_only, c.clients_read, c.fingerprint = snap.version or c.version, snap.read_only, snap.stations is not None, snap.fingerprint
    c.last_ok_at, c.last_error, c.paused = now, None, False
    db.flush()
    update_alerts(db, c.id, now)


def collect(controller_id: int) -> None:
    """Reads one controller. What fails is written in its row."""
    with _locks[controller_id]:
        db = SessionLocal()
        try:
            c = db.get(WifiController, controller_id)
            if c is None or is_demo_address(c.host):
                return
            c.last_try_at = datetime.utcnow()
            had_error, name = c.last_error, c.name
            session = _open.get(controller_id) or Controller(c.host, c.port, c.username, decrypt_secret(c.password), c.fingerprint)
            db.commit()  # no transaction open while waiting for the network
            try:
                snap = session.read()
                _open[controller_id] = session
                c = db.get(WifiController, controller_id, populate_existing=True)
                if c is None:
                    return forget_session(controller_id)
                store(db, c, snap, datetime.utcnow())
                db.commit()
            except Exception as exc:
                db.rollback()
                _open.pop(controller_id, None)
                session.close()
                known = isinstance(exc, UnifiError)
                if not known:
                    logger.exception("Wi-Fi reading failed")
                error = str(exc) if known else f"Erro inesperado na leitura ({type(exc).__name__})."
                c = db.get(WifiController, controller_id, populate_existing=True)
                if c is None:
                    return
                c.last_error, c.paused = error[:300], isinstance(exc, LoginError)
                if isinstance(exc, TooManyLogins):
                    c.last_try_at = datetime.utcnow() + REST
                db.commit()
                if error != had_error:
                    log_event(level="error", source="wifi", message=f"Controlador {name}: {error}")
        finally:
            db.close()


def _due() -> list[int]:
    db = SessionLocal()
    try:
        wait, now = timedelta(seconds=get_settings(db).interval_seconds), datetime.utcnow()
        rows = db.query(WifiController).filter(WifiController.enabled.is_(True), WifiController.paused.is_(False))
        return [c.id for c in rows if not is_demo_address(c.host) and (c.last_try_at is None or now - c.last_try_at >= wait)]
    finally:
        db.close()


async def step() -> None:
    await asyncio.gather(*(asyncio.to_thread(collect, i) for i in await asyncio.to_thread(_due)))
