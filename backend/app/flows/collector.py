"""Receives sFlow datagrams and stores per-minute aggregates."""

import asyncio
import logging
import socket
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert

from app.database import SessionLocal
from app.flows.exporters import switches_by_agent
from app.flows.sflow import CounterSample, Datagram, FlowSample, parse_datagram
from app.flows.tracking import SequenceTracker, counter_delta
from app.models import FlowRecord, InterfaceTraffic, RollupState, SflowExporter, SflowExporterHour, SflowInterface

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 60
RECEIVE_BUFFER_BYTES = 4 * 1024 * 1024
# Unique keys per minute before the rest is folded into one row per exporter,
# so a scan or a spoofing flood cannot exhaust memory.
MAX_KEYS_PER_MINUTE = 50_000
# Minutes kept in memory while the database is unreachable.
MAX_PENDING_MINUTES = 30
# Unknown senders listed for approval; beyond this they are ignored.
MAX_UNKNOWN_EXPORTERS = 200
# An interface without ingress samples for this long is not sampling ingress.
INGRESS_ACTIVE = timedelta(hours=1)
# Readings further apart than this say nothing about any given minute.
MAX_COUNTER_GAP_SECONDS = 900
OTHER = "outros"
SYN, ACK = 0x02, 0x10


def service_port(sample: FlowSample) -> int | None:
    """The side of the conversation that is the service: the lower port."""
    if sample.src_port is None or sample.dst_port is None:
        return None
    return min(sample.src_port, sample.dst_port)


@dataclass
class ExporterMinute:
    source_ip: str
    last_seen: float
    datagrams: int = 0
    lost: int = 0
    flow_samples: int = 0
    counter_samples: int = 0
    agent_drops: int = 0
    restarts: int = 0
    sampling_rate: int = 0


@dataclass
class InterfaceMinute:
    counters: Optional[CounterSample] = None
    traffic: dict = field(default_factory=lambda: defaultdict(float))


@dataclass
class Minute:
    # key -> [bytes, packets, samples, rate, tcp flags, syn packets, to service]
    flows: dict[tuple, list[int]] = field(default_factory=dict)
    exporters: dict[str, ExporterMinute] = field(default_factory=dict)
    interfaces: dict[tuple[str, int], InterfaceMinute] = field(default_factory=lambda: defaultdict(InterfaceMinute))


@dataclass
class Directory:
    """What the database knows about exporters, reloaded at every flush."""

    switch_by_ip: dict[str, int] = field(default_factory=dict)
    authorized: dict[str, Optional[bool]] = field(default_factory=dict)
    interface_ids: dict[tuple[str, int], int] = field(default_factory=dict)
    internal: set[tuple[str, int]] = field(default_factory=set)
    ingress: dict[tuple[str, int], datetime] = field(default_factory=dict)

    @classmethod
    def load(cls, db) -> "Directory":
        d = cls(
            switch_by_ip={ip: s.id for ip, s in switches_by_agent(db).items()},
            authorized=dict(db.query(SflowExporter.agent_ip, SflowExporter.authorized).all()),
        )
        for i in db.query(SflowInterface):
            key = (i.agent_ip, i.if_index)
            d.interface_ids[key] = i.id
            if i.role == "internal":
                d.internal.add(key)
            if i.last_ingress_at:
                d.ingress[key] = i.last_ingress_at
        return d

    def accepts(self, agent: str) -> bool:
        manual = self.authorized.get(agent)
        return agent in self.switch_by_ip if manual is None else manual


