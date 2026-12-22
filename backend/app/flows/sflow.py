"""sFlow version 5 decoder (https://sflow.org/sflow_version_5.txt).

Only what traffic analysis needs: flow samples (plain and expanded) with
their sampled packet header, the sampled IPv4/IPv6 and Ethernet records some
devices send instead, and the extended switch record for VLANs. Counter
samples are skipped. All fields are big-endian XDR, padded to 4 bytes.
"""

import ipaddress
import struct
from dataclasses import dataclass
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


class _Reader:
    def __init__(self, data: bytes, pos: int = 0, end: Optional[int] = None):
        self.data, self.pos, self.end = data, pos, len(data) if end is None else end

    def u32(self) -> int:
        if self.pos + 4 > self.end:
            raise ValueError("truncated")
        (v,) = struct.unpack_from(">I", self.data, self.pos)
        self.pos += 4
        return v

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
        sample.frame_length = sample.frame_length or r.u32()
        sample.src_mac = sample.src_mac or _mac(r.raw(6))
        sample.dst_mac = sample.dst_mac or _mac(r.raw(6))
    elif fmt in (3, 4) and sample.src_ip is None:  # sampled IPv4 / IPv6
        length, sample.protocol = r.u32(), r.u32()
        size = 4 if fmt == 3 else 16
        cls = ipaddress.IPv4Address if fmt == 3 else ipaddress.IPv6Address
        sample.src_ip, sample.dst_ip = str(cls(r.raw(size))), str(cls(r.raw(size)))
        src_port, dst_port = r.u32(), r.u32()
        if sample.protocol in (6, 17):
            sample.src_port, sample.dst_port = src_port, dst_port
        sample.frame_length = sample.frame_length or length
    elif fmt == 1001:  # extended switch
        src_vlan = r.u32()
        sample.vlan = sample.vlan or src_vlan or None


def _interface(value: int) -> Optional[int]:
    # Top two bits are the format; 0 means a single ifIndex (0 = unknown).
    return value if value >> 30 == 0 and value else None


def parse_datagram(data: bytes) -> list[FlowSample]:
    """Return the flow samples in one datagram. Raises ValueError if malformed."""
    r = _Reader(data)
    if r.u32() != 5:
        raise ValueError("not sFlow v5")
    agent_ip = r.address()
    r.u32(), r.u32(), r.u32()  # sub-agent, sequence, uptime
    samples: list[FlowSample] = []
    for _ in range(r.u32()):
        tag = r.u32()
        body = r.sub(r.u32())
        enterprise, fmt = tag >> 12, tag & 0xFFF
        if enterprise != 0 or fmt not in (1, 3):
            continue
        body.u32()  # sequence
        if fmt == 1:
            body.u32()  # source id
            rate, _, _ = body.u32(), body.u32(), body.u32()
            input_if, _ = _interface(body.u32()), body.u32()
        else:
            body.u32(), body.u32()  # source id type, index
            rate, _, _ = body.u32(), body.u32(), body.u32()
            in_format, in_value = body.u32(), body.u32()
            body.u32(), body.u32()
            input_if = in_value if in_format == 0 and in_value else None
        sample = FlowSample(agent_ip=agent_ip, sampling_rate=max(rate, 1), input_if=input_if, frame_length=0)
        for _ in range(body.u32()):
            rtag = body.u32()
            record = body.sub(body.u32())
            if rtag >> 12 == 0:
                try:
                    _decode_record(sample, rtag & 0xFFF, record)
                except ValueError:
                    pass  # keep what the other records gave
        samples.append(sample)
    return samples
