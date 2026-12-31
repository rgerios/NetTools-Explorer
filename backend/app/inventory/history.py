"""Writes down who changed what. Works on every session of a logged-in person
(app.auth puts the name in db.info), so no route has to remember to do it."""

import re
from datetime import date, datetime
from typing import Any, Iterator, Optional

from sqlalchemy import event, insert, inspect, select
from sqlalchemy.orm import Session

from app import models as m

# What people register. The rest is read from the network, all the time.
AUDITED = {
    m.Switch: "switch", m.Site: "site", m.KnownNetwork: "network", m.IpRange: "range", m.IpAddress: "address", m.Rack: "rack", m.Asset: "asset", m.Circuit: "circuit",
    m.Contact: "contact", m.Firewall: "firewall", m.WifiController: "wifi", m.PingTarget: "target", m.PolicyRule: "policy", m.AppRule: "app-rule", m.SecurityException: "exception",
    m.ServerSource: "server-source", m.ServerCredential: "credential", m.MachineInfo: "server", m.CalendarException: "calendar", m.User: "user", m.NotificationChannel: "channel", m.NotificationSilence: "silence",
    m.AutomationSettings: "settings", m.DiagnosticSettings: "settings", m.CapacitySettings: "settings", m.DependencySettings: "settings", m.DetectionSettings: "settings",
    m.FirewallSettings: "settings", m.WifiSettings: "settings", m.IpamSettings: "settings", m.InventorySettings: "settings", m.ServerSettings: "settings", m.AiSettings: "settings", m.AiProvider: "ai-key",
}
SETTINGS = {
    m.AutomationSettings: "Automação", m.DiagnosticSettings: "Diagnóstico", m.CapacitySettings: "Capacidade", m.DependencySettings: "Dependências", m.DetectionSettings: "Alertas",
    m.ServerSettings: "Servidores", m.FirewallSettings: "Firewalls", m.WifiSettings: "Wi-Fi", m.IpamSettings: "Endereços IP", m.InventorySettings: "Inventário", m.AiSettings: "Perguntas à IA",
}
ADMIN_ONLY = ("user", "channel", "ai-key", "credential")
HIDDEN = "•••"  # changed, without saying from what to what
_SECRET = re.compile(r"password|secret|community|api_key|username|fingerprint")
# Written by the application itself, not by who saved the form.
_OWN = re.compile(r"^(id|created_at|updated_at|created_by|last_.*|clock_offset|first_seen|baseline_at|evaluated_until|collect_requested|failures|next_try_at|after_alert_id|version|read_only|clients_read|paused|warnings)$")
_OWN_OF = {m.Switch: {"hostname", "model", "os_version", "serial_number", "status", "neighbors_at", "image_url"}, m.Asset: {"replaced_serial"}}
_PERSONAL = {m.Contact: {"phone", "email", "notes"}}
_LIMIT = 200


def _label(obj: Any) -> str:
    if type(obj) in SETTINGS:
        return SETTINGS[type(obj)]
    if isinstance(obj, m.Circuit):
        return f"{obj.provider} {obj.cid}"
    if isinstance(obj, m.MachineInfo):
        return inspect(obj).session.connection().execute(select(m.Machine.name).where(m.Machine.id == obj.machine_id)).scalar() or ""
    if isinstance(obj, m.IpAddress):
        return f"{obj.ip} ({obj.name})"
    if isinstance(obj, m.KnownNetwork):
        return f"{obj.name} ({obj.cidr})"
    return next((str(v) for f in ("name", "username", "reason", "kind") if (v := getattr(obj, f, None))), "")[:255]


def _plain(session: Session, column, value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)) and not column.foreign_keys:
        return value
    if column.foreign_keys:
        table = next(iter(column.foreign_keys)).column.table
        name = next((table.c[c] for c in ("name", "cid") if c in table.c), None)
        found = session.execute(select(name).where(table.c.id == value)).scalar() if name is not None else None
        return found or f"nº {value}"
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    return text if len(text) <= _LIMIT else text[:_LIMIT] + "…"


def _changes(session: Session, obj: Any, action: str) -> dict[str, list]:
    model, out, state = type(obj), {}, inspect(obj)
    for attr in state.mapper.column_attrs:
        field, column = attr.key, attr.columns[0]
        if _OWN.match(field) or field in _OWN_OF.get(model, ()):
            continue
        if action == "update":
            h = state.attrs[field].history
            if not h.has_changes():
                continue
            before, after = h.deleted[0] if h.deleted else None, h.added[0] if h.added else None
            if before == after:
                continue
        else:
            value = state.dict.get(field)
            if value in (None, "", [], {}):
                continue
            before, after = (None, value) if action == "create" else (value, None)
        if _SECRET.search(field) and not (model is m.User and field == "username") or field in _PERSONAL.get(model, ()):
            before, after = (HIDDEN if v else None for v in (before, after))
        else:
            before, after = _plain(session, column, before), _plain(session, column, after)
        out[field] = [before, after]
    return out


def _found(session: Session) -> Iterator[tuple[Any, str]]:
    for objects, action in ((session.new, "create"), (session.dirty, "update"), (session.deleted, "delete")):
        for obj in objects:
            # The row of settings is created by whoever opens the screen first.
            if type(obj) in AUDITED and not (type(obj) in SETTINGS and action == "create"):
                yield obj, action


@event.listens_for(Session, "after_flush")
def _write(session: Session, _context) -> None:
    user = session.info.get("username")
    if not user:
        return
    rows = []
    for obj, action in _found(session):
        changes = _changes(session, obj, action)
        if changes or action == "delete":
            number = getattr(obj, "id", None)
            rows.append({"at": datetime.utcnow(), "username": user, "action": action, "kind": AUDITED[type(obj)], "object_id": number, "label": _label(obj), "changes": changes})
    if rows:
        session.connection().execute(insert(m.ChangeLog), rows)


def record(db: Session, kind: str, object_id: Optional[int], label: str, changes: dict[str, list]) -> None:
    """Something the application noticed by itself."""
    db.add(m.ChangeLog(action="update", kind=kind, object_id=object_id, label=label, changes=changes))
