"""Sends sFlow to a collector for testing.

  python -m app.flows.replay synthetic --agent 10.99.0.1 --seconds 180
  python -m app.flows.replay pcap capture.pcap

Synthetic traffic crosses two switches joined by a link, so it exercises
counters, both ends of an uplink and the count-once rule. The capture is a
classic pcap, as written by: tcpdump -w capture.pcap udp port 6343
"""

import argparse
import ipaddress
import random
import socket
import struct
import time


def xdr(*values: int) -> bytes:
    return b"".join(struct.pack(">I", v & 0xFFFFFFFF) for v in values)


def opaque(data: bytes) -> bytes:
    return xdr(len(data)) + data + b"\0" * (-len(data) % 4)


def record(fmt: int, body: bytes) -> bytes:
    return xdr(fmt) + opaque(body)


def tcp_frame(src: str, dst: str, sport: int, dport: int, src_mac: str = "aabbccddeeff", vlan: int | None = None, flags: int = 0x10, proto: int = 6) -> bytes:
    eth = bytes.fromhex("001122334455") + bytes.fromhex(src_mac)
    if vlan:
        eth += struct.pack(">HH", 0x8100, vlan)
    ip = bytes([0x45, 0, 0, 40, 0, 0, 0x40, 0, 64, proto, 0, 0]) + ipaddress.ip_address(src).packed + ipaddress.ip_address(dst).packed
    return eth + struct.pack(">H", 0x0800) + ip + struct.pack(">HH", sport, dport) + b"\0" * 8 + bytes([0x50, flags]) + b"\0" * 6


def header_record(frame: bytes, length: int) -> bytes:
    return record(1, xdr(1, length, 4) + opaque(frame))


def flow_sample(records: list[bytes], rate: int = 1024, source: int = 12, in_if: int = 12, out_if: int = 24, drops: int = 0, expanded: bool = False) -> bytes:
    if expanded:
        head, tag = xdr(7, 0, source, rate, 100000, drops, 0, in_if, 0, out_if), 3
    else:
        head, tag = xdr(7, source, rate, 100000, drops, in_if, out_if), 1
    return xdr(tag) + opaque(head + xdr(len(records)) + b"".join(records))


def counter_sample(if_index: int, in_octets: int, out_octets: int, in_packets: int = 0, out_packets: int = 0, speed: int = 10**9, name: str | None = None, expanded: bool = False) -> bytes:
    body = xdr(if_index, 6) + struct.pack(">Q", speed) + xdr(1, 3)
    body += struct.pack(">Q", in_octets) + xdr(in_packets, 0, 0, 0, 0, 0)
    body += struct.pack(">Q", out_octets) + xdr(out_packets, 0, 0, 0, 0, 0)
    records = [record(1, body)]
    if name:
        records.append(record(1005, opaque(name.encode())))
    head, tag = (xdr(1, 0, if_index), 4) if expanded else (xdr(1, if_index), 2)
    return xdr(tag) + opaque(head + xdr(len(records)) + b"".join(records))


def datagram(*samples: bytes, agent: str = "192.0.2.9", sequence: int = 1, uptime_ms: int = 1000) -> bytes:
    return xdr(5, 1) + ipaddress.IPv4Address(agent).packed + xdr(0, sequence, uptime_ms, len(samples)) + b"".join(samples)


class SyntheticSwitch:
    def __init__(self, agent: str, ports: list[int], start_uptime: int = 10_000_000):
        self.agent, self.sequence, self.uptime = agent, 0, start_uptime
        self.octets = {p: [10**9, 10**9] for p in ports}
        self.packets = {p: [10**6, 10**6] for p in ports}
        self.pending: list[bytes] = []

    def carry(self, rng: random.Random, frame: bytes, length: int, count: int, in_if: int, out_if: int, rate: int) -> None:
        for port, side in ((in_if, 0), (out_if, 1)):
            self.octets[port][side] += length * count
            self.packets[port][side] += count
        taken = sum(rng.random() < 1 / rate for _ in range(count)) if count < 5000 else max(0, round(rng.gauss(count / rate, (count / rate) ** 0.5)))
        self.pending += [flow_sample([header_record(frame, length)], rate, in_if, in_if, out_if)] * taken

    def datagrams(self, counters: bool) -> list[bytes]:
        samples = self.pending
        self.pending = []
        if counters:
            samples = samples + [counter_sample(p, *self.octets[p], *self.packets[p]) for p in self.octets]
        out = []
        for i in range(0, len(samples), 5):
            self.sequence += 1
            out.append(datagram(*samples[i : i + 5], agent=self.agent, sequence=self.sequence, uptime_ms=self.uptime))
        return out


