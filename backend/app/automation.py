"""Scheduled collection of every switch and daily removal of old data."""
import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, inspect, select, tuple_
from sqlalchemy.orm import Session

from app.ai.service import remove_old as remove_old_questions
from app.applog import log_event
from app.capacity.cloud import refresh_if_due
from app.capacity.days import run_days
from app.collectors.switch_collector import collect_switch_data
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.dependencies.days import run_dependencies
from app.detection.anomaly import run_detection
from app.detection.security import run_security
from app.flows.inventory import sync_interfaces
from app.flows.names import resolve_hosts
from app.flows.rollup import run_rollups
from app.inventory.assets import run_inventory
from app.ipam.sightings import run_sightings
from app.models import (
    AppLog,
    AutomationSettings,
    DependencyDay,
    FirewallLog,
    FlowRecord,
    FlowRollup,
    InterfaceDay,
    InterfaceTraffic,
    SflowExporterHour,
    Switch,
    PingSample,
    StpRootChange,
    SwitchMetric,
    SyslogMessage,
    MachineSample,
    WifiSample,
)
from app.notify.service import run_notifications
from app.servers import sync as servers
from app.wifi import sync as wifi

logger = logging.getLogger(__name__)

TICK_SECONDS = 10
MAX_PARALLEL_COLLECTIONS = 4
CLEANUP_INTERVAL = timedelta(days=1)
DELETE_BATCH = 10_000

ROLLUP_SECONDS = 60
INTERFACE_SYNC_SECONDS = 600
DNS_SECONDS = 60
CLOUD_SECONDS = 600
NOTIFY_SECONDS = 20
IPAM_SECONDS = 300

# Settings field with the number of days to keep (0 = forever) -> date columns,
# each with the filter that picks its rows. The first one is shown on screen.
RETENTION = {
    "metrics_retention_days": [(SwitchMetric.recorded_at, None), (PingSample.recorded_at, None), (StpRootChange.seen_at, None), (WifiSample.recorded_at, None), (MachineSample.recorded_at, None)],
    "syslog_retention_days": [(SyslogMessage.received_at, None)],
    "app_log_retention_days": [(AppLog.created_at, None)],
    "flow_retention_days": [(FlowRecord.bucket, None), (InterfaceTraffic.bucket, InterfaceTraffic.resolution == 60)],
    "firewall_retention_days": [(FirewallLog.bucket, None)],
    "dependency_retention_days": [(DependencyDay.day, None)],
    "flow_5m_retention_days": [
        (FlowRollup.bucket, FlowRollup.resolution == 300),
        (InterfaceTraffic.bucket, InterfaceTraffic.resolution == 300),
    ],
    "flow_1h_retention_days": [
        (FlowRollup.bucket, FlowRollup.resolution == 3600),
        (InterfaceTraffic.bucket, InterfaceTraffic.resolution == 3600),
        (SflowExporterHour.hour, None),
        (InterfaceDay.day, None),
    ],
}

# Progress of the running collection; None when idle. The API runs in one process.
progress: dict | None = None


def get_settings(db: Session) -> AutomationSettings:
    row = db.get(AutomationSettings, 1)
    if row is None:
        row = AutomationSettings(id=1)
        db.add(row)
        db.commit()
    return row


def next_collection_at(row: AutomationSettings) -> datetime | None:
    if not row.collect_enabled:
        return None
    if row.last_collect_at is None:
        return datetime.utcnow()
    return row.last_collect_at + timedelta(minutes=row.collect_interval_minutes)


def _collect_one(switch_id: int) -> bool:
    db = SessionLocal()
    try:
        sw = db.get(Switch, switch_id)
        if sw is None:
            return True
        collect_switch_data(sw, db)
        return True
    except Exception as exc:  # already written to the app log by the collector
        logger.warning("Scheduled collection failed for switch %s: %s", switch_id, exc)
        return False
    finally:
        db.close()


async def _run_collection() -> None:
    global progress
    db = SessionLocal()
    try:
        switches = [s for s in db.query(Switch).all() if not is_demo_address(s.ip_address)]
        # A switch that is down would only cost a timeout and an error log per run.
        ids = [s.id for s in switches if s.status != "offline"]
        skipped = len(switches) - len(ids)
        row = get_settings(db)
        row.collect_requested = False
        row.last_collect_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()

    progress = {"done": 0, "total": len(ids)}
    semaphore = asyncio.Semaphore(MAX_PARALLEL_COLLECTIONS)

    async def collect(switch_id: int) -> bool:
        async with semaphore:
            ok = await asyncio.to_thread(_collect_one, switch_id)
            progress["done"] += 1
            return ok

    try:
        results = await asyncio.gather(*(collect(i) for i in ids))
    finally:
        progress = None

    db = SessionLocal()
    try:
        row = get_settings(db)
        row.last_collect_ok = sum(results)
        row.last_collect_failed = len(results) - sum(results)
        row.last_collect_skipped = skipped
        db.commit()
    finally:
        db.close()


