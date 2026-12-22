"""Expected traffic, written by the user, against what was seen. Only a
comparison: nothing is blocked."""

import ipaddress
from typing import Optional

from app.models import PolicyRule


def check_zone(value: str) -> str:
    """The zone in its normal form. ValueError when it is not one."""
    kind, _, detail = value.partition(":")
    if value in ("any", "internet", "aws"):
        return value
    if kind in ("site", "vlan") and detail.isdecimal() and 0 < int(detail) < (4095 if kind == "vlan" else 10**9):
        return f"{kind}:{int(detail)}"
    if kind == "net":
        return f"net:{ipaddress.ip_network(detail.strip(), strict=False)}"
    raise ValueError("origem ou destino inválido")


class Policy:
    """The first rule that fits decides, as in a firewall."""

    def __init__(self, rules: list[PolicyRule]):
        self.rules = rules
        self.networks = {z: ipaddress.ip_network(z[4:]) for r in rules for z in (r.src, r.dst) if z.startswith("net:")}

    def _inside(self, zone: str, host: dict) -> bool:
        kind, _, detail = zone.partition(":")
        if kind == "any":
            return True
        if kind == "internet":
            return host["public"]
        if kind == "aws":
            return host["region"] is not None
        if kind == "site":
            return host["site_id"] == int(detail)
        if kind == "vlan":
            return host["vlan"] == int(detail)
        address = host["address"]
        return address is not None and address.version == self.networks[zone].version and address in self.networks[zone]

    def find(self, client: dict, server: dict, protocol: int, port: Optional[int]) -> Optional[PolicyRule]:
        for r in self.rules:
            if r.protocol is not None and r.protocol != protocol:
                continue
            if r.port_from is not None and (port is None or not r.port_from <= port <= r.port_to):
                continue
            if self._inside(r.src, client) and self._inside(r.dst, server):
                return r
            # Without a port nobody knows who started it.
            if port is None and self._inside(r.src, server) and self._inside(r.dst, client):
                return r
        return None
