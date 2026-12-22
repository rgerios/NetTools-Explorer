import asyncio
import logging
import re
import shutil
from datetime import datetime
from typing import Optional

from app.applog import log_event
from app.collectors.switch_collector import fetch_resource_usage
from app.database import SessionLocal
from app.demo_data import is_demo_address
from app.models import PingSample, PingTarget, Switch, SwitchMetric

logger = logging.getLogger(__name__)

LOSS_RE = re.compile(r"(\d+(?:\.\d+)?)%\s*packet loss")
RTT_RE = re.compile(r"(?:round-trip|rtt)\s+min/avg/max/(?:stddev|mdev)\s*=\s*[\d.]+/([\d.]+)/[\d.]+/([\d.]+)")
PACKETS = 5
MAX_PARALLEL = 60


class PingMissing(Exception):
    """This machine has no ping command, so nothing was measured."""


async def ping_host(ip: str) -> tuple[Optional[float], Optional[float], float]:
    """Ping an address and return (avg_latency_ms, jitter_ms, packet_loss_pct)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ping", "-n", "-c", str(PACKETS), "-i", "0.2", "-W", "1", ip,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise PingMissing from exc
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return None, None, 100.0
    return parse_ping(stdout.decode("utf-8", errors="replace"))


def parse_ping(out: str) -> tuple[Optional[float], Optional[float], float]:
    loss = LOSS_RE.search(out)
    rtt = RTT_RE.search(out)
    if not loss:
        return None, None, 100.0
    return (float(rtt.group(1)), float(rtt.group(2)), float(loss.group(1))) if rtt else (None, None, float(loss.group(1)))


async def tcp_reachable(ip: str, port: int, timeout: float = 3.0) -> bool:
    """Check reachability via TCP connect to the device's management port.

    Many switches and firewalls block/disable ICMP echo on their management
    interface while SSH/Telnet remains fully reachable; this fallback avoids
    flagging such devices as offline just because ICMP is filtered."""
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _fetch_cpu(switch_id: int) -> Optional[float]:
    db = SessionLocal()
    try:
        sw = db.query(Switch).filter(Switch.id == switch_id).first()
        if not sw:
            return None
        usage = fetch_resource_usage(sw)
        return usage.get("cpu_pct") if usage else None
    except Exception:
        return None
    finally:
        db.close()


def _store_ping_result(
    switch_id: int, latency: Optional[float], jitter: Optional[float], loss: float, reachable_via_tcp: bool, cpu_pct: Optional[float]
) -> None:
    db = SessionLocal()
    try:
        db.add(
            SwitchMetric(
                switch_id=switch_id,
                latency_ms=latency,
                jitter_ms=jitter,
                packet_loss_pct=loss,
                reachable=loss < 100.0 or reachable_via_tcp,
                cpu_pct=cpu_pct,
            )
        )
        sw_row = db.query(Switch).filter(Switch.id == switch_id).first()
        if sw_row:
            new_status = "online" if (loss < 100.0 or reachable_via_tcp) else "offline"
            if sw_row.status != new_status:
                if new_status == "offline":
                    log_event(
                        level="error",
                        source="ping_monitor",
                        switch_id=switch_id,
                        message=f"{sw_row.name} ({sw_row.ip_address}) parou de responder ao ping (100% de perda de pacotes).",
                    )
                elif sw_row.status == "offline":
                    log_event(
                        level="info",
                        source="ping_monitor",
                        switch_id=switch_id,
                        message=f"{sw_row.name} ({sw_row.ip_address}) voltou a responder ao ping.",
                    )
            sw_row.status = new_status
        db.commit()
    finally:
        db.close()


async def _ping_and_store(switch_id: int, ip: str, mgmt_port: int, fetch_cpu: bool) -> None:
    try:
        async with _parallel:
            latency, jitter, loss = await ping_host(ip)
    except PingMissing:
        latency, jitter, loss = None, None, 100.0
    reachable_via_tcp = False
    if loss >= 100.0:
        # ICMP may be filtered even though the switch is fully reachable over
        # SSH/Telnet; confirm with a TCP connect before declaring it offline.
        reachable_via_tcp = await tcp_reachable(ip, mgmt_port)
    cpu_pct = await asyncio.to_thread(_fetch_cpu, switch_id) if fetch_cpu else None
    await asyncio.to_thread(_store_ping_result, switch_id, latency, jitter, loss, reachable_via_tcp, cpu_pct)


def _store_sample(target_id: int, latency: Optional[float], jitter: Optional[float], loss: float) -> None:
    db = SessionLocal()
    try:
        if db.get(PingTarget, target_id):
            db.add(PingSample(target_id=target_id, recorded_at=datetime.utcnow(), latency_ms=latency, jitter_ms=jitter, packet_loss_pct=loss))
            db.commit()
    finally:
        db.close()


async def _ping_target(target_id: int, address: str) -> None:
    async with _parallel:
        result = await ping_host(address)
    await asyncio.to_thread(_store_sample, target_id, *result)


_parallel = asyncio.Semaphore(MAX_PARALLEL)
_cpu_sample_cycle = 0
CPU_SAMPLE_EVERY_N_CYCLES = 5  # with the default 60s interval, roughly every 5 minutes


async def ping_monitor_loop(interval_seconds: int = 60) -> None:
    """Continuously ping all registered switches and destinations in parallel and
    store latency/loss. CPU usage (where the vendor's command/parser is known) is
    sampled much less often, since it requires a live SSH/Telnet connection."""
    global _cpu_sample_cycle
    if shutil.which("ping") is None:
        log_event(level="error", source="ping_monitor", message="O comando ping não existe neste servidor: latência e perda não serão medidas. Reconstrua a imagem com ./deploy.sh restart.")
    while True:
        try:
            db = SessionLocal()
            try:
                switches = [(sw.id, sw.ip_address, sw.port) for sw in db.query(Switch) if not is_demo_address(sw.ip_address)]
                targets = [(t.id, t.address) for t in db.query(PingTarget).filter(PingTarget.enabled.is_(True)) if not is_demo_address(t.address)]
            finally:
                db.close()

            _cpu_sample_cycle += 1
            fetch_cpu = _cpu_sample_cycle % CPU_SAMPLE_EVERY_N_CYCLES == 0

            results = await asyncio.gather(
                *(_ping_and_store(*sw, fetch_cpu) for sw in switches),
                *(_ping_target(*t) for t in targets),
                return_exceptions=True,
            )
            failed = [r for r in results if isinstance(r, Exception) and not isinstance(r, PingMissing)]
            if failed:
                log_event(level="error", source="ping_monitor", message=f"{len(failed)} medições de ping falharam: {failed[0]}")
        except Exception as exc:
            logger.error("Ping monitor error: %s", exc)
            log_event(level="error", source="ping_monitor", message=f"Erro no monitor de ping: {exc}")

        await asyncio.sleep(interval_seconds)
