import asyncio
import logging
import re
from typing import Optional

from app.applog import log_event
from app.database import SessionLocal
from app.models import Switch, SwitchMetric

logger = logging.getLogger(__name__)

LOSS_RE = re.compile(r"(\d+(?:\.\d+)?)%\s*packet loss")
RTT_RE = re.compile(r"(?:round-trip|rtt)\s+min/avg/max/(?:stddev|mdev)\s*=\s*[\d.]+/([\d.]+)/")


async def ping_host(ip: str) -> tuple[Optional[float], float]:
    """Ping an IP with 3 packets and return (avg_latency_ms, packet_loss_pct)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ping", "-c", "3", "-W", "1", ip,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=6)
        out = stdout.decode("utf-8", errors="replace")

        loss_match = LOSS_RE.search(out)
        loss = float(loss_match.group(1)) if loss_match else (100.0 if proc.returncode != 0 else 0.0)

        rtt_match = RTT_RE.search(out)
        latency = float(rtt_match.group(1)) if rtt_match else None
        return latency, loss
    except Exception:
        return None, 100.0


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


def _store_ping_result(switch_id: int, latency: Optional[float], loss: float, reachable_via_tcp: bool) -> None:
    db = SessionLocal()
    try:
        db.add(
            SwitchMetric(
                switch_id=switch_id,
                latency_ms=latency,
                packet_loss_pct=loss,
                cpu_pct=None,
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


async def _ping_and_store(switch_id: int, ip: str, mgmt_port: int) -> None:
    latency, loss = await ping_host(ip)
    reachable_via_tcp = False
    if loss >= 100.0:
        # ICMP may be filtered even though the switch is fully reachable over
        # SSH/Telnet; confirm with a TCP connect before declaring it offline.
        reachable_via_tcp = await tcp_reachable(ip, mgmt_port)
    _store_ping_result(switch_id, latency, loss, reachable_via_tcp)


async def ping_monitor_loop(interval_seconds: int = 60) -> None:
    """Continuously ping all registered switches in parallel and store latency/loss metrics."""
    while True:
        try:
            db = SessionLocal()
            switches = db.query(Switch).all()
            db.close()

            await asyncio.gather(
                *(_ping_and_store(sw.id, sw.ip_address, sw.port) for sw in switches),
                return_exceptions=True,
            )
        except Exception as exc:
            logger.error("Ping monitor error: %s", exc)
            log_event(level="error", source="ping_monitor", message=f"Erro no monitor de ping: {exc}")

        await asyncio.sleep(interval_seconds)
