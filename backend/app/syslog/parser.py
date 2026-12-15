import re
from datetime import datetime
from typing import Any, Optional

SEVERITY_LABELS = {
    0: "EMERG",
    1: "ALERT",
    2: "CRIT",
    3: "ERR",
    4: "WARN",
    5: "NOTICE",
    6: "INFO",
    7: "DEBUG",
}

PRI_RE = re.compile(r"^<(\d{1,3})>(.*)$")
CISCO_MNEMONIC_RE = re.compile(r"%([A-Z0-9_]+-\d-[A-Z0-9_]+):\s*(.*)$")


def parse_syslog_line(raw: str, source_ip: str = "0.0.0.0") -> dict[str, Any]:
    """Parse a raw syslog line into structured fields."""
    text = raw.strip()
    facility: Optional[int] = None
    severity: int = 6

    pri_match = PRI_RE.match(text)
    if pri_match:
        pri = int(pri_match.group(1))
        facility = pri >> 3
        severity = pri & 0x07
        text = pri_match.group(2).strip()

    mnemonic: Optional[str] = None
    message = text
    cisco_match = CISCO_MNEMONIC_RE.search(text)
    if cisco_match:
        mnemonic = cisco_match.group(1)
        message = cisco_match.group(2).strip()

    return {
        "source_ip": source_ip,
        "facility": facility,
        "severity": severity,
        "severity_label": SEVERITY_LABELS.get(severity, "INFO"),
        "mnemonic": mnemonic,
        "message": message,
        "raw_message": raw.strip(),
        "timestamp": datetime.utcnow(),
    }
