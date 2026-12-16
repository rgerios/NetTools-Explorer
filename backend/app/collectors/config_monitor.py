import asyncio
import logging

from app.collectors.config_collector import capture_switch_config
from app.database import SessionLocal
from app.models import Switch

logger = logging.getLogger(__name__)


def _capture_one(switch_id: int) -> None:
    db = SessionLocal()
    try:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if sw:
            capture_switch_config(sw, db)
    except Exception as exc:
        logger.error("Config snapshot error for switch %s: %s", switch_id, exc)
    finally:
        db.close()


async def config_snapshot_loop(interval_seconds: int = 86400) -> None:
    """Once a day (also right away on startup), capture every switch's
    running-config as that day's version, flagging what changed since the
    previous day."""
    while True:
        db = SessionLocal()
        try:
            switch_ids = [s.id for s in db.query(Switch).all()]
        finally:
            db.close()

        for switch_id in switch_ids:
            await asyncio.to_thread(_capture_one, switch_id)

        await asyncio.sleep(interval_seconds)
