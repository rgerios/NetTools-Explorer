import asyncio
import logging
import re
from typing import Optional

from app.applog import log_event
from app.database import SessionLocal
from app.models import Switch, SyslogMessage
from app.syslog.parser import parse_syslog_line

logger = logging.getLogger(__name__)


def _match_switch_by_hostname(db, raw: str) -> Optional[Switch]:
    """Fallback correlation when the sending IP doesn't match any registered
    switch's management IP — common when a device logs from a different
    interface/VRF than the one used to manage it, or sits behind a relay/NAT.
    Looks for the switch's own name (operators generally name it after the
    device's real hostname) or its collected hostname as a whole word
    anywhere in the raw line, which is where most vendors place it."""
    for sw in db.query(Switch).all():
        candidates = [sw.name] + ([sw.hostname] if sw.hostname else [])
        for candidate in candidates:
            if candidate and re.search(rf"\b{re.escape(candidate)}\b", raw, re.IGNORECASE):
                return sw
    return None


def _save_syslog(raw: str, source_ip: str, source_type: str) -> None:
    # Some devices pad or terminate messages with NUL bytes, which Postgres
    # text columns reject outright ("a string literal cannot contain NUL
    # (0x00) characters"); strip them rather than losing the message.
    raw = raw.replace("\x00", "")
    parsed = parse_syslog_line(raw, source_ip=source_ip)
    db = SessionLocal()
    try:
        sw = db.query(Switch).filter(Switch.ip_address == source_ip).first()
        matched_by_hostname = False
        if not sw:
            sw = _match_switch_by_hostname(db, raw)
            matched_by_hostname = sw is not None
        msg = SyslogMessage(
            switch_id=sw.id if sw else None,
            source_type=source_type,
            **parsed,
        )
        db.add(msg)
        db.commit()
        if matched_by_hostname:
            log_event(
                level="info",
                source="syslog_correlation",
                switch_id=sw.id,
                message=(
                    f"Mensagem de {sw.name} associada pelo hostname/nome, pois chegou do IP {source_ip}, "
                    f"diferente do IP cadastrado ({sw.ip_address}). Verifique se há outra interface de "
                    f"gerência, VRF ou relay de syslog."
                ),
            )
    except Exception as exc:
        logger.error("Failed to save syslog: %s", exc)
    finally:
        db.close()


class SyslogUDPProtocol(asyncio.DatagramProtocol):
    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        raw = data.decode("utf-8", errors="replace")
        _save_syslog(raw, addr[0], "udp")


async def handle_tcp_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    source_ip = peer[0] if peer else "0.0.0.0"
    try:
        while True:
            line = await reader.readline()
            if not line:
                break
            raw = line.decode("utf-8", errors="replace")
            if raw.strip():
                _save_syslog(raw, source_ip, "tcp")
    finally:
        writer.close()
        await writer.wait_closed()


async def start_syslog_servers(udp_port: int, tcp_port: int) -> tuple[Optional[asyncio.DatagramTransport], Optional[asyncio.AbstractServer]]:
    loop = asyncio.get_running_loop()
    udp_transport: Optional[asyncio.DatagramTransport] = None
    tcp_server: Optional[asyncio.AbstractServer] = None

    try:
        udp_transport, _ = await loop.create_datagram_endpoint(
            lambda: SyslogUDPProtocol(),
            local_addr=("0.0.0.0", udp_port),
        )
        logger.info("Syslog UDP server listening on 0.0.0.0:%d", udp_port)
    except OSError as exc:
        logger.warning("Could not bind Syslog UDP port %d: %s", udp_port, exc)

    try:
        tcp_server = await asyncio.start_server(handle_tcp_client, "0.0.0.0", tcp_port)
        logger.info("Syslog TCP server listening on 0.0.0.0:%d", tcp_port)
    except OSError as exc:
        logger.warning("Could not bind Syslog TCP port %d: %s", tcp_port, exc)

    return udp_transport, tcp_server
