"""Arithmetic of addresses. Every interval is a pair of integers, both ends included."""

import ipaddress
from typing import Iterable, Iterator, Union

Net = Union[ipaddress.IPv4Network, ipaddress.IPv6Network]
Interval = tuple[int, int]


def usable(net: Net) -> Interval:
    """First and last address a host may use."""
    first, last = int(net.network_address), int(net.broadcast_address)
    if net.version == 4 and net.prefixlen < 31:
        return first + 1, last - 1
    if net.version == 6 and net.prefixlen < 127:
        return first + 1, last  # the first one belongs to the routers
    return first, last


def size(interval: Interval) -> int:
    return interval[1] - interval[0] + 1


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for start, end in sorted(intervals):
        if out and start <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def clip(intervals: Iterable[Interval], bounds: Interval) -> list[Interval]:
    return merge((max(a, bounds[0]), min(b, bounds[1])) for a, b in intervals if a <= bounds[1] and b >= bounds[0])


def gaps(taken: Iterable[Interval], bounds: Interval) -> Iterator[Interval]:
    at = bounds[0]
    for start, end in clip(taken, bounds):
        if start > at:
            yield at, start - 1
        at = end + 1
    if at <= bounds[1]:
        yield at, bounds[1]


def span(net: Net) -> Interval:
    return int(net.network_address), int(net.broadcast_address)


def address(number: int, version: int) -> str:
    return str((ipaddress.IPv4Address if version == 4 else ipaddress.IPv6Address)(number))


def free_blocks(net: Net, children: Iterable[Net]) -> list[Net]:
    """The largest networks that still fit between the ones in use."""
    make = ipaddress.IPv4Address if net.version == 4 else ipaddress.IPv6Address
    out: list[Net] = []
    for start, end in gaps((span(c) for c in children), span(net)):
        out.extend(ipaddress.summarize_address_range(make(start), make(end)))
    return out


class Tree:
    """Finds the networks around an address, the narrowest first."""

    def __init__(self, nets: Iterable[Net]):
        self.nets = set(nets)
        self.lengths = {v: sorted({n.prefixlen for n in self.nets if n.version == v}, reverse=True) for v in (4, 6)}

    def around(self, item) -> list[Net]:
        net = item if hasattr(item, "prefixlen") else ipaddress.ip_network(item)
        return [found for length in self.lengths[net.version] if length <= net.prefixlen and (found := net.supernet(new_prefix=length)) in self.nets]
