"""Counters of a port, read from the vendor's text, and commands for a person
to run. Nothing here is sent to the equipment."""

import re
from typing import Any, Optional

from app.collectors.vendor_profiles import get_vendor_profile
from app.models import SwitchPort

_COUNTERS = {
    "in_packets": r"(\d+) packets input|(\d+) input packets",
    "out_packets": r"(\d+) packets output|(\d+) output packets",
    "input_errors": r"(\d+) input errors?\b",
    "crc_errors": r"(\d+) CRC\b|FCS Errors:\s*(\d+)",
    "output_drops": r"Total output drops:\s*(\d+)|(\d+) output discards?\b",
    "collisions": r"(\d+) collisions?\b",
}
VENDORS = {"cisco_ios": "Cisco IOS", "cisco_nxos": "Cisco NX-OS", "dell_os6": "Dell OS6", "dell_os10": "Dell OS10", "dell_powerconnect": "Dell PowerConnect"}


def parse_counters(output: str) -> Optional[dict[str, Optional[int]]]:
    """What the text has; None for each counter it does not have."""
    out = {}
    for name, rule in _COUNTERS.items():
        m = re.search(rule, output, re.IGNORECASE)
        out[name] = int(next(g for g in m.groups() if g)) if m else None
    return out if any(v is not None for v in out.values()) else None


def commands(vendor: str, port: SwitchPort) -> dict[str, Any]:
    p, edge = port.name, "spanning-tree port type edge" if vendor in ("cisco_nxos", "dell_os10") else "spanning-tree portfast"
    enter, blocks = "configure" if vendor == "dell_os6" else "configure terminal", []
    inside = lambda *lines: "\n".join([enter, f"interface {p}", *(f" {x}" for x in lines), "end"])  # noqa: E731
    if vendor == "dell_powerconnect":
        # The way to change a port was not checked in every generation.
        blocks.append(("show", "Consultar a porta", "Só mostra informações.", get_vendor_profile(vendor).interface_detail_cmd(p)))
    elif vendor in VENDORS:
        blocks.append(("show", "Consultar a porta", "Só mostra informações.", f"show interfaces {p}\nshow interfaces status" if vendor not in ("cisco_nxos", "dell_os10") else f"show interface {p}\nshow interface status"))
        if port.status == "err-disabled":
            blocks.append(("recover", "Recuperar porta em err-disabled", "Descubra a causa antes, ou ela será bloqueada de novo.", inside("shutdown", "no shutdown")))
        if "half" in (port.duplex or ""):
            blocks.append(("duplex", "Voltar à negociação automática", "A porta está em half-duplex. Confira também o cabo e o outro lado.", inside("speed auto", "duplex auto")))
        if port.port_type == "access" and not port.is_uplink:
            # The OS6 has the BPDU protection somewhere else, not checked.
            guard = [] if vendor == "dell_os6" else ["spanning-tree bpduguard enable"]
            blocks.append(("edge", "Tratar como porta de borda", "Só em porta de usuário, nunca em ligação entre switches.", inside(edge, *guard)))
        if port.status != "err-disabled":
            blocks.append(("bounce", "Reiniciar a porta", "Derruba quem está ligado nela por alguns segundos.", inside("shutdown", "no shutdown")))
    return {"vendor_label": VENDORS.get(vendor, vendor), "blocks": [dict(zip(("id", "title", "why", "commands"), b)) for b in blocks]}
