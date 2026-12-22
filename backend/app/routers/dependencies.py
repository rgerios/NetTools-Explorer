import ipaddress
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.capacity.traffic import zone_label
from app.database import get_db
from app.dependencies.days import get_settings
from app.dependencies.export import conversations_csv, matrix_csv
from app.dependencies.policy import check_zone
from app.dependencies.view import Conversations, graph, row_out, vlan_matrix
from app.detection.baseline import get_settings as detection_settings
from app.models import PolicyRule, Site, User

router = APIRouter(prefix="/api/dependencies", tags=["dependencies"])

LIMIT = 300
Days = Query(7, ge=1, le=90)
Only = Literal["all", "new", "rare", "attempt", "deny", "uncovered"]


def _ip(ip: Optional[str] = Query(None, max_length=45)) -> Optional[str]:
    if not ip:
        return None
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        raise HTTPException(422, "Endereço IP inválido")


def _file(content: bytes, name: str) -> Response:
    return Response(content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/graph")
def read_graph(
    days: int = Days, level: Literal["site", "network", "asset"] = "site", only: Only = "all", focus: Optional[str] = Query(None, max_length=60),
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    try:
        ip = str(ipaddress.ip_address(focus)) if level == "asset" and focus else None
    except ValueError:
        ip = None  # the internet or a cloud region
    c = Conversations(db, days, ip)
    return {**c.info(), "counts": c.counts(), **graph(c, level, only, focus)}


@router.get("/conversations")
def read_conversations(days: int = Days, only: Only = "all", ip: Optional[str] = Depends(_ip), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    c = Conversations(db, days, ip)
    rows = c.pick(only)
    return {
        **c.info(), "counts": c.counts(), "total": len(rows), "rows": [row_out(r, bool(ip)) for r in rows[:LIMIT]],
        "asset": next((h for r in c.rows for h in (row_out(r, True)["client"], row_out(r, True)["server"]) if h["ip"] == ip), None) if ip else None,
    }


@router.get("/conversations.csv")
def export_conversations(days: int = Days, only: Only = "all", ip: Optional[str] = Depends(_ip), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    c = Conversations(db, days, ip)
    name = f"dependencias-{(ip or 'rede').replace(':', '-')}-{c.until}.csv"
    return _file(conversations_csv(c, c.pick(only), ZoneInfo(detection_settings(db).timezone)), name)


@router.get("/assets")
def find_assets(days: int = Days, q: str = Query("", max_length=80), db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Internal hosts by volume, matching the name or the address."""
    c = Conversations(db, days)
    found: dict[str, dict] = {}
    for r in c.rows:
        if r["attempt"]:
            continue
        for host, role in ((r["client"], "uses"), (r["server"], "serves")):
            if host["public"]:
                continue
            row = found.setdefault(host["ip"], {"ip": host["ip"], "name": host["name"], "site": host["site"], "bytes": 0, "uses": 0, "serves": 0})
            row["bytes"] += r["bytes"]
            row[role] += 1
    text = q.strip().lower()
    rows = [r for r in found.values() if text in r["ip"] or text in (r["name"] or "").lower()]
    return sorted(rows, key=lambda r: (-(r["serves"] > 0), -r["bytes"]))[:20]


@router.get("/vlans")
def read_vlans(days: int = Days, site_id: Optional[int] = None, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    c = Conversations(db, days)
    return {**c.info(), **vlan_matrix(c, site_id)}


@router.get("/vlans.csv")
def export_vlans(days: int = Days, site_id: Optional[int] = None, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    c = Conversations(db, days)
    return _file(matrix_csv(c.info(), vlan_matrix(c, site_id)), f"matriz-vlans-{c.until}.csv")


class SettingsIn(BaseModel):
    rare_samples: int = Field(ge=1, le=1000)
    internet_detail: int = Field(ge=0, le=500)


@router.get("/settings")
def read_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    row = get_settings(db)
    return {f: getattr(row, f) for f in SettingsIn.model_fields}


@router.put("/settings")
def update_settings(payload: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return read_settings(db, user)


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    action: Literal["allow", "deny"]
    src: str = Field(max_length=60)
    dst: str = Field(max_length=60)
    protocol: Optional[Literal[1, 6, 17]] = None
    port_from: Optional[int] = Field(default=None, ge=1, le=65535)
    port_to: Optional[int] = Field(default=None, ge=1, le=65535)

    @field_validator("src", "dst")
    @classmethod
    def _zone(cls, v: str) -> str:
        try:
            return check_zone(v)
        except ValueError:
            raise ValueError("origem ou destino inválido")

    @model_validator(mode="after")
    def _ports(self):
        self.port_to = self.port_to or self.port_from
        if self.port_from is None and self.port_to is not None or self.port_from and self.port_to < self.port_from:
            raise ValueError("faixa de portas inválida")
        if self.protocol == 1 and self.port_from:
            raise ValueError("ICMP não tem porta")
        return self


def _zone_text(zone: str, sites: dict[int, str]) -> str:
    kind, _, detail = zone.partition(":")
    if kind in ("vlan", "net"):
        return f"VLAN {detail}" if kind == "vlan" else detail
    return zone_label(zone, sites)


def _rules(db: Session) -> list[PolicyRule]:
    return db.query(PolicyRule).order_by(PolicyRule.position, PolicyRule.id).all()


def _rule(db: Session, rule_id: int) -> PolicyRule:
    row = db.get(PolicyRule, rule_id)
    if row is None:
        raise HTTPException(404, "Regra não encontrada")
    return row


@router.get("/policy")
def read_policy(days: int = Days, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    c, sites = Conversations(db, days), dict(db.query(Site.id, Site.name))
    seen: dict[int, list[int]] = {}
    for r in c.rows:
        if r["rule"]:
            total = seen.setdefault(r["rule"].id, [0, 0])
            total[0] += 1
            total[1] += r["bytes"]
    return {
        **c.info(), "counts": c.counts(),
        "rules": [
            {
                **{f: getattr(r, f) for f in ("id", *RuleIn.model_fields)}, "src_label": _zone_text(r.src, sites), "dst_label": _zone_text(r.dst, sites),
                "conversations": seen.get(r.id, [0, 0])[0], "bytes": seen.get(r.id, [0, 0])[1],
            }
            for r in _rules(db)
        ],
    }


@router.post("/policy", status_code=201)
def add_rule(payload: RuleIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = PolicyRule(**payload.model_dump(), position=(db.query(func.max(PolicyRule.position)).scalar() or 0) + 1)
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.put("/policy/{rule_id}")
def update_rule(rule_id: int, payload: RuleIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    row = _rule(db, rule_id)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return {"id": row.id}


@router.post("/policy/{rule_id}/up", status_code=204)
def move_rule_up(rule_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    rows, row = _rules(db), _rule(db, rule_id)
    place = rows.index(row)
    if place:
        rows[place - 1], rows[place] = row, rows[place - 1]
    for n, r in enumerate(rows, 1):
        r.position = n
    db.commit()


@router.delete("/policy/{rule_id}", status_code=204)
def remove_rule(rule_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.delete(_rule(db, rule_id))
    db.commit()
