"""Receives the firewall logs that arrive by syslog. A busy firewall logs every
connection, so equal ones are added up by minute and written in batches."""

import logging
import threading
from collections import Counter
from datetime import datetime, timedelta
from statistics import median
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import insert

from app.applog import log_event
from app.database import SessionLocal
from app.firewall.adapters import ADAPTERS, identify
from app.models import Firewall, FirewallLog, FirewallSettings

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 10
MAX_ROWS = 100_000  # kept in memory between two writes
MAX_PENDING = 50  # unknown sources listed for authorization
CLOCK_SAMPLES = 500


def get_settings(db) -> FirewallSettings:
    row = db.get(FirewallSettings, 1)
    if row is None:
        row = FirewallSettings(id=1)
        db.add(row)
        db.commit()
    return row


class _Source:
    def __init__(self, row: Firewall):
        self.id, self.authorized, self.adapter, self.zone = row.id, row.authorized, ADAPTERS[row.vendor], ZoneInfo(row.timezone)


class FirewallCollector:
    def __init__(self):
        self._lock = threading.Lock()
        self._sources: dict[str, _Source] = {}
        self._max_skew = 60
        self._reset()

    def _reset(self) -> None:
        self._rows: dict[tuple, list] = {}
        self._found: dict[str, tuple] = {}
        self._seen: Counter = Counter()
        self._offsets: dict[int, list[float]] = {}
        self._lost = 0

    def handle(self, raw: str, source_ip: str, now: Optional[datetime] = None) -> bool:
        """True when the message was a traffic log of an authorized firewall,
        which does not go to the general syslog."""
        source = self._sources.get(source_ip)
        if source is None or not source.authorized:
            if source is None and source_ip not in self._found and len(self._found) < MAX_PENDING:
                adapter = identify(raw)
                if adapter:
                    self._found[source_ip] = (adapter.vendor, *adapter.identity(raw))
            return False
        now = now or datetime.utcnow()
        event = source.adapter.parse(raw, source.zone)
        with self._lock:
            self._seen[source.id] += 1
            if event is None:
                return False
            at, clock_ok = now, None
            if event.at:
                offset = (now - event.at).total_seconds()
                clock_ok = abs(offset) <= self._max_skew
                offsets = self._offsets.setdefault(source.id, [])
                if len(offsets) < CLOCK_SAMPLES:
                    offsets.append(offset)
                # A wrong clock cannot be compared to the sFlow time, which is ours.
                at = event.at if clock_ok else now
            key = (
                source.id, at.replace(second=0, microsecond=0), event.src_ip, event.dst_ip, event.protocol, event.dst_port, event.nat_src_ip,
                event.nat_dst_ip, event.nat_dst_port, event.action, event.rule, event.user, event.app, clock_ok,
            )
            started = at - timedelta(seconds=min(event.duration, 30 * 86400))
            row = self._rows.get(key)
            if row:
                row[0], row[1], row[2] = min(row[0], started), max(row[1], at), row[2] + 1
            elif len(self._rows) < MAX_ROWS:
                self._rows[key] = [started, at, 1]
            else:
                self._lost += 1
        return True

    def _put_back(self, rows: dict, found: dict, seen: Counter, lost: int) -> None:
        """What could not be written waits for the next attempt."""
        with self._lock:
            self._found = {**found, **self._found}
            self._seen += seen
            self._lost += lost
            for key, (started, last, count) in rows.items():
                row = self._rows.get(key)
                if row:
                    row[0], row[1], row[2] = min(row[0], started), max(row[1], last), row[2] + count
                elif len(self._rows) < MAX_ROWS:
                    self._rows[key] = [started, last, count]
                else:
                    self._lost += count

    def flush(self) -> None:
        with self._lock:
            rows, found, seen, offsets, lost = self._rows, self._found, self._seen, self._offsets, self._lost
            self._reset()
        now = datetime.utcnow()
        stored = False
        db = SessionLocal()
        try:
            firewalls = {f.id: f for f in db.query(Firewall)}
            known = {f.source_ip for f in firewalls.values()}
            pending = sum(f.authorized is None for f in firewalls.values())
            for ip, (vendor, name, serial) in found.items():
                if ip not in known and pending < MAX_PENDING:
                    db.add(Firewall(source_ip=ip, vendor=vendor, name=name or ADAPTERS[vendor].label, serial=serial, first_seen=now, last_seen=now))
                    pending += 1
            for firewall_id, count in seen.items():
                if firewall_id in firewalls:
                    firewalls[firewall_id].last_seen = now
            parsed: Counter = Counter()
            for key, value in rows.items():
                parsed[key[0]] += value[2]
            for firewall_id in parsed:
                if firewall_id in firewalls:
                    firewalls[firewall_id].last_log_at = now
            for firewall_id, values in offsets.items():
                if firewall_id in firewalls:
                    firewalls[firewall_id].clock_offset = round(median(values), 1)
            columns = ("firewall_id", "bucket", "src_ip", "dst_ip", "protocol", "dst_port", "nat_src_ip", "nat_dst_ip", "nat_dst_port",
                       "action", "rule", "user", "app", "clock_ok", "started_at", "last_at", "records")
            data = [dict(zip(columns, (*key, *value))) for key, value in rows.items() if key[0] in firewalls]
            if data:
                db.execute(insert(FirewallLog), data)
            db.commit()
            stored = True
            self._max_skew = get_settings(db).max_clock_skew_seconds
            self._sources = {f.source_ip: _Source(f) for f in db.query(Firewall)}
        except Exception:
            db.rollback()
            if not stored:
                self._put_back(rows, found, seen, lost)
            raise
        finally:
            db.close()
        if lost:
            log_event(level="warning", source="firewall", message=f"{lost} logs de firewall descartados: chegaram mais conexões diferentes do que o servidor consegue guardar.")


collector = FirewallCollector()
