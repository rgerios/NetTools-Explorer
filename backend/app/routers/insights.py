import threading
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.environment import build_environment_overview
from app.auth import get_current_user
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/insights", tags=["insights"])

# Every open screen asks for this every few seconds. They share one answer, for
# longer when it was expensive.
MIN_SECONDS, MAX_SECONDS, TIMES_COST = 5, 60, 10
_answers: dict[tuple, tuple[float, float, dict]] = {}  # (valid until, made at, answer)
_working: dict[tuple, threading.Lock] = defaultdict(threading.Lock)


@router.get("/overview")
def environment_overview(
    hours: int = Query(24, ge=1, le=720),
    fresh: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    key = (id(db.get_bind()), hours)
    asked = time.monotonic()
    with _working[key]:
        until, made, answer = _answers.get(key, (0, 0, None))
        # One made while this request waited is as fresh as a new one.
        if answer is None or (made < asked if fresh else until <= asked):
            start = time.monotonic()
            answer = build_environment_overview(db, hours=hours)
            made = time.monotonic()
            _answers[key] = (made + min(MAX_SECONDS, max(MIN_SECONDS, TIMES_COST * (made - start))), start, answer)
    return answer
