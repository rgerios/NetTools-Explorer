import re
from typing import Iterable, Optional

from app.models import Switch

_HEADER_FALLBACK_CHARS = 80


def _header(raw: str) -> str:
    # Only the header names the sender. The body often names *other* devices
    # (CDP/LLDP neighbor messages), which must not capture the association.
    head, sep, _ = raw.partition("%")
    return head if sep else raw[:_HEADER_FALLBACK_CHARS]


def match_switch_by_hostname(switches: Iterable[Switch], raw: str) -> Optional[Switch]:
    """Find the switch whose hostname or name appears in the syslog header.
    The longest match wins, so SW-CORE-01 never captures SW-CORE-01-B's logs."""
    header = _header(raw)
    best: Optional[Switch] = None
    best_len = 0
    for sw in switches:
        for candidate in (sw.hostname, sw.name):
            if not candidate or len(candidate) <= best_len:
                continue
            if re.search(rf"(?<![\w-]){re.escape(candidate)}(?![\w-])", header, re.IGNORECASE):
                best, best_len = sw, len(candidate)
    return best
