import asyncio
import logging
import re
import socket
import threading
import time
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import insert

from app.applog import log_event
from app.database import SessionLocal
from app.firewall.collector import FLUSH_SECONDS, collector as firewalls
from app.models import Switch, SyslogMessage
from app.syslog.correlate import match_switch_by_hostname
from app.syslog.parser import parse_syslog_line

logger = logging.getLogger(__name__)

WRITE_SECONDS = 1
MAX_PENDING = 100_000  # messages kept while the database is away
MAX_MESSAGE_BYTES = 65536
RECEIVE_BUFFER_BYTES = 4 * 1024 * 1024
_COUNTED = re.compile(rb"([1-9]\d{0,4}) (?=<\d{1,3}>)")


# One notice per (switch, source IP) per hour; a chatty switch would otherwise
# write an app log entry for every single message.
_NOTICE_INTERVAL_SECONDS = 3600
_last_notice: dict[tuple[int, str], float] = {}


def _should_notify(switch_id: int, source_ip: str) -> bool:
    now = time.monotonic()
    key = (switch_id, source_ip)
    last = _last_notice.get(key)
    if last is not None and now - last < _NOTICE_INTERVAL_SECONDS:
        return False
    _last_notice[key] = now
    return True


class SyslogWriter:
    """Keeps what arrives in memory and writes in batches from another thread.
    One transaction per message would hold the receiver, and during a burst
    the system would throw away what it could not deliver."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._rows: list[dict[str, Any]] = []
        self._lost = 0

    def add(self, raw: str, source_ip: str, source_type: str) -> None:
        raw = raw.replace("\x00", "")
        if not raw.strip() or firewalls.handle(raw, source_ip):
            return
        row = {**parse_syslog_line(raw, source_ip=source_ip), "source_type": source_type, "received_at": datetime.utcnow()}
        with self._guard:
            if len(self._rows) >= MAX_PENDING:
                self._lost += 1
            else:
                self._rows.append(row)

    def flush(self) -> int:
        with self._guard:
            rows, lost = self._rows, self._lost
            self._rows, self._lost = [], 0
        if not rows and not lost:
            return 0
        notices = {}
        db = SessionLocal()
        try:
            switches = db.query(Switch).all()
            by_ip = {sw.ip_address: sw for sw in switches}
            for row in rows:
                sw = by_ip.get(row["source_ip"])
                if sw is None and (sw := match_switch_by_hostname(switches, row["raw_message"])):
                    notices[(sw.id, row["source_ip"])] = (sw.name, sw.ip_address)
                row["switch_id"] = sw.id if sw else None
            if rows:
                db.execute(insert(SyslogMessage), rows)
            db.commit()
        except Exception:
            db.rollback()
            with self._guard:  # for the next attempt, as many as fit
                kept = rows[: max(0, MAX_PENDING - len(self._rows))]
                self._rows = kept + self._rows
                self._lost += lost + len(rows) - len(kept)
            raise
        finally:
            db.close()
        if lost:
            log_event(level="warning", source="syslog", message=f"{lost} mensagens de syslog descartadas: chegaram mais do que o servidor conseguiu gravar.")
        for (switch_id, source_ip), (name, address) in notices.items():
            if _should_notify(switch_id, source_ip):
                log_event(
                    level="info",
                    source="syslog_correlation",
                    switch_id=switch_id,
                    message=(
                        f"Mensagem de {name} associada pelo hostname/nome, pois chegou do IP {source_ip}, "
                        f"diferente do IP cadastrado ({address}). Verifique se há outra interface de "
                        f"gerência, VRF ou relay de syslog."
                    ),
                )
        return len(rows)


writer = SyslogWriter()


class SyslogUDPProtocol(asyncio.DatagramProtocol):
    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        writer.add(data.decode("utf-8", errors="replace"), addr[0], "udp")


def split_messages(buffer: bytes) -> tuple[list[bytes], bytes]:
    """Messages complete in the buffer, and the rest. Over TCP they come one
    per line or with their size in front ("52 <189>..."), RFC 6587."""
    out = []
    while buffer:
        if counted := _COUNTED.match(buffer):
            start, size = counted.end(1) + 1, int(counted.group(1))
            if len(buffer) < start + size:
                break
            out.append(buffer[start : start + size])
            buffer = buffer[start + size :].lstrip(b"\r\n")
            continue
        line, found, rest = buffer.partition(b"\n")
        if not found:
            break
        out.append(line)
        buffer = rest
    if len(buffer) > MAX_MESSAGE_BYTES:  # no end in sight
        out.append(buffer)
        buffer = b""
    return out, buffer


async def handle_tcp_client(reader: asyncio.StreamReader, writer_: asyncio.StreamWriter) -> None:
    peer = writer_.get_extra_info("peername")
    source_ip = peer[0] if peer else "0.0.0.0"
    buffer = b""
    try:
        while data := await reader.read(65536):
            messages, buffer = split_messages(buffer + data)
            for message in messages:
                writer.add(message.decode("utf-8", errors="replace"), source_ip, "tcp")
    except OSError:  # the switch dropped the connection
        pass
    finally:
        writer.add(buffer.decode("utf-8", errors="replace"), source_ip, "tcp")
        writer_.close()


async def syslog_flush_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(writer.flush)
        except Exception as exc:
            logger.error("Failed to save syslog; keeping it for the next attempt: %s", exc)
            await asyncio.sleep(5)
        await asyncio.sleep(WRITE_SECONDS)


async def firewall_flush_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(firewalls.flush)
        except Exception as exc:
            logger.error("Failed to save firewall logs: %s", exc)
        await asyncio.sleep(FLUSH_SECONDS)


_tasks: set[asyncio.Task] = set()  # the loop keeps only weak references


async def start_syslog_servers(udp_port: int, tcp_port: int) -> tuple[Optional[asyncio.DatagramTransport], Optional[asyncio.AbstractServer]]:
    loop = asyncio.get_running_loop()
    udp_transport: Optional[asyncio.DatagramTransport] = None
    tcp_server: Optional[asyncio.AbstractServer] = None
    _tasks.update(loop.create_task(step()) for step in (firewall_flush_loop, syslog_flush_loop))

    try:
        udp_transport, _ = await loop.create_datagram_endpoint(
            lambda: SyslogUDPProtocol(),
            local_addr=("0.0.0.0", udp_port),
        )
        try:
            udp_transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER_BYTES)
        except OSError:
            pass
        logger.info("Syslog UDP server listening on 0.0.0.0:%d", udp_port)
    except OSError as exc:
        logger.warning("Could not bind Syslog UDP port %d: %s", udp_port, exc)

    try:
        tcp_server = await asyncio.start_server(handle_tcp_client, "0.0.0.0", tcp_port)
        logger.info("Syslog TCP server listening on 0.0.0.0:%d", tcp_port)
    except OSError as exc:
        logger.warning("Could not bind Syslog TCP port %d: %s", tcp_port, exc)

    return udp_transport, tcp_server
