"""The list of equipment, the racks and what is about to expire."""

from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.firewall.adapters import ADAPTERS
from app.inventory.history import record
from app.models import Asset, ChangeLog, Circuit, Firewall, InventorySettings, Machine, Rack, Site, Switch, WifiAp

KINDS = {
    "switch": "Switch", "firewall": "Firewall", "ap": "Access point", "router": "Roteador", "server": "Servidor", "storage": "Storage", "ups": "Nobreak",
    "pdu": "Régua de energia", "patch-panel": "Patch panel", "dio": "DIO", "other": "Outro",
}
MAKERS = {"cisco": "Cisco", "dell": "Dell", "hp": "HPE", "aruba": "Aruba", "huawei": "Huawei", "juniper": "Juniper", "extreme": "Extreme"}  # by the start of the vendor of the profile
LINKS = ("switch_id", "ap_id", "firewall_id", "machine_id")
SHOWN = 4


def get_settings(db: Session) -> InventorySettings:
    row = db.get(InventorySettings, 1)
    if row is None:
        row = InventorySettings(id=1, expiry_days=60, history_days=730)
        db.add(row)
        db.commit()
    return row


def fill(asset: Asset, source: dict[str, Any]) -> Optional[str]:
    """Copies what the network says. Returns the old serial number if the equipment is another one."""
    old = asset.serial
    for field, value in source.items():
        if value and getattr(asset, field) != value:
            setattr(asset, field, value)
    return old if old and source.get("serial") and source["serial"] != old else None


def _sources(db: Session) -> dict[tuple[str, int], tuple[str, dict[str, Any], Optional[int]]]:
    out = {}
    for sw in db.query(Switch):
        out["switch_id", sw.id] = "switch", {"name": sw.name, "manufacturer": next((name for start, name in MAKERS.items() if sw.vendor.startswith(start)), None), "model": sw.model, "serial": sw.serial_number}, sw.site_id
    where = {i: s for i, s in db.query(Switch.id, Switch.site_id)}
    for ap in db.query(WifiAp):
        out["ap_id", ap.id] = "ap", {"name": ap.name, "manufacturer": "Ubiquiti", "model": ap.model}, where.get(ap.switch_id)
    for fw in db.query(Firewall).filter(Firewall.authorized.is_(True)):
        out["firewall_id", fw.id] = "firewall", {"name": fw.name, "manufacturer": ADAPTERS[fw.vendor].label if fw.vendor in ADAPTERS else None, "serial": fw.serial}, None
    # Only what takes space in the room: a virtual machine is not equipment.
    from app.servers.view import Fleet

    for m in Fleet(db).machines():
        if m["gone_at"] is None and not m["virtual"] and (m["kind"] in ("host", "ups", "storage") or m["model"] and m["serial"]):
            kind = m["kind"] if m["kind"] in ("ups", "storage") else "server"
            out["machine_id", m["id"]] = kind, {"name": m["name"][:120], "manufacturer": m["manufacturer"], "model": m["model"], "serial": m["serial"]}, None
    return out


def _follow_machines(db: Session) -> None:
    """The same server may now be named by another source."""
    linked = {a.machine_id: a for a in db.query(Asset).filter(Asset.machine_id.isnot(None))}
    for m in db.query(Machine).filter(Machine.id.in_(list(linked)), Machine.same_as_id.isnot(None)):
        if m.same_as_id not in linked:
            linked[m.id].machine_id = m.same_as_id
    db.flush()


def _typed(db: Session, kind: str, source: dict[str, Any]) -> Optional[Asset]:
    """The server that somebody had already written down, instead of a second one."""
    free = [a for a in db.query(Asset).filter(Asset.kind == kind) if not any(getattr(a, link) for link in LINKS)]
    same = lambda a, f: bool(source.get(f)) and (getattr(a, f) or "").strip().lower() == source[f].lower()  # noqa: E731
    found = [a for a in free if same(a, "serial")] or [a for a in free if same(a, "name") and not (a.serial and source.get("serial"))]
    return found[0] if len(found) == 1 else None


def sync_assets(db: Session) -> int:
    """Monitored equipment enters the list by itself. One that is no longer
    monitored stays, without the link: the box still exists somewhere."""
    _follow_machines(db)
    known = {(link, getattr(a, link)): a for a in db.query(Asset) for link in LINKS if getattr(a, link)}
    added = 0
    for key, (kind, source, site_id) in _sources(db).items():
        asset = known.get(key)
        if asset is None and key[0] == "machine_id" and (asset := _typed(db, kind, source)):
            asset.machine_id = key[1]
        if asset is None:
            asset = Asset(kind=kind, name=source["name"], site_id=site_id, status="active", u_height=1, face="both", **{key[0]: key[1]})
            db.add(asset)
            added += 1
        old = fill(asset, source)
        if old:
            asset.replaced_serial = old
            record(db, "asset", asset.id, asset.name, {"serial": [old, asset.serial]})
    db.commit()
    return added


def run_inventory(now: Optional[datetime] = None) -> int:
    db = SessionLocal()
    try:
        added = sync_assets(db)
        limit = (now or datetime.utcnow()) - timedelta(days=get_settings(db).history_days)
        db.query(ChangeLog).filter(ChangeLog.at < limit).delete(synchronize_session=False)
        db.commit()
        return added
    finally:
        db.close()


def units(asset: Asset) -> range:
    return range(asset.position, asset.position + asset.u_height)


