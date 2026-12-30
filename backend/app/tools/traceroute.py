"""Path to a destination, hop by hop, with ICMP echoes sent from the server."""

import os
import select
import socket
import struct
import time
from statistics import mean
from typing import Any, Optional

from app.tools.targets import forbidden

ROUND = 0.4  # seconds between packets to the same hop: routers limit their answers
LAST_WAIT = 1.5


class Busy(Exception):
    pass


def _checksum(data: bytes) -> int:
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    total = (total >> 16) + (total & 0xFFFF)
    return ~(total + (total >> 16)) & 0xFFFF


def echo(ident: int, seq: int) -> bytes:
    body = b"nettools-explore"
    return struct.pack("!BBHHH", 8, 0, _checksum(struct.pack("!BBHHH", 8, 0, 0, ident, seq) + body), ident, seq) + body


def read_reply(packet: bytes, ident: int) -> Optional[tuple[str, int]]:
    """("reply" | "exceeded" | "unreachable", sequence) when it answers one of ours."""
    try:
        icmp = packet[(packet[0] & 15) * 4:]
        kind = {0: "reply", 11: "exceeded", 3: "unreachable"}.get(icmp[0])
        if kind is None:
            return None
        if kind != "reply":
            inner = icmp[8:]
            if inner[9] != socket.IPPROTO_ICMP:
                return None
            icmp = inner[(inner[0] & 15) * 4:]
            if icmp[0] != 8:
                return None
        got, seq = struct.unpack("!HH", icmp[4:8])
    except (IndexError, struct.error):
        return None
    return (kind, seq) if got == ident else None


def resolve(host: str) -> str:
    try:
        ip = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except (OSError, UnicodeError):
        raise LookupError("Destino sem endereço IPv4 no DNS")
    if forbidden(ip):
        raise LookupError("Endereço interno do próprio servidor, não é testado")
    return ip


def probe(ip: str, count: int, max_hops: int) -> list[tuple[int, str, str, float]]:
    """(hop, kind, who answered, ms) of each answer."""
    ident, sent, out, last_hop = int.from_bytes(os.urandom(2), "big"), {}, [], max_hops
    with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP) as s:
        s.setblocking(False)

        def listen(until: float) -> None:
            nonlocal last_hop
            while (left := until - time.monotonic()) > 0:
                if not select.select([s], [], [], left)[0]:
                    return
                packet, (who, _) = s.recvfrom(2048)
                now, answer = time.monotonic(), read_reply(packet, ident)
                if answer is None or (at := sent.pop(answer[1], None)) is None or (answer[0] == "reply" and who != ip):
                    continue
                hop = answer[1] % 64
                out.append((hop, answer[0], who, (now - at) * 1000))
                if answer[0] == "reply":
                    last_hop = min(last_hop, hop)

        for n in range(count):
            started = time.monotonic()
            for hop in range(1, last_hop + 1):
                s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, hop)
                sent[n * 64 + hop] = time.monotonic()
                try:
                    s.sendto(echo(ident, n * 64 + hop), (ip, 0))
                except OSError:
                    sent.pop(n * 64 + hop)
                listen(time.monotonic() + 0.005)
            listen(started + ROUND)
        listen(time.monotonic() + LAST_WAIT)
    return out


def summarize(ip: str, answers: list[tuple[int, str, str, float]], count: int, loss_limit: float) -> dict[str, Any]:
    end = min((h for h, kind, *_ in answers if kind == "reply"), default=None)
    refused = min((h for h, kind, *_ in answers if kind == "unreachable"), default=None) if end is None else None
    hops = []
    for n in range(1, (end or refused or max((a[0] for a in answers), default=0)) + 1):
        mine = [a for a in answers if a[0] == n]
        ms = [a[3] for a in mine]
        who = ip if n == end else mine[-1][2] if mine else None
        hops.append({
            "hop": n, "ip": who, "sent": count, "loss_pct": round(100 * max(0, count - len(ms)) / count, 1),
            **{k: round(v, 1) if v is not None else None for k, v in {
                "last_ms": ms[-1] if ms else None, "avg_ms": mean(ms) if ms else None, "best_ms": min(ms, default=None), "worst_ms": max(ms, default=None),
                "jitter_ms": mean(abs(a - b) for a, b in zip(ms, ms[1:])) if len(ms) > 1 else None,
            }.items()},
        })
    seen = [h for h in hops if h["ip"]]
    start = None
    if end is None:
        status = "incomplete"
        if refused:
            text = f"{hops[-1]['ip']} respondeu que o destino não pode ser alcançado."
        elif seen:
            text = f"O destino não respondeu. O último a responder foi {seen[-1]['ip']}, no salto {seen[-1]['hop']}. Pode ser falha depois dele ou um firewall que bloqueia ping."
        else:
            text = "Ninguém respondeu, nem o primeiro salto. Pode ser falta de rota ou um firewall que bloqueia ping."
    elif hops[-1]["loss_pct"] >= loss_limit and hops[-1]["loss_pct"] > 0:
        # Loss that does not go on until the destination is only a router that
        # answers few pings; it says nothing about the traffic.
        for h in reversed(seen):
            if h["loss_pct"] < loss_limit or h["loss_pct"] == 0:
                break
            start = h["hop"]
        status = "loss"
        text = f"O destino perdeu {hops[-1]['loss_pct']:g}% de {count} pacotes, e a perda aparece desde o salto {start} ({hops[start - 1]['ip']})."
    else:
        status = "ok"
        text = f"Destino alcançado em {end} {'salto' if end == 1 else 'saltos'}, com média de {hops[-1]['avg_ms']:g} ms e {hops[-1]['loss_pct']:g}% de perda."
        if any(h["loss_pct"] > 0 for h in hops[:-1]):
            text += " A perda em saltos do meio não chega ao destino: são equipamentos que respondem pouco a ping."
    return {"status": status, "diagnosis": text, "bottleneck_hop": start, "hops": hops}
