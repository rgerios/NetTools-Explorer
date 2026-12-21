from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.environment import build_environment_overview
from app.auth import get_current_user
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("/overview")
def environment_overview(
    hours: int = Query(24, ge=1, le=720),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return build_environment_overview(db, hours=hours)
