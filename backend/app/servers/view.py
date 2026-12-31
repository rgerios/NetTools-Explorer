"""The servers as people see them: one line each, whatever the number of sources."""

import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.demo_data import is_demo_address
from app.models import Asset, Datastore, Machine, MachineInfo, MachineSample, ServerSource
from app.servers.eol import end_of_support
from app.servers.reading import addresses
from app.servers.sync import KINDS, fullest, get_settings, is_fresh

WINDOW = timedelta(hours=1)
MIN_SAMPLES = 3
INFO = ("application", "owner", "sectors", "environment", "criticality", "notes")
SHOWN = 4
_WORST = ["fault", "warn", "ok"]
_NOTE = {
    "application": r"aplicacao|aplicacoes|application|app|sistema|servico|funcao", "owner": r"responsavel|responsaveis|dono|owner|contato",
    "sectors": r"setor|setores|area|areas|usuarios|usuarios principais|principais usuarios|departamento", "environment": r"ambiente|environment|env", "criticality": r"criticidade|criticality",
}
_CHOICES = {
    "environment": {"producao": "production", "production": "production", "prod": "production", "homologacao": "staging", "staging": "staging", "hml": "staging", "teste": "staging", "desenvolvimento": "development", "development": "development", "dev": "development"},
    "criticality": {"alta": "high", "critica": "high", "critico": "high", "high": "high", "media": "medium", "medium": "medium", "baixa": "low", "low": "low"},
}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().strip().lower()


def from_note(annotation: Optional[str]) -> dict[str, str]:
    """"Responsável: Ana" in the notes of the VM fills the field by itself."""
    out: dict[str, str] = {}
    for line in re.split(r"[\r\n]+|<br ?/?>|%0A", annotation or ""):
        key, colon, value = line.partition(":")
        value = value.strip().strip("*").strip()[:255]
        if not colon or not value:
            continue
        field = next((f for f, names in _NOTE.items() if re.fullmatch(names, _fold(key.strip("*#- ")))), None)
        if field and field not in out:
            chosen = _CHOICES[field].get(_fold(value)) if field in _CHOICES else value
            if chosen:
                out[field] = chosen
    return out


def _first(rows: Iterable[Machine], field: str) -> Any:
    return next((v for r in rows if (v := getattr(r, field)) not in (None, [], "")), None)