def synthetic(agent: str, seconds: int, rate: int, mbps: float, seed: int = 1):
    """Yields (second, datagrams): hosts on switch A (port 1) talking to a
    server on switch B (port 1) through the link on port 49 of both."""
    rng = random.Random(seed)
    a = SyntheticSwitch(agent, [1, 49])
    b = SyntheticSwitch(str(ipaddress.ip_address(agent) + 1), [1, 49])
    length = 1000
    count = int(mbps * 1e6 / 8 / length)
    up = tcp_frame("10.50.0.10", "10.60.0.10", 51000, 443, "02000000000a", 10)
    down = tcp_frame("10.60.0.10", "10.50.0.10", 443, 51000, "02000000000b", 10)
    for second in range(seconds):
        a.carry(rng, up, length, count, 1, 49, rate)
        b.carry(rng, up, length, count, 49, 1, rate)
        b.carry(rng, down, length, count * 2, 1, 49, rate)
        a.carry(rng, down, length, count * 2, 49, 1, rate)
        yield second, [d for sw in (a, b) for d in sw.datagrams(second % 20 == 0)]
        a.uptime += 1000
        b.uptime += 1000


def read_pcap(data: bytes, port: int = 6343):
    """Yields (timestamp, sFlow payload) of each UDP datagram to the port."""
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        order = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        order = ">"
    else:
        raise ValueError("formato não suportado; grave com tcpdump -w (pcap clássico)")
    fraction = 1e9 if b"\x3c" in magic else 1e6
    link = struct.unpack_from(order + "I", data, 20)[0]
    skip = {1: 14, 101: 0, 113: 16, 276: 20}.get(link)
    if skip is None:
        raise ValueError(f"tipo de enlace {link} não suportado")
    pos = 24
    while pos + 16 <= len(data):
        sec, frac, size, _ = struct.unpack_from(order + "IIII", data, pos)
        packet = data[pos + 16 : pos + 16 + size]
        pos += 16 + size
        start = skip
        if link == 1 and packet[12:14] == b"\x81\x00":
            start += 4
        ip = packet[start:]
        if len(ip) < 28 or ip[0] >> 4 != 4 or ip[9] != 17:
            continue
        udp = ip[(ip[0] & 15) * 4 :]
        if len(udp) > 8 and struct.unpack_from(">H", udp, 2)[0] == port:
            yield sec + frac / fraction, udp[8:]


def main() -> None:
    parser = argparse.ArgumentParser(description="Envia sFlow para testar o coletor")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6343)
    parser.add_argument("--speed", type=float, default=1, help="multiplicador de velocidade; 0 = o mais rápido possível")
    modes = parser.add_subparsers(dest="mode", required=True)
    s = modes.add_parser("synthetic")
    s.add_argument("--agent", default="10.99.0.1")
    s.add_argument("--seconds", type=int, default=180)
    s.add_argument("--rate", type=int, default=256)
    s.add_argument("--mbps", type=float, default=100)
    p = modes.add_parser("pcap")
    p.add_argument("file")
    args = parser.parse_args()

    if args.mode == "synthetic":
        events = ((t, d) for t, ds in synthetic(args.agent, args.seconds, args.rate, args.mbps) for d in ds)
    else:
        with open(args.file, "rb") as f:
            events = read_pcap(f.read())
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    started, first, sent = time.monotonic(), None, 0
    for t, payload in events:
        first = t if first is None else first
        if args.speed:
            time.sleep(max(0, (t - first) / args.speed - (time.monotonic() - started)))
        sock.sendto(payload, (args.host, args.port))
        sent += 1
    elapsed = time.monotonic() - started
    print(f"{sent} datagramas enviados em {elapsed:.1f}s")


if __name__ == "__main__":
    main()