def place_error(db: Session, asset: Asset) -> Optional[str]:
    """Why this equipment does not fit where somebody put it."""
    if asset.position is None:
        return None
    rack = db.get(Rack, asset.rack_id) if asset.rack_id else None
    if rack is None:
        return "Escolha o rack para informar a posição"
    if units(asset)[-1] > rack.u_height:
        return f"O rack {rack.name} tem {rack.u_height}U; o equipamento passaria do topo"
    for other in db.query(Asset).filter(Asset.rack_id == rack.id, Asset.position.isnot(None), Asset.id != (asset.id or 0)):
        shared = "both" in (asset.face, other.face) or asset.face == other.face
        if shared and other.position <= units(asset)[-1] and asset.position <= units(other)[-1]:
            return f"A posição já está ocupada por {other.name}"
    return None


def _deadline(day: Optional[date], today: date, days: int) -> Optional[str]:
    if day is None:
        return None
    return "ended" if day < today else "soon" if day <= today + timedelta(days=days) else "ok"


def asset_out(a: Asset, states: dict[tuple[str, int], str], today: date, days: int) -> dict[str, Any]:
    link = next(((f, getattr(a, f)) for f in LINKS if getattr(a, f)), None)
    fields = ("id", "kind", "name", "manufacturer", "model", "serial", "replaced_serial", "asset_tag", "status", "site_id", "rack_id", "position", "u_height", "face",
              "purchase_date", "warranty_until", "support_until", "supplier", "notes", "switch_id", "machine_id")
    return {f: getattr(a, f) for f in fields} | {
        "monitored": link is not None, "live": states.get(link) if link else None,
        "warranty": _deadline(a.warranty_until, today, days), "support": _deadline(a.support_until, today, days),
    }


def inventory(db: Session, today: Optional[date] = None) -> dict[str, Any]:
    today, s = today or date.today(), get_settings(db)
    states = {("switch_id", i): x for i, x in db.query(Switch.id, Switch.status)} | {("ap_id", i): x for i, x in db.query(WifiAp.id, WifiAp.state)}
    states |= {("machine_id", i): {"on": "online", "maintenance": "online", "off": "offline"}.get(x, "unknown") for i, x in db.query(Machine.id, Machine.state)}
    assets = [asset_out(a, states, today, s.expiry_days) for a in db.query(Asset).order_by(Asset.name, Asset.id)]
    racks = []
    for r in db.query(Rack).order_by(Rack.name):
        inside = [a for a in assets if a["rack_id"] == r.id]
        taken = {u for a in inside if a["position"] for u in range(a["position"], a["position"] + a["u_height"])}
        longest = run = 0
        for u in range(1, r.u_height + 1):
            run = 0 if u in taken else run + 1
            longest = max(longest, run)
        racks.append({"id": r.id, "name": r.name, "site_id": r.site_id, "room": r.room, "u_height": r.u_height, "notes": r.notes, "assets": len(inside), "used": len(taken), "free": r.u_height - len(taken), "longest": longest})
    return {"assets": assets, "racks": racks, "kinds": KINDS, "sites": {i: n for i, n in db.query(Site.id, Site.name).order_by(Site.name)}, "expiry_days": s.expiry_days}


def _day(d: date) -> str:
    return f"{d:%d/%m/%Y}"


def inventory_findings(db: Session, today: Optional[date] = None) -> list[dict[str, Any]]:
    today, out = today or date.today(), []
    limit = today + timedelta(days=get_settings(db).expiry_days)

    def add(severity: str, category: str, title: str, lines: list[str], action: str, tab: str) -> None:
        if lines:
            more = f" e mais {len(lines) - SHOWN}" if len(lines) > SHOWN else ""
            out.append({"severity": severity, "category": category, "title": title, "detail": "; ".join(lines[:SHOWN]) + more + ".", "action": action, "tab": tab})

    circuits = db.query(Circuit).filter(Circuit.status == "active", Circuit.contract_until <= limit).order_by(Circuit.contract_until).all()
    add("warning", "circuit-contract", "Contrato de operadora vencendo", [f"{c.provider} {c.cid} em {_day(c.contract_until)}" for c in circuits if c.contract_until >= today],
        "Negocie a renovação ou a troca antes da data.", "circuits")
    add("info", "circuit-ended", "Contrato de operadora com data vencida", [f"{c.provider} {c.cid} desde {_day(c.contract_until)}" for c in circuits if c.contract_until < today],
        "Se foi renovado, atualize a data em Circuitos.", "circuits")
    used = db.query(Asset).filter(Asset.status == "active")
    ending = used.filter(Asset.warranty_until.between(today, limit)).order_by(Asset.warranty_until)
    add("warning", "asset-warranty", "Garantia de equipamento vencendo", [f"{a.name} em {_day(a.warranty_until)}" for a in ending], "Avalie renovar a garantia ou ter uma peça de reserva.", "assets")
    old = used.filter(Asset.support_until < today).order_by(Asset.support_until)
    add("info", "asset-support", "Equipamento em uso sem suporte do fabricante", [f"{a.name} desde {_day(a.support_until)}" for a in old], "Sem correções de segurança. Planeje a troca.", "assets")
    add("info", "asset-replaced", "Equipamento com outro número de série", [f"{a.name}: era {a.replaced_serial}, agora {a.serial}" for a in used.filter(Asset.replaced_serial.isnot(None)).order_by(Asset.name)],
        "Se foi trocado, confira o patrimônio e a garantia em Equipamentos e salve.", "assets")
    return out
