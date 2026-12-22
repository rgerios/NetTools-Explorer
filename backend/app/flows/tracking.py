"""Turns cumulative values sent by a switch into increments."""

from dataclasses import dataclass
from typing import Optional

from app.flows.sflow import CounterSample

WRAP_32 = 1 << 32
# A gap this large is an agent that restarted its numbering, not loss.
MAX_SEQUENCE_GAP = 100_000
# Datagrams this far behind the newest arrived late; further is a restart.
REORDER_WINDOW = 1_000
# Counters are read slightly before or after the datagram's own clock.
SPEED_TOLERANCE = 1.25


@dataclass
class SequenceTracker:
    last: Optional[int] = None

    def update(self, sequence: int) -> int:
        """Datagrams newly known to be lost (negative when one shows up late)."""
        if self.last is None:
            self.last = sequence
            return 0
        gap = (sequence - self.last) % WRAP_32
        if gap == 0:
            return 0
        if gap <= MAX_SEQUENCE_GAP:
            self.last = sequence
            return gap - 1
        if WRAP_32 - gap <= REORDER_WINDOW:
            return -1
        self.last = sequence
        return 0


@dataclass
class CounterDelta:
    seconds: float
    in_bytes: int
    out_bytes: int
    in_packets: int
    out_packets: int
    errors: int
    discards: int


def _increase(before: Optional[int], after: Optional[int]) -> int:
    """Growth of a 32-bit counter, across one wrap."""
    if before is None or after is None:
        return 0
    return after - before if after >= before else after + WRAP_32 - before


def _went_back(before: tuple, after: tuple) -> bool:
    return any(a is not None and b is not None and a < b for b, a in zip(before, after))


def counter_delta(before: CounterSample, after: CounterSample, seconds: float) -> Optional[CounterDelta]:
    """Traffic between two readings; None when they cannot be compared, which
    is better than showing a spike that never happened."""
    if seconds <= 0 or None in (before.in_octets, before.out_octets, after.in_octets, after.out_octets):
        return None
    octets = []
    for direction in ("in", "out"):
        old, new = getattr(before, f"{direction}_octets"), getattr(after, f"{direction}_octets")
        if new < old:
            # Some agents keep 32-bit octets in the 64-bit field, which wrap
            # often. Cleared counters bring the packet counts down as well.
            cleared = _went_back(getattr(before, f"{direction}_packets"), getattr(after, f"{direction}_packets"))
            if cleared or old >= WRAP_32:
                return None
            new += WRAP_32
        octets.append(new - old)
    if after.speed_bps and max(octets) * 8 > after.speed_bps * seconds * SPEED_TOLERANCE:
        return None
    return CounterDelta(
        seconds=seconds,
        in_bytes=octets[0],
        out_bytes=octets[1],
        in_packets=sum(_increase(b, a) for b, a in zip(before.in_packets, after.in_packets)),
        out_packets=sum(_increase(b, a) for b, a in zip(before.out_packets, after.out_packets)),
        errors=_increase(before.in_errors, after.in_errors) + _increase(before.out_errors, after.out_errors),
        discards=_increase(before.in_discards, after.in_discards) + _increase(before.out_discards, after.out_discards),
    )
