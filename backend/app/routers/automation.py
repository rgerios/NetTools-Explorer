from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app import automation
from app.auth import get_current_user, require_admin
from app.database import get_db
from app.detection.baseline import get_settings as get_detection
from app.models import User
from app.schemas import AutomationIn

router = APIRouter(prefix="/api/automation", tags=["automation"])


def _state(db: Session) -> dict:
    row = automation.get_settings(db)
    storage = {}
    for field, targets in automation.RETENTION.items():
        column, condition = targets[0]
        q = db.query(func.count(), func.min(column))
        rows, oldest = (q if condition is None else q.filter(condition)).one()
        storage[field] = {"rows": rows, "oldest": oldest}
    return {
        **{field: getattr(row, field) for field in AutomationIn.model_fields},
        "next_collect_at": automation.next_collection_at(row),
        "last_collect_at": row.last_collect_at,
        "last_collect_ok": row.last_collect_ok,
        "last_collect_failed": row.last_collect_failed,
        "last_collect_skipped": row.last_collect_skipped,
        "collect_pending": row.collect_requested,
        "progress": automation.progress,
        "last_cleanup_at": row.last_cleanup_at,
        "last_cleanup_removed": row.last_cleanup_removed,
        "database_bytes": db.execute(text("SELECT pg_database_size(current_database())")).scalar(),
        "storage": storage,
    }


@router.get("")
def get_automation(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _state(db)


@router.put("")
def update_automation(payload: AutomationIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    learning = get_detection(db).learning_days
    if payload.flow_5m_retention_days and payload.flow_5m_retention_days <= learning:
        raise HTTPException(status_code=400, detail=f"O tráfego a cada 5 minutos precisa durar mais que o aprendizado ({learning} dias)")
    row = automation.get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return _state(db)


@router.post("/collect-now", status_code=202)
def collect_now(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    automation.get_settings(db).collect_requested = True
    db.commit()
    return _state(db)