def run_cleanup() -> int:
    """Delete rows past their retention, in batches to keep transactions short."""
    db = SessionLocal()
    try:
        row = get_settings(db)
        limits = {field: getattr(row, field) for field in RETENTION}
        removed = 0
        for field, column, condition in [(f, *target) for f, targets in RETENTION.items() for target in targets]:
            if limits[field] == 0:
                continue
            model = column.class_
            key = tuple(inspect(model).primary_key)
            cutoff = datetime.utcnow() - timedelta(days=limits[field])
            old = column < cutoff if condition is None else and_(column < cutoff, condition)
            while True:
                batch = select(*key).where(old).limit(DELETE_BATCH)
                count = db.execute(
                    delete(model).where(tuple_(*key).in_(batch)).execution_options(synchronize_session=False)
                ).rowcount
                db.commit()
                removed += count
                if count < DELETE_BATCH:
                    break
        removed += remove_old_questions(db)
        row = get_settings(db)
        row.last_cleanup_at = datetime.utcnow()
        row.last_cleanup_removed = removed
        db.commit()
    finally:
        db.close()
    if removed:
        log_event(level="info", source="cleanup", message=f"Limpeza automática removeu {removed} registros antigos.")
    return removed


def _due() -> tuple[bool, bool]:
    db = SessionLocal()
    try:
        row = get_settings(db)
        now = datetime.utcnow()
        next_at = next_collection_at(row)
        collect = row.collect_requested or (next_at is not None and next_at <= now)
        cleanup = row.last_cleanup_at is None or row.last_cleanup_at + CLEANUP_INTERVAL <= now
        return collect, cleanup
    finally:
        db.close()


async def _repeat(name: str, step) -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            await step()
        except Exception as exc:
            logger.exception("%s error", name)
            log_event(level="error", source=name, message=f"Erro na automação: {exc}")
            await asyncio.sleep(60)


async def collection_loop() -> None:
    async def step():
        if _due()[0]:
            await _run_collection()

    await _repeat("scheduled_collection", step)


async def cleanup_loop() -> None:
    async def step():
        if _due()[1]:
            await asyncio.to_thread(run_cleanup)

    await _repeat("cleanup", step)


async def rollup_loop() -> None:
    async def step():
        await asyncio.to_thread(run_rollups)
        await asyncio.to_thread(run_days)
        await asyncio.to_thread(run_detection)
        await asyncio.to_thread(run_security)
        await asyncio.to_thread(run_dependencies)
        await asyncio.sleep(ROLLUP_SECONDS)

    await _repeat("flow_rollup", step)


def _sync_interfaces() -> None:
    db = SessionLocal()
    try:
        sync_interfaces(db)
    finally:
        db.close()


async def interface_sync_loop() -> None:
    async def step():
        await asyncio.to_thread(_sync_interfaces)
        await asyncio.sleep(INTERFACE_SYNC_SECONDS)

    await _repeat("sflow_interfaces", step)


async def cloud_ranges_loop() -> None:
    async def step():
        await asyncio.to_thread(refresh_if_due)
        await asyncio.sleep(CLOUD_SECONDS)

    await _repeat("cloud_ranges", step)


async def notify_loop() -> None:
    async def step():
        await asyncio.to_thread(run_notifications)
        await asyncio.sleep(NOTIFY_SECONDS)

    await _repeat("notifications", step)


async def wifi_loop() -> None:
    await _repeat("wifi", wifi.step)


async def servers_loop() -> None:
    await _repeat("servers", servers.step)


async def ipam_loop() -> None:
    async def step():
        await asyncio.to_thread(run_sightings)
        await asyncio.to_thread(run_inventory)
        await asyncio.sleep(IPAM_SECONDS)

    await _repeat("ipam", step)


async def dns_loop() -> None:
    async def step():
        await asyncio.to_thread(resolve_hosts)
        await asyncio.sleep(DNS_SECONDS)

    await _repeat("reverse_dns", step)
