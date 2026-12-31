"""What every reader gives back, wherever it reads from."""

import ipaddress
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Optional

from app.remote import mac

# Placeholders that makers leave in the place of a serial number.
_NO_SERIAL = re.compile(r"^(0+|none|n/?a|not specified|not available|to be filled.*|default string|system serial number|unknown|123456789|vmware-.*)$", re.IGNORECASE)
VIRTUAL = re.compile(r"vmware|qemu|kvm|virtualbox|innotek|xen|bochs|virtual machine|openstack|amazon ec2|google compute", re.IGNORECASE)


@dataclass
class Access:
    """How to get in. Lives only while it is used: never logged."""

    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = field(default=None, repr=False)
    snmp: dict[str, Any] = field(default_factory=dict, repr=False)
    fingerprint: Optional[str] = None


@dataclass
class MachineData:
    key: str  # how the source calls it
    kind: str  # host | vm | container | server | ups | storage
    name: str
    state: str = "unknown"  # on | off | suspended | maintenance | unknown
    parent_key: Optional[str] = None
    cluster: Optional[str] = None
    hostname: Optional[str] = None
    os: Optional[str] = None
    kernel: Optional[str] = None
    virtual: Optional[bool] = None  # None = the source does not know
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    serial: Optional[str] = None
    uuid: Optional[str] = None
    cpu_model: Optional[str] = None
    cpu_count: Optional[int] = None
    cpu_pct: Optional[float] = None
    mem_total: Optional[int] = None  # bytes
    mem_used: Optional[int] = None
    uptime: Optional[int] = None  # seconds
    health: Optional[str] = None  # ok | warn | fault, in the opinion of the equipment
    annotation: Optional[str] = None
    macs: list[str] = field(default_factory=list)
    ips: list[str] = field(default_factory=list)
    disks: list[dict[str, Any]] = field(default_factory=list)  # name, total, used
    services: list[str] = field(default_factory=list)
    ports: list[int] = field(default_factory=list)
    programs: list[str] = field(default_factory=list)
    snapshots: list[dict[str, Any]] = field(default_factory=list)  # name, at
    parts: list[dict[str, Any]] = field(default_factory=list)  # group, name, state, value
    power: Optional[dict[str, Any]] = None  # nobreak
    guest_tools: Optional[str] = None  # running | stopped | missing


@dataclass
class StorageData:
    key: str
    name: str
    kind: Optional[str] = None
    total: Optional[int] = None
    used: Optional[int] = None
    shared: Optional[bool] = None
    available: Optional[bool] = None


@dataclass
class Reading:
    fingerprint: str = ""
    version: Optional[str] = None
    read_only: Optional[bool] = None  # None = it did not say
    machines: list[MachineData] = field(default_factory=list)
    storages: list[StorageData] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # what could not be read


def serial(value: Any) -> Optional[str]:
    value = value.replace("\x00", "").strip()[:120] if isinstance(value, str) else ""
    return None if not value or _NO_SERIAL.match(value) else value


def addresses(values: Iterable[Any]) -> list[str]:
    """Only the ones that belong to one machine."""
    out: dict[str, None] = {}
    for v in values:
        try:
            ip = ipaddress.ip_address(str(v).split("/")[0].split("%")[0])
        except ValueError:
            continue
        if not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast):
            out[str(ip)] = None
    return list(out)[:64]


def macs(values: Iterable[Any]) -> list[str]:
    return list(dict.fromkeys(m for v in values if (m := mac(v))))[:64]


def moment(value: Any) -> Optional[str]:
    """Naive UTC, as the rest of the application keeps it."""
    try:
        at = datetime.utcfromtimestamp(value) if isinstance(value, (int, float)) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    if at.tzinfo:
        at = (at - at.utcoffset()).replace(tzinfo=None)
    return at.replace(microsecond=0).isoformat()
