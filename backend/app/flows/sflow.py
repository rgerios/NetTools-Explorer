"""sFlow version 5 decoder (https://sflow.org/sflow_version_5.txt).

Flow samples (plain and expanded) with their sampled packet header, the
sampled IPv4/IPv6 and Ethernet records some devices send instead, and the
extended switch record for VLANs; counter samples (plain and expanded) with
the generic interface counters and the port name. All fields are big-endian
XDR, padded to 4 bytes.
"""

import ipaddress
import struct
from dataclasses import dataclass, field
from typing import Optional

ETH_IPV4 = 0x0800
ETH_IPV6 = 0x86DD
ETH_VLAN = (0x8100, 0x88A8, 0x9100)


@dataclass
class FlowSample:
    agent_ip: str
    sampling_rate: int
    input_if: Optional[int]
    frame_length: int
    src_mac: Optional[str] = None
    dst_mac: Optional[str] = None
    vlan: Optional[int] = None
    src_ip: Optional[str] = None
    dst_ip: Optional[str] = None
    protocol: Optional[int] = None
    src_port: Optional[int] = None
    dst_port: Optional[int] = None
    tcp_flags: int = 0
    output_if: Optional[int] = None
    # The interface that took the sample: equal to input_if on ingress
    # sampling, to output_if on egress sampling.
    source_if: Optional[int] = None
    drops: int = 0


@dataclass
class CounterSample:
    """Cumulative interface counters. None means the device does not count it."""

    if_index: int
    name: Optional[str] = None
    speed_bps: Optional[int] = None
    oper_up: Optional[bool] = None
    in_octets: Optional[int] = None
    out_octets: Optional[int] = None
    in_packets: tuple = ()  # unicast, multicast, broadcast
    out_packets: tuple = ()
    in_errors: Optional[int] = None
    out_errors: Optional[int] = None
    in_discards: Optional[int] = None
    out_discards: Optional[int] = None


@dataclass
class Datagram:
    agent_ip: str
    sub_agent: int
    sequence: int
    uptime_ms: int
    flows: list[FlowSample] = field(default_factory=list)
    counters: list[CounterSample] = field(default_factory=list)


class _Reader:
    def __init__(self, data: bytes, pos: int = 0, end: Optional[int] = None):
        self.data, self.pos, self.end = data, pos, len(data) if end is None else end

    def u32(self) -> int:
        if self.pos + 4 > self.end:
            raise ValueError("truncated")
        (v,) = struct.unpack_from(">I", self.data, self.pos)
        self.pos += 4
        return v

    def u64(self) -> int:
        return self.u32() << 32 | self.u32()

    def raw(self, n: int) -> bytes:
        if self.pos + n > self.end:
            raise ValueError("truncated")
        b = self.data[self.pos : self.pos + n]
        self.pos += (n + 3) & ~3
        return b

    def opaque(self) -> bytes:
        return self.raw(self.u32())

    def address(self) -> str:
        kind = self.u32()
        if kind == 1:
            return str(ipaddress.IPv4Address(self.raw(4)))
        if kind == 2:
            return str(ipaddress.IPv6Address(self.raw(16)))
        return "0.0.0.0"

    def sub(self, length: int) -> "_Reader":
        if self.pos + length > self.end:
            raise ValueError("truncated")
        r = _Reader(self.data, self.pos, self.pos + length)
        self.pos += length
        return r


def _mac(b: bytes) -> str:
    return b.hex()


def _ports(sample: FlowSample, l4: bytes) -> None:
    if sample.protocol in (6, 17) and len(l4) >= 4:
        sample.src_port, sample.dst_port = struct.unpack_from(">HH", l4, 0)
    if sample.protocol == 6 and len(l4) >= 14:
        sample.tcp_flags = l4[13]


def _decode_ip(sample: FlowSample, ethertype: int, pkt: bytes) -> None:
    if ethertype == ETH_IPV4 and len(pkt) >= 20 and pkt[0] >> 4 == 4:
        ihl = (pkt[0] & 0x0F) * 4
        sample.protocol = pkt[9]
        sample.src_ip = str(ipaddress.IPv4Address(pkt[12:16]))
        sample.dst_ip = str(ipaddress.IPv4Address(pkt[16:20]))
        fragment_offset = struct.unpack_from(">H", pkt, 6)[0] & 0x1FFF
        if fragment_offset == 0:
            _ports(sample, pkt[ihl:])
    elif ethertype == ETH_IPV6 and len(pkt) >= 40 and pkt[0] >> 4 == 6:
        sample.protocol = pkt[6]
        sample.src_ip = str(ipaddress.IPv6Address(pkt[8:24]))
        sample.dst_ip = str(ipaddress.IPv6Address(pkt[24:40]))
        _ports(sample, pkt[40:])


def _decode_ethernet(sample: FlowSample, frame: bytes) -> None:
    if len(frame) < 14:
        return
    sample.dst_mac, sample.src_mac = _mac(frame[0:6]), _mac(frame[6:12])
    ethertype, pos = struct.unpack_from(">H", frame, 12)[0], 14
    while ethertype in ETH_VLAN and len(frame) >= pos + 4:
        tci, ethertype = struct.unpack_from(">HH", frame, pos)
        sample.vlan = sample.vlan or (tci & 0x0FFF)
        pos += 4
    _decode_ip(sample, ethertype, frame[pos:])


