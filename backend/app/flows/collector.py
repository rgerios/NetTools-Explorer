"""Receives sFlow datagrams and stores per-minute aggregates."""

import asyncio
import logging
import socket
import time
from collections import defaultdict
from datetime import datetime

from app.database import SessionLocal
from app.flows.sflow import FlowSample, parse_datagram
from app.models import FlowRecord, Switch

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 60
SWITCH_CACHE_SECONDS = 300
# Reload sooner when an exporter is not a known switch (it may be new).
UNKNOWN_AGENT_RELOAD_SECONDS = 30
RECEIVE_BUFFER_BYTES = 4 * 1024 * 1024
# Unique keys per minute before the rest is folded into one row per exporter,
# so a scan or a spoofing flood cannot exhaust memory.
MAX_KEYS_PER_MINUTE = 50_000
# Minutes kept in memory while the database is unreachable.
MAX_PENDING_MINUTES = 30
OTHER = "outros"


def service_port(sample: FlowSample) -> int | None:
    """The side of the conversation that is the service: the lower port."""
    if sample.src_port is None or sample.dst_port is None:
        return None
    return min(sample.src_port, sample.dst_port)


class FlowAggregator:
    def __init__(self) -> None:
        self.minutes: dict[int, dict[tuple, list[int]]] = defaultdict(dict)
        self.switch_by_ip: dict[str, int] = {}
        self.switches_loaded_at = 0.0
        self.received = self.malformed = 0

    def add(self, sample: FlowSample, now: float) -> None:
        minute = int(now // 60 * 60)
        bucket = self.minutes[minute]
        key = (
            sample.agent_ip,
            sample.src_ip or OTHER,
            sample.dst_ip or OTHER,
            sample.protocol,
            service_port(sample),
            sample.vlan,
            sample.src_mac,
            sample.dst_mac,
            sample.input_if,
        )
        if key not in bucket and len(bucket) >= MAX_KEYS_PER_MINUTE:
            key = (sample.agent_ip, OTHER, OTHER, None, None, None, None, None, None)
        totals = bucket.setdefault(key, [0, 0, 0, 0])
        totals[0] += sample.frame_length * sample.sampling_rate
        totals[1] += sample.sampling_rate
        totals[2] += 1
        totals[3] = max(totals[3], sample.sampling_rate)

    def receive(self, data: bytes, source_ip: str) -> None:
        try:
            samples = parse_datagram(data)
        except ValueError:
            self.malformed += 1
            return
        now = time.time()
        for s in samples:
            if s.agent_ip in ("0.0.0.0", "::"):
                s.agent_ip = source_ip
            self.add(s, now)
        self.received += len(samples)

    def _switch_ids(self, db, agents: set[str]) -> dict[str, int]:
        age = time.monotonic() - self.switches_loaded_at
        unknown = any(a not in self.switch_by_ip for a in agents)
        if age > SWITCH_CACHE_SECONDS or (unknown and age > UNKNOWN_AGENT_RELOAD_SECONDS):
            self.switch_by_ip = {ip: sid for sid, ip in db.query(Switch.id, Switch.ip_address)}
            self.switches_loaded_at = time.monotonic()
        return self.switch_by_ip

    def flush(self, everything: bool = False) -> int:
        current = int(time.time() // 60 * 60)
        ready = [m for m in self.minutes if everything or m < current]
        if not ready:
            return 0
        db = SessionLocal()
        try:
            switch_ids = self._switch_ids(db, {key[0] for m in ready for key in self.minutes[m]})
            rows = []
            for minute in ready:
                stamp = datetime.utcfromtimestamp(minute)
                for (agent, src, dst, proto, port, vlan, smac, dmac, in_if), (b, p, n, rate) in self.minutes[minute].items():
                    rows.append(
                        {
                            "bucket": stamp,
                            "switch_id": switch_ids.get(agent),
                            "agent_ip": agent,
                            "src_ip": src,
                            "dst_ip": dst,
                            "protocol": proto,
                            "service_port": port,
                            "vlan": vlan,
                            "src_mac": smac,
                            "dst_mac": dmac,
                            "input_if": in_if,
                            "bytes": b,
                            "packets": p,
                            "samples": n,
                            "sampling_rate": rate,
                        }
                    )
            db.bulk_insert_mappings(FlowRecord, rows)
            db.commit()
        finally:
            db.close()
        for minute in ready:
            del self.minutes[minute]
        return len(rows)

    def drop_backlog(self) -> None:
        for minute in sorted(self.minutes)[:-MAX_PENDING_MINUTES]:
            del self.minutes[minute]


class _Protocol(asyncio.DatagramProtocol):
    def __init__(self, aggregator: FlowAggregator):
        self.aggregator = aggregator

    def datagram_received(self, data: bytes, addr) -> None:
        self.aggregator.receive(data, addr[0])


async def run_flow_collector(port: int, stop: asyncio.Event) -> None:
    aggregator = FlowAggregator()
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(lambda: _Protocol(aggregator), local_addr=("0.0.0.0", port))
    sock = transport.get_extra_info("socket")
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER_BYTES)
    except OSError:
        pass
    logger.info("sFlow collector listening on UDP %d", port)
    try:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), FLUSH_SECONDS)
            except asyncio.TimeoutError:
                pass
            try:
                stored = await asyncio.to_thread(aggregator.flush, stop.is_set())
                if stored or aggregator.malformed:
                    logger.info("flows: %d samples, %d rows stored, %d malformed datagrams", aggregator.received, stored, aggregator.malformed)
                aggregator.received = aggregator.malformed = 0
            except Exception:
                logger.exception("Failed to store flows; keeping them for the next attempt")
                aggregator.drop_backlog()
    finally:
        transport.close()
