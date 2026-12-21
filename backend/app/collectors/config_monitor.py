import asyncio
import logging

from app.applog import log_event
from app.collectors.config_collector import capture_switch_config
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import Switch

logger = logging.getLogger(__name__)


def _capture_one(switch_id: int) -> None:
    db = SessionLocal()
    sw = None
    try:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if sw:
            capture_switch_config(sw, db)
    except Exception as exc:
        logger.error("Config snapshot error for switch %s: %s", switch_id, exc)
        sw_name = sw.name if sw else f"#{switch_id}"
        log_event(
            level="error",
            source="config_snapshot",
            switch_id=switch_id,
            message=f"Falha ao capturar configuração de {sw_name}: {exc}",
        )
    finally:
        db.close()


async def config_snapshot_loop(interval_seconds: int = 86400) -> None:
    """Once a day (also right away on startup), capture every switch's
    running-config as that day's version, flagging what changed since the
    previous day."""
    while True:
        db = SessionLocal()
        try:
            switch_ids = [s.id for s in db.query(Switch).all() if not is_demo_address(s.ip_address)]
        finally:
            db.close()

        for switch_id in switch_ids:
            await asyncio.to_thread(_capture_one, switch_id)

        await asyncio.sleep(interval_seconds)