def _decode_record(sample: FlowSample, fmt: int, r: _Reader) -> None:
    if fmt == 1:  # sampled header
        header_protocol = r.u32()
        sample.frame_length = r.u32()
        r.u32()  # stripped
        header = r.opaque()
        if header_protocol == 1:  # Ethernet
            _decode_ethernet(sample, header)
        elif header_protocol == 11:  # IPv4
            _decode_ip(sample, ETH_IPV4, header)
        elif header_protocol == 12:  # IPv6
            _decode_ip(sample, ETH_IPV6, header)
    elif fmt == 2:  # Ethernet frame data
        length, src_mac, dst_mac = r.u32(), _mac(r.raw(6)), _mac(r.raw(6))
        sample.frame_length = sample.frame_length or length
        sample.src_mac = sample.src_mac or src_mac
        sample.dst_mac = sample.dst_mac or dst_mac
    elif fmt in (3, 4) and sample.src_ip is None:  # sampled IPv4 / IPv6
        length, sample.protocol = r.u32(), r.u32()
        size = 4 if fmt == 3 else 16
        cls = ipaddress.IPv4Address if fmt == 3 else ipaddress.IPv6Address
        sample.src_ip, sample.dst_ip = str(cls(r.raw(size))), str(cls(r.raw(size)))
        src_port, dst_port = r.u32(), r.u32()
        if sample.protocol in (6, 17):
            sample.src_port, sample.dst_port = src_port, dst_port
        if sample.protocol == 6:
            sample.tcp_flags = r.u32() & 0xFF
        sample.frame_length = sample.frame_length or length
    elif fmt == 1001:  # extended switch
        src_vlan = r.u32()
        sample.vlan = sample.vlan or src_vlan or None


def _interface(value: int) -> Optional[int]:
    # Top two bits are the format; 0 means a single ifIndex (0 = unknown).
    return value if value >> 30 == 0 and value else None


def _source_interface(kind: int, index: int) -> Optional[int]:
    # Type 0 is an ifIndex; the others are VLANs and physical entities.
    return index if kind == 0 and index else None


def _known(value: int, bits: int = 32) -> Optional[int]:
    # All ones is how an agent says it does not keep that counter.
    return None if value == (1 << bits) - 1 else value


def _decode_counter_record(c: CounterSample, fmt: int, r: _Reader) -> None:
    if fmt == 1:  # generic interface counters
        c.if_index = r.u32() or c.if_index
        r.u32()  # ifType
        c.speed_bps = _known(r.u64(), 64) or None
        r.u32()  # duplex
        status = r.u32()
        c.oper_up = bool(status & 2)
        c.in_octets = _known(r.u64(), 64)
        c.in_packets = (_known(r.u32()), _known(r.u32()), _known(r.u32()))
        c.in_discards, c.in_errors = _known(r.u32()), _known(r.u32())
        r.u32()  # unknown protocols
        c.out_octets = _known(r.u64(), 64)
        c.out_packets = (_known(r.u32()), _known(r.u32()), _known(r.u32()))
        c.out_discards, c.out_errors = _known(r.u32()), _known(r.u32())
    elif fmt == 1005:  # port name
        c.name = r.opaque().decode("utf-8", "replace").replace("\x00", "").strip()[:64] or None


def _records(body: _Reader, decode, target) -> None:
    for _ in range(body.u32()):
        tag = body.u32()
        record = body.sub(body.u32())
        if tag >> 12 == 0:
            try:
                decode(target, tag & 0xFFF, record)
            except ValueError:
                pass  # keep what the other records gave


def parse_datagram(data: bytes) -> Datagram:
    """Decode one datagram. Raises ValueError if malformed."""
    r = _Reader(data)
    if r.u32() != 5:
        raise ValueError("not sFlow v5")
    out = Datagram(agent_ip=r.address(), sub_agent=r.u32(), sequence=r.u32(), uptime_ms=r.u32())
    for _ in range(r.u32()):
        tag = r.u32()
        body = r.sub(r.u32())
        enterprise, fmt = tag >> 12, tag & 0xFFF
        if enterprise != 0 or fmt not in (1, 2, 3, 4):
            continue
        body.u32()  # sequence
        if fmt in (1, 2):
            source = body.u32()
            source_if = _source_interface(source >> 24, source & 0xFFFFFF)
        else:
            source_if = _source_interface(body.u32(), body.u32())
        if fmt in (2, 4):
            counter = CounterSample(if_index=source_if or 0)
            _records(body, _decode_counter_record, counter)
            if counter.if_index:
                out.counters.append(counter)
            continue
        rate, _, drops = body.u32(), body.u32(), body.u32()
        if fmt == 1:
            input_if, output_if = _interface(body.u32()), _interface(body.u32())
        else:
            in_format, in_value, out_format, out_value = body.u32(), body.u32(), body.u32(), body.u32()
            input_if = in_value if in_format == 0 and in_value else None
            output_if = out_value if out_format == 0 and out_value else None
        sample = FlowSample(
            agent_ip=out.agent_ip,
            sampling_rate=max(rate, 1),
            input_if=input_if,
            output_if=output_if,
            source_if=source_if,
            drops=drops,
            frame_length=0,
        )
        _records(body, _decode_record, sample)
        out.flows.append(sample)
    return out
