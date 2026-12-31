from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.inventory.history import ADMIN_ONLY
from app.models import Asset, ChangeLog, User
from app.routers.sflow import _get

router = APIRouter(prefix="/api/history", tags=["history"])


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    asset_id: Optional[int] = None

    @field_validator("note")
    @classmethod
    def _text(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("escreva o que foi feito")
        return v.strip()


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("")
def read_history(
    kind: Optional[str] = Query(None, max_length=24),
    object_id: Optional[int] = None,
    action: Optional[str] = Query(None, max_length=8),
    q: str = Query("", max_length=120),
    before_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = db.query(ChangeLog)
    if user.role != "admin":
        rows = rows.filter(ChangeLog.kind.notin_(ADMIN_ONLY))
    for column, value in ((ChangeLog.kind, kind), (ChangeLog.object_id, object_id), (ChangeLog.action, action)):
        if value is not None:
            rows = rows.filter(column == value)
    if q.strip():
        rows = rows.filter(or_(*(c.ilike(_like(q.strip())) for c in (ChangeLog.label, ChangeLog.username, ChangeLog.note))))
    if before_id:
        rows = rows.filter(ChangeLog.id < before_id)
    found = rows.order_by(ChangeLog.id.desc()).limit(limit + 1).all()
    fields = ("id", "at", "username", "action", "kind", "object_id", "label", "changes", "note")
    return {"rows": [{f: getattr(r, f) for f in fields} for r in found[:limit]], "more": len(found) > limit}


@router.post("/notes", status_code=201)
def add_note(payload: NoteIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """What was done with the hands: a cable, a fan, a visit of the operator."""
    asset = _get(db, Asset, payload.asset_id) if payload.asset_id else None
    row = ChangeLog(username=user.username, action="note", kind="asset" if asset else "note", object_id=asset.id if asset else None, label=asset.name if asset else None, note=payload.note)
    db.add(row)
    db.commit()
    return {"id": row.id}