class Fleet:
    """Everything known, read once."""

    def __init__(self, db: Session, now: Optional[datetime] = None):
        self.db, self.now, self.s = db, now or datetime.utcnow(), get_settings(db)
        self.sources = {s.id: s for s in db.query(ServerSource).order_by(ServerSource.name, ServerSource.id)}
        self.fresh = {i: is_fresh(s, self.s, self.now) for i, s in self.sources.items()}
        self.info = {i.machine_id: i for i in db.query(MachineInfo)}
        self.assets = {a.machine_id: a for a in db.query(Asset).filter(Asset.machine_id.isnot(None))}
        rows = db.query(Machine).order_by(Machine.name, Machine.id).all()
        self.by_key = {(m.source_id, m.key): m for m in rows}
        self.also: dict[int, list[Machine]] = defaultdict(list)
        for m in rows:
            if m.same_as_id and m.gone_at is None:
                self.also[m.same_as_id].append(m)
        self.roots = [m for m in rows if m.same_as_id is None]
        since = self.now - WINDOW
        x = MachineSample
        self.recent = {i: (c, m) for i, c, m in db.query(x.machine_id, func.avg(x.cpu_pct), func.avg(x.mem_pct)).filter(x.recorded_at >= since).group_by(x.machine_id).having(func.count(x.id) >= MIN_SAMPLES)}

    def rank(self, m: Machine) -> int:
        return KINDS[self.sources[m.source_id].kind].rank

    def out(self, m: Machine, full: bool = False) -> dict[str, Any]:
        live = [x for x in sorted(self.also[m.id], key=lambda x: (self.rank(x), x.id)) if self.fresh[x.source_id]]
        inside = [x for x in live if self.sources[x.source_id].kind in ("linux", "windows")]
        rest = [x for x in live if x not in inside]
        use, system = [*inside, m, *rest], [m, *inside, *rest] if m.kind == "host" else [*inside, m, *rest]
        ok = self.fresh[m.source_id] and m.gone_at is None
        state = m.state if ok else next((x.state for x in live), "unknown")
        # Used and total of the same reading, or the division means nothing.
        memory = next(((x.mem_used, x.mem_total) for x in use if x.mem_used is not None and x.mem_total), (None, _first(use, "mem_total")))
        disks, parts = _first(use, "disks") or [], [p for x in (m, *live) for p in x.parts]
        note, person = from_note(m.annotation), self.info.get(m.id)
        about = {f: getattr(person, f, None) or note.get(f) for f in INFO}
        parent = self.by_key.get((m.source_id, m.parent_key)) if m.parent_key else None
        while parent is not None and parent.same_as_id:
            parent = self.db.get(Machine, parent.same_as_id)
        name, ends = _first(system, "os"), None
        if day := end_of_support(name):
            ends = {"date": day, "state": "ended" if day < self.now.date() else "soon" if day <= self.now.date() + timedelta(days=self.s.eol_days) else "ok"}
        bare = m.kind in ("vm", "container") or _first((m, *live), "virtual") is True
        health = [x.health for x in (m, *live) if x.health]
        stale = [s for s in m.snapshots if s.get("at") and datetime.fromisoformat(s["at"]) <= self.now - timedelta(days=self.s.snapshot_days)]
        asset = self.assets.get(m.id)
        on = state in ("on", "maintenance")
        data = {
            "id": m.id, "kind": m.kind, "name": m.name, "state": state, "gone_at": m.gone_at, "hostname": _first(use, "hostname"), "os": name, "kernel": _first(system, "kernel"), "support": ends,
            "virtual": bare, "cluster": m.cluster, "parent_id": parent.id if parent else None, "parent": parent.name if parent else None, "ips": addresses(ip for x in (m, *live) for ip in x.ips),
            "manufacturer": None if bare else _first((m, *live), "manufacturer"), "model": None if bare else _first((m, *live), "model"), "serial": None if bare else _first((m, *live), "serial"),
            "cpu_count": _first((m, *use), "cpu_count"), "cpu_pct": _first(use, "cpu_pct") if on else None, "mem_total": memory[1], "mem_used": memory[0] if on else None, "uptime": _first(use, "uptime") if on else None,
            "disk_pct": fullest(disks), "health": next((h for h in _WORST if h in health), None), "power": m.power, "old_snapshots": len(stale), "guest_tools": m.guest_tools,
            "sources": [{"id": x.source_id, "name": self.sources[x.source_id].name, "kind": self.sources[x.source_id].kind} for x in (m, *live)], "asset_id": asset.id if asset else None, **about,
        }
        if full:
            data |= {
                "disks": disks, "parts": parts, "macs": sorted({x for r in (m, *live) for x in r.macs}), "snapshots": m.snapshots, "annotation": m.annotation, "cpu_model": _first((m, *live), "cpu_model"),
                "services": _first(use, "services") or [], "ports": _first(use, "ports") or [], "programs": _first(use, "programs") or [], "first_seen": m.first_seen, "typed": {f: getattr(person, f, None) for f in INFO}, "from_note": note,
                "guests": [{"id": g.id, "name": g.name, "state": g.state} for g in self.roots if g.source_id == m.source_id and g.parent_key == m.key and g.gone_at is None],
            }
        return data

    def machines(self) -> list[dict[str, Any]]:
        return [self.out(m) for m in self.roots]


def overview(db: Session, admin: bool, now: Optional[datetime] = None) -> dict[str, Any]:
    fleet = Fleet(db, now)
    count: dict[int, int] = defaultdict(int)
    for m in fleet.by_key.values():
        count[m.source_id] += m.gone_at is None
    machines = fleet.machines()
    return {
        "machines": machines, "problems": problems(fleet, machines),
        "storages": [{"id": d.id, "name": d.name, "kind": d.kind, "total": d.total, "used": d.used, "shared": d.shared, "available": d.available, "source": fleet.sources[d.source_id].name} for d in db.query(Datastore).order_by(Datastore.name)],
        "sources": [
            {f: getattr(s, f) for f in ("id", "name", "kind", "host", "port", "device", "enabled", "version", "read_only", "warnings", "paused", "last_ok_at", "last_error")}
            | {"fresh": fleet.fresh[s.id], "demo": is_demo_address(s.host), "machines": count[s.id]} | ({"credential_id": s.credential_id, "fingerprint": s.fingerprint} if admin else {})
            for s in fleet.sources.values()
        ],
        "kinds": {k: {"label": v.label, "credential": v.credential, "port": v.port} for k, v in KINDS.items()},
        "settings": {c.name: getattr(fleet.s, c.name) for c in fleet.s.__table__.columns if c.name != "id"},
    }


