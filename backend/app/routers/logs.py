from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AppLog, Switch, User
from app.schemas import AppLogOut

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("", response_model=list[AppLogOut])
def list_logs(
    level: Optional[str] = None,
    switch_id: Optional[int] = None,
    hours: Optional[int] = Query(None, ge=1, le=24 * 30),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(AppLog, Switch.name).outerjoin(Switch, AppLog.switch_id == Switch.id)
    if level:
        q = q.filter(AppLog.level == level)
    if switch_id is not None:
        q = q.filter(AppLog.switch_id == switch_id)
    if hours is not None:
        since = datetime.utcnow() - timedelta(hours=hours)
        q = q.filter(AppLog.created_at >= since)
    rows = q.order_by(AppLog.id.desc()).limit(limit).all()
    return [
        {
            "id": row.id,
            "level": row.level,
            "source": row.source,
            "switch_id": row.switch_id,
            "switch_name": switch_name,
            "message": row.message,
            "created_at": row.created_at,
        }
        for row, switch_name in rows
    ]


@router.get("/summary")
def logs_summary(
    hours: int = Query(24, ge=1, le=24 * 30),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = datetime.utcnow() - timedelta(hours=hours)
    rows = db.query(AppLog).filter(AppLog.created_at >= since).all()
    by_level: dict[str, int] = {}
    for r in rows:
        by_level[r.level] = by_level.get(r.level, 0) + 1
    return {"hours": hours, "total": len(rows), "by_level": by_level}