class FlowAggregator:
    def __init__(self) -> None:
        self.minutes: dict[int, Minute] = defaultdict(Minute)
        self.directory = Directory()
        self.ingress_seen: dict[tuple[str, int], float] = {}
        self.sequences: dict[tuple[str, int], SequenceTracker] = defaultdict(SequenceTracker)
        self.uptimes: dict[tuple[str, int], int] = {}
        self.readings: dict[tuple[str, int], tuple[int, CounterSample]] = {}
        # Ingress estimate since the last counter reading: [bytes, samples].
        self.since_reading: dict[tuple[str, int], list[int]] = defaultdict(lambda: [0, 0])
        self.sample_drops: dict[tuple[str, int], int] = {}
        self.received = self.malformed = self.refused = 0

    def load(self) -> None:
        db = SessionLocal()
        try:
            self.directory = Directory.load(db)
        finally:
            db.close()

    def _samples_ingress(self, key: tuple[str, int], now: float) -> bool:
        limit = INGRESS_ACTIVE.total_seconds()
        if now - self.ingress_seen.get(key, 0) < limit:
            return True
        stored = self.directory.ingress.get(key)
        return stored is not None and datetime.utcfromtimestamp(now) - stored < INGRESS_ACTIVE

    def add(self, sample: FlowSample, now: float) -> None:
        minute = self.minutes[int(now // 60 * 60)]
        agent, source, came_in = sample.agent_ip, sample.source_if, sample.input_if
        size = sample.frame_length * sample.sampling_rate
        egress = source is not None and source == sample.output_if and source != came_in

        if source is not None and (egress or source == came_in):
            direction = "out" if egress else "in"
            traffic = minute.interfaces[(agent, source)].traffic
            traffic[f"est_{direction}_bytes"] += size
            traffic[f"{direction}_samples"] += 1
            if not egress:
                self.ingress_seen[(agent, source)] = now
                pending = self.since_reading[(agent, source)]
                pending[0] += size
                pending[1] += 1

        # Count each packet once, where it enters the monitored network: not at
        # links between two exporters, nor on the way out when the way in is
        # sampled too.
        way_in = (agent, came_in)
        counted_switch = not (egress and came_in is not None and self._samples_ingress(way_in, now))
        counted = counted_switch and way_in not in self.directory.internal

        key = (
            agent,
            sample.src_ip or OTHER,
            sample.dst_ip or OTHER,
            sample.protocol,
            service_port(sample),
            sample.vlan,
            sample.src_mac,
            sample.dst_mac,
            came_in,
            sample.output_if,
            counted,
            counted_switch,
        )
        if key not in minute.flows and len(minute.flows) >= MAX_KEYS_PER_MINUTE:
            key = (agent, OTHER, OTHER, *[None] * 7, counted, counted_switch)
        totals = minute.flows.setdefault(key, [0, 0, 0, 0, 0, 0, 0])
        totals[0] += size
        totals[1] += sample.sampling_rate
        totals[2] += 1
        totals[3] = max(totals[3], sample.sampling_rate)
        totals[4] |= sample.tcp_flags
        if sample.tcp_flags & (SYN | ACK) == SYN:
            totals[5] += sample.sampling_rate
        if sample.dst_port is not None and sample.dst_port == service_port(sample):
            totals[6] = 1

    def _add_counters(self, agent: str, uptime_ms: int, reading: CounterSample, now: float) -> None:
        key = (agent, reading.if_index)
        interface = self.minutes[int(now // 60 * 60)].interfaces[key]
        previous = self.readings.get(key)
        if reading.in_octets is None:  # only named the port
            if reading.name:
                interface.counters = interface.counters or reading
                interface.counters.name = reading.name
            return
        if interface.counters and not reading.name:
            reading.name = interface.counters.name
        interface.counters = reading
        if previous and uptime_ms <= previous[0]:  # repeated or late
            return
        estimated, samples = self.since_reading.pop(key, (0, 0))
        if previous:
            before_ms, before = previous
            seconds = (uptime_ms - before_ms) / 1000
            delta = counter_delta(before, reading, seconds) if seconds <= MAX_COUNTER_GAP_SECONDS else None
            if delta:
                t = interface.traffic
                t["counter_seconds"] += delta.seconds
                for name in ("in_bytes", "out_bytes", "in_packets", "out_packets", "errors", "discards"):
                    t[name] += getattr(delta, name)
                t["check_bytes"] += estimated
                t["check_samples"] += samples
                t["max_in_bps"] = max(t["max_in_bps"], delta.in_bytes * 8 / delta.seconds)
                t["max_out_bps"] = max(t["max_out_bps"], delta.out_bytes * 8 / delta.seconds)
        self.readings[key] = (uptime_ms, reading)

    def _track(self, stats: ExporterMinute, datagram: Datagram) -> None:
        agent = datagram.agent_ip
        stream = (agent, datagram.sub_agent)
        before = self.uptimes.get(stream)
        # A late datagram is a few seconds behind; a restart starts from zero.
        if before is not None and datagram.uptime_ms + 60_000 < before:
            stats.restarts += 1
            self.sequences.pop(stream, None)
            for store in (self.readings, self.sample_drops):
                for key in [k for k in store if k[0] == agent]:
                    del store[key]
            before = None
        self.uptimes[stream] = max(before or 0, datagram.uptime_ms)
        stats.lost += self.sequences[stream].update(datagram.sequence)

    def receive(self, data: bytes, source_ip: str, now: Optional[float] = None) -> None:
        try:
            datagram = parse_datagram(data)
        except ValueError:
            self.malformed += 1
            return
        now = now or time.time()
        if datagram.agent_ip in ("0.0.0.0", "::"):
            datagram.agent_ip = source_ip
        agent = datagram.agent_ip
        minute = self.minutes[int(now // 60 * 60)]
        accepted = self.directory.accepts(agent)
        stats = minute.exporters.get(agent)
        if stats is None:
            if not accepted:
                known = agent in self.directory.authorized
                if not known and len(self.directory.authorized) + len(minute.exporters) >= MAX_UNKNOWN_EXPORTERS + len(self.directory.switch_by_ip):
                    self.refused += 1
                    return
            stats = minute.exporters[agent] = ExporterMinute(source_ip=source_ip, last_seen=now)
        stats.last_seen = now
        stats.source_ip = source_ip
        stats.datagrams += 1
        if not accepted:
            self.refused += 1
            return

        self._track(stats, datagram)
        for sample in datagram.flows:
            sample.agent_ip = agent
            stats.flow_samples += 1
            stats.sampling_rate = max(stats.sampling_rate, sample.sampling_rate)
            if sample.source_if is not None:
                drops = self.sample_drops.get((agent, sample.source_if))
                if drops is not None and sample.drops > drops:
                    stats.agent_drops += sample.drops - drops
                self.sample_drops[(agent, sample.source_if)] = sample.drops
            self.add(sample, now)
        for reading in datagram.counters:
            stats.counter_samples += 1
            self._add_counters(agent, datagram.uptime_ms, reading, now)
        self.received += len(datagram.flows)

    # --- storage ---

    def _store_exporters(self, db, minute: int, exporters: dict[str, ExporterMinute]) -> None:
        for agent, s in exporters.items():
            seen = datetime.utcfromtimestamp(s.last_seen)
            row = insert(SflowExporter).values(
                agent_ip=agent,
                source_ip=s.source_ip,
                first_seen=seen,
                last_seen=seen,
                last_flow_at=seen if s.flow_samples else None,
                last_counter_at=seen if s.counter_samples else None,
                sampling_rate=s.sampling_rate or None,
            )
            new, old = row.excluded, SflowExporter
            db.execute(
                row.on_conflict_do_update(
                    index_elements=["agent_ip"],
                    set_={
                        "source_ip": new.source_ip,
                        "last_seen": func.greatest(old.last_seen, new.last_seen),
                        # GREATEST ignores NULLs in PostgreSQL.
                        "last_flow_at": func.greatest(old.last_flow_at, new.last_flow_at),
                        "last_counter_at": func.greatest(old.last_counter_at, new.last_counter_at),
                        "sampling_rate": func.coalesce(new.sampling_rate, old.sampling_rate),
                    },
                )
            )
            fields = ("datagrams", "lost", "flow_samples", "counter_samples", "agent_drops", "restarts")
            row = insert(SflowExporterHour).values(
                agent_ip=agent, hour=datetime.utcfromtimestamp(minute // 3600 * 3600), **{f: getattr(s, f) for f in fields}
            )
            db.execute(
                row.on_conflict_do_update(
                    index_elements=["agent_ip", "hour"],
                    set_={f: getattr(SflowExporterHour, f) + getattr(row.excluded, f) for f in fields},
                )
            )

    def _store_interfaces(self, db, stamp: datetime, interfaces: dict[tuple[str, int], InterfaceMinute]) -> None:
        ids = self.directory.interface_ids
        for (agent, index), item in interfaces.items():
            c, t = item.counters, item.traffic
            values = {}
            if c and c.in_octets is not None:
                values |= {"last_counter_at": stamp, "oper_up": c.oper_up}
                if c.speed_bps:
                    values["speed_bps"] = c.speed_bps
            if t.get("in_samples"):
                values["last_ingress_at"] = stamp
            if t.get("out_samples"):
                values["last_egress_at"] = stamp
            if (agent, index) not in ids:
                row = insert(SflowInterface).values(agent_ip=agent, if_index=index)
                # DO UPDATE instead of DO NOTHING so the id always comes back.
                row = row.on_conflict_do_update(index_elements=["agent_ip", "if_index"], set_={"if_index": row.excluded.if_index})
                ids[(agent, index)] = db.execute(row.returning(SflowInterface.id)).scalar_one()
            interface_id = ids[(agent, index)]
            if values:
                db.execute(update(SflowInterface).where(SflowInterface.id == interface_id).values(**values))
            if c and c.name:
                db.execute(
                    update(SflowInterface)
                    .where(SflowInterface.id == interface_id, SflowInterface.name_source.is_distinct_from("manual"))
                    .values(name=c.name, name_source="sflow")
                )
            if not t:
                continue
            numbers = {k: v if k in ("counter_seconds", "max_in_bps", "max_out_bps") else int(v) for k, v in t.items()}
            row = insert(InterfaceTraffic).values(interface_id=interface_id, resolution=60, bucket=stamp, **numbers)
            db.execute(
                row.on_conflict_do_update(
                    index_elements=["interface_id", "resolution", "bucket"],
                    set_={
                        k: func.greatest(getattr(InterfaceTraffic, k), getattr(row.excluded, k))
                        if k.startswith("max_")
                        else getattr(InterfaceTraffic, k) + getattr(row.excluded, k)
                        for k in numbers
                    },
                )
            )

    def _flow_rows(self, stamp: datetime, flows: dict[tuple, list[int]]) -> list[dict]:
        rows = []
        for key, (size, packets, samples, rate, flags, syn, to_service) in flows.items():
            agent, src, dst, proto, port, vlan, smac, dmac, in_if, out_if, counted, counted_switch = key
            rows.append(
                {
                    "bucket": stamp,
                    "switch_id": self.directory.switch_by_ip.get(agent),
                    "agent_ip": agent,
                    "src_ip": src,
                    "dst_ip": dst,
                    "protocol": proto,
                    "service_port": port,
                    "vlan": vlan,
                    "src_mac": smac,
                    "dst_mac": dmac,
                    "input_if": in_if,
                    "output_if": out_if,
                    "bytes": size,
                    "packets": packets,
                    "samples": samples,
                    "sampling_rate": rate,
                    "tcp_flags": flags or None,
                    "syn_packets": syn,
                    "to_service": bool(to_service) if port is not None else None,
                    "counted": counted,
                    "counted_switch": counted_switch,
                }
            )
        return rows

    def flush(self, everything: bool = False) -> int:
        current = int(time.time() // 60 * 60)
        ready = sorted(m for m in list(self.minutes) if everything or m < current)
        db = SessionLocal()
        try:
            self.directory = Directory.load(db)
            if not ready:
                return 0
            rows = []
            for m in ready:
                stamp = datetime.utcfromtimestamp(m)
                self._store_exporters(db, m, self.minutes[m].exporters)
                self._store_interfaces(db, stamp, self.minutes[m].interfaces)
                rows += self._flow_rows(stamp, self.minutes[m].flows)
            db.bulk_insert_mappings(FlowRecord, rows)
            # Rollups that already passed these minutes have to redo them.
            db.execute(
                update(RollupState)
                .where(RollupState.done_until > datetime.utcfromtimestamp(ready[0]))
                .values(done_until=datetime.utcfromtimestamp(ready[0] // 3600 * 3600))
            )
            db.commit()
        except Exception:
            db.rollback()
            self.directory.interface_ids.clear()  # ids created here are gone
            raise
        finally:
            db.close()
        for m in ready:
            del self.minutes[m]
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
    await asyncio.to_thread(aggregator.load)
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
                if stored or aggregator.malformed or aggregator.refused:
                    logger.info(
                        "flows: %d samples, %d rows stored, %d malformed datagrams, %d datagrams from unauthorized exporters",
                        aggregator.received, stored, aggregator.malformed, aggregator.refused,
                    )
                aggregator.received = aggregator.malformed = aggregator.refused = 0
            except Exception:
                logger.exception("Failed to store flows; keeping them for the next attempt")
                aggregator.drop_backlog()
    finally:
        transport.close()