def problems(fleet: Fleet, machines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What deserves attention, by machine. The limits are in ServerSettings."""
    s, out = fleet.s, []

    def add(m: Optional[dict[str, Any]], severity: str, kind: str, name: str, text: str) -> None:
        out.append({"machine_id": m["id"] if m else None, "severity": severity, "kind": kind, "name": name, "text": text})

    for m in machines:
        if m["gone_at"] is not None or m["state"] == "unknown":
            continue
        on, full = m["state"] in ("on", "maintenance"), m["disk_pct"]
        if on and full is not None and full >= s.disk_warn_pct:
            add(m, "critical" if full >= s.disk_critical_pct else "warning", "disk", m["name"], f"disco com {full:.0f}% em uso")
        ids = [m["id"], *(x.id for x in fleet.also[m["id"]])]
        cpu, memory = (max((float(v[i]) for x in ids if (v := fleet.recent.get(x)) and v[i] is not None), default=None) for i in (0, 1))
        if on and cpu is not None and cpu >= s.cpu_pct:
            add(m, "warning", "cpu", m["name"], f"CPU em {cpu:.0f}% na última hora")
        if on and memory is not None and memory >= s.mem_pct:
            add(m, "warning", "memory", m["name"], f"memória em {memory:.0f}% na última hora")
        if m["health"] in ("warn", "fault") and m["kind"] != "ups":
            add(m, "critical" if m["health"] == "fault" else "warning", "hardware", m["name"], "o próprio equipamento informa falha" if m["health"] == "fault" else "o próprio equipamento pede atenção")
        if m["old_snapshots"]:
            add(m, "warning", "snapshot", m["name"], f"{m['old_snapshots']} snapshot{'s' if m['old_snapshots'] > 1 else ''} com mais de {s.snapshot_days} dias")
        if on and m["support"] and m["support"]["state"] != "ok":
            verb = "sem correções de segurança desde" if m["support"]["state"] == "ended" else "perde as correções de segurança em"
            add(m, "info", "support", m["name"], f"{m['os']}, {verb} {m['support']['date']:%d/%m/%Y}")
        if p := m["power"]:
            if p.get("source") == "battery":
                left = f", restam {p['minutes']} min" if p.get("minutes") is not None else ""
                add(m, "critical", "ups", m["name"], f"funcionando na bateria{left}")
            elif p.get("source") in ("bypass", "none"):
                add(m, "warning", "ups", m["name"], "em bypass, sem a proteção da bateria" if p["source"] == "bypass" else "saída desligada")
            if p.get("battery_low"):
                add(m, "critical", "ups", m["name"], "bateria fraca")
            if p.get("replace_battery"):
                add(m, "warning", "ups", m["name"], "o nobreak pede a troca da bateria")
    for d in fleet.db.query(Datastore).order_by(Datastore.name):
        if not fleet.fresh[d.source_id]:
            continue
        pct = 100 * d.used / d.total if d.total and d.used is not None else None
        if d.available is False:
            add(None, "warning", "datastore", d.name, "indisponível")
        elif pct is not None and pct >= s.disk_warn_pct:
            add(None, "critical" if pct >= s.disk_critical_pct else "warning", "datastore", d.name, f"{pct:.0f}% em uso")
    return out


_TITLES = {
    "disk": ("Servidor com disco quase cheio", "Libere espaço ou aumente o disco antes que o serviço pare."),
    "cpu": ("Servidor com CPU alta", "Veja o que consome a CPU ou aumente a capacidade."),
    "memory": ("Servidor com memória alta", "Veja o que consome a memória ou aumente a capacidade."),
    "hardware": ("Falha de hardware em servidor", "Abra o servidor na tela Servidores e VMs para ver a peça."),
    "snapshot": ("Snapshot antigo em VM", "Snapshots crescem e deixam a VM lenta. Confirme que não servem mais e apague no hipervisor."),
    "support": ("Sistema sem suporte do fabricante, ou perto disso", "Planeje a atualização."),
    "ups": ("Nobreak pede atenção", "Confira a energia do local e o nobreak."),
    "datastore": ("Armazenamento quase cheio ou indisponível", "Um datastore cheio para todas as VMs que estão nele."),
}


def server_findings(db: Session, now: datetime) -> list[dict[str, Any]]:
    fleet, out = Fleet(db, now), []
    for s in fleet.sources.values():
        if s.enabled and s.last_error and not fleet.fresh[s.id]:
            out.append({"severity": "warning", "category": "server-source", "title": f"Sem leitura de {s.name}", "detail": s.last_error, "action": "Confira a fonte em Servidores e VMs. Até voltar, o estado do que ela mostra é desconhecido.", "tab": "servers"})
    found: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in problems(fleet, fleet.machines()):
        found[p["kind"]].append(p)
    order = ["critical", "warning", "info"]
    for kind, items in found.items():
        items.sort(key=lambda p: order.index(p["severity"]))
        title, action = _TITLES[kind]
        more = f" e mais {len(items) - SHOWN}" if len(items) > SHOWN else ""
        out.append({"severity": items[0]["severity"], "category": f"server-{kind}", "title": title, "detail": "; ".join(f"{p['name']}: {p['text']}" for p in items[:SHOWN]) + more + ".", "action": action, "tab": "servers"})
    return out
