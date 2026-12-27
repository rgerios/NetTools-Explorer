import asyncio
import logging
import signal

from app.config import settings
from app.firewall.collector import collector as firewalls
from app.schema import prepare_database
from app.syslog.server import start_syslog_servers, writer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("syslog_runner")


async def main() -> None:
    prepare_database()
    udp_transport, tcp_server = await start_syslog_servers(
        settings.syslog_udp_port, settings.syslog_tcp_port
    )
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    logger.info(
        "Syslog collector container running (UDP:%d, TCP:%d)",
        settings.syslog_udp_port,
        settings.syslog_tcp_port,
    )
    await stop_event.wait()

    if udp_transport:
        udp_transport.close()
    if tcp_server:
        tcp_server.close()
    for flush in (writer.flush, firewalls.flush):
        try:
            flush()
        except Exception:
            logger.exception("Failed to save what was pending")


if __name__ == "__main__":
    asyncio.run(main())
