"""What people type as destination: IPs, names, host:port, URLs, port ranges."""

import ipaddress
import os
import re
import socket
import struct

MAX_HOSTS = 200
MAX_TESTS = 1000
_NAME = re.compile(r"(?=.{1,253}$)[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_]([A-Za-z0-9_-]{0,62}))*\.?")


def valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        # "1.2.3" and "2130706433" are not names: some resolvers read them as an IP.
        return bool(_NAME.fullmatch(host)) and not re.fullmatch(r"[\d.]+|0x[0-9a-fA-F]+", host)


def strip_url(text: str) -> str:
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", text.strip(), flags=re.IGNORECASE).split("/")[0]


def parse_ports(text: str) -> list[int]:
    ports: set[int] = set()
    for part in re.split(r"[,;\s]+", re.sub(r"\s*-\s*", "-", text.strip())):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", part)
        first, last = (int(m.group(1)), int(m.group(2) or m.group(1))) if m else (0, 0)
        if not 1 <= first <= last <= 65535:
            raise ValueError(f"porta inválida: {part[:40]}")
        ports.update(range(first, last + 1))
    return sorted(ports)


def parse_hosts(text: str) -> list[tuple[str, int | None]]:
    out: dict[tuple[str, int | None], None] = {}
    for raw in re.split(r"[,;\n]+", text):
        item = raw.strip()
        if not item or item.startswith("#"):
            continue
        item = strip_url(item)
        port = None
        if m := re.fullmatch(r"\[([^\]]+)\](?::(\d{1,5}))?", item) or re.fullmatch(r"([^:]+):(\d{1,5})", item):
            item, port = m.group(1), int(m.group(2)) if m.group(2) else None
        if not valid_host(item) or (port is not None and not 1 <= port <= 65535):
            raise ValueError(f"destino inválido: {raw.strip()[:80]}")
        out[(item.lower(), port)] = None
    return list(out)


def _own_networks() -> list[ipaddress.IPv4Network]:
    """In a container, the networks it is plugged to: the database and the other
    parts of the application live there, not the equipment of the user."""
    if not os.path.exists("/.dockerenv"):
        return []
    found = []
    try:
        with open("/proc/net/route") as f:
            for line in f.readlines()[1:]:
                _, destination, gateway, *_rest = line.split()
                mask = line.split()[7]
                if gateway == "00000000" and destination != "00000000":
                    address, bits = (socket.inet_ntoa(struct.pack("<L", int(v, 16))) for v in (destination, mask))
                    found.append(ipaddress.ip_network(f"{address}/{bits}"))
    except (OSError, ValueError):
        pass
    return found


def forbidden(ip: str) -> bool:
    """Addresses that are this server itself, never a destination on the network."""
    address = ipaddress.ip_address(ip.split("%")[0])
    address = getattr(address, "ipv4_mapped", None) or address
    if address.is_loopback or address.is_unspecified or address.is_multicast or address.is_link_local:
        return True
    return address.version == 4 and any(address in n for n in _own_networks())
