import logging
from typing import Optional

from app.database import SessionLocal
from app.models import AppLog

logger = logging.getLogger(__name__)


def log_event(level: str, source: str, message: str, switch_id: Optional[int] = None) -> None:
    """Persist an application event (typically a collection error) so it is
    visible in the Logs screen, in addition to the regular process logs."""
    try:
        db = SessionLocal()
        try:
            db.add(AppLog(level=level, source=source, message=message, switch_id=switch_id))
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.exception("Failed to persist app log event (source=%s)", source)
