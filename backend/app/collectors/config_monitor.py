import asyncio
import logging
import time

from app.applog import log_event
from app.collectors.config_collector import capture_switch_config
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import Switch

logger = logging.getLogger(__name__)


def _capture_one(switch_id: int) -> bool:
    db = SessionLocal()
    sw = None
    try:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if sw:
            capture_switch_config(sw, db)
        return True
    except Exception as exc:
        logger.error("Config snapshot error for switch %s: %s", switch_id, exc)
        sw_name = sw.name if sw else f"#{switch_id}"
        log_event(
            level="error",
            source="config_snapshot",
            switch_id=switch_id,
            message=f"Falha ao capturar configuração de {sw_name}: {exc}",
        )
        return False
    finally:
        db.close()


RETRY_SECONDS = 3600
ATTEMPTS = 3


def _switch_ids() -> list[int]:
    db = SessionLocal()
    try:
        return [s.id for s in db.query(Switch).all() if not is_demo_address(s.ip_address)]
    finally:
        db.close()


async def capture_all() -> list[int]:
    """Switches that could not be read after a few attempts, one hour apart."""
    pending = await asyncio.to_thread(_switch_ids)
    for attempt in range(ATTEMPTS):
        if attempt:
            await asyncio.sleep(RETRY_SECONDS)
        pending = [i for i in pending if not await asyncio.to_thread(_capture_one, i)]
        if not pending:
            break
    return pending


async def config_snapshot_loop(interval_seconds: int = 86400) -> None:
    """Once a day (also right away on startup), capture every switch's
    running-config as that day's version, flagging what changed since the
    previous day."""
    while True:
        started = time.monotonic()
        try:
            await capture_all()
        except Exception as exc:  # the database may be away; the loop must outlive it
            logger.exception("Config snapshot loop error")
            log_event(level="error", source="config_snapshot", message=f"Erro na captura diária de configurações: {exc}")
            await asyncio.sleep(60)
            continue
        await asyncio.sleep(max(60, interval_seconds - (time.monotonic() - started)))
