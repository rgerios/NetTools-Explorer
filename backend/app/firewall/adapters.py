"""Firewall logs of each vendor, normalized to one Event.

To support another vendor, write an Adapter and add it to ADAPTERS."""

import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

ALLOWED, BLOCKED, DETECTED = "allowed", "blocked", "detected"
PROTOCOLS = {"icmp": 1, "igmp": 2, "tcp": 6, "udp": 17, "gre": 47, "esp": 50, "ah": 51, "icmpv6": 58, "ospf": 89, "sctp": 132}

_PAIR = re.compile(r'(?:^|[\s>])([A-Za-z][\w-]*)=("(?:[^"\\]|\\.)*"|[^\s"]*)')


@dataclass
class Event:
    src_ip: str
    dst_ip: str
    action: str
    protocol: Optional[int] = None
    dst_port: Optional[int] = None
    nat_src_ip: Optional[str] = None  # only when different from the original
    nat_dst_ip: Optional[str] = None
    nat_dst_port: Optional[int] = None
    rule: Optional[str] = None
    user: Optional[str] = None
    app: Optional[str] = None
    at: Optional[datetime] = None  # naive UTC, by the clock of the firewall
    duration: float = 0  # seconds the session had lasted when it was logged


def fields(raw: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for key, value in _PAIR.findall(raw):
        if value.startswith('"'):
            value = value[1:-1].replace('\\"', '"')
        found.setdefault(key, value.strip())
    return found


def _ip(value: Optional[str]) -> Optional[str]:
    try:
        address = ipaddress.ip_address((value or "").strip("[]"))
    except ValueError:
        return None
    return None if address.is_unspecified else str(address)


def _number(value: Optional[str], top: float = float("inf")) -> Optional[int]:
    return int(value) if value and value.isascii() and value.isdigit() and len(value) <= 20 and int(value) <= top else None


def _port(value: Optional[str]) -> Optional[int]:
    return _number(value, 65535) or None


def _text(value: Optional[str], size: int = 160) -> Optional[str]:
    return (value or "").strip()[:size] or None


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class Adapter:
    vendor: str
    label: str

    def matches(self, raw: str) -> bool:
        raise NotImplementedError

    def identity(self, raw: str) -> tuple[Optional[str], Optional[str]]:
        """(name, serial number) the firewall gives to itself."""
        raise NotImplementedError

    def parse(self, raw: str, zone: ZoneInfo) -> Optional[Event]:
        """None when the message is not about traffic. `zone` applies to
        times logged without one."""
        raise NotImplementedError


class SonicWall(Adapter):
    """Enhanced Syslog format."""

    vendor, label = "sonicwall", "SonicWall"

    _SIGN = re.compile(r'\bid=\S+.*\bsn="?[0-9A-Fa-f]{8,16}\b.*\bm=\d+')
    _TRAFFIC = {16, 97, 98, 537}  # connection opened and closed, web access
    _DETECTED = {25, 82, 83, 177, 178, 179, 859, 860}  # floods and port scans
    _BLOCKED = {14, 22, 23, 27, 28, 36, 37, 38, 41, 81, 173, 174, 175, 267, 522, 523, 524, 606, 646, 647, 712, 713, 760, 797, 798, 1198, 1199}
    _BLOCKED_TEXT = re.compile(r"\b(dropped|denied|blocked|rejected)\b", re.IGNORECASE)

    def matches(self, raw):
        return bool(self._SIGN.search(raw))

    def identity(self, raw):
        return None, _text(fields(raw).get("sn"), 40)

    def _action(self, f) -> Optional[str]:
        code = _number(f.get("m"))
        done = f.get("fw_action", "").lower()
        if done == "drop" or code in self._BLOCKED:
            return BLOCKED
        if code in self._DETECTED:
            return DETECTED
        if self._BLOCKED_TEXT.search(f.get("msg", "")):
            return BLOCKED
        return ALLOWED if done == "forward" or code in self._TRAFFIC else None

    @staticmethod
    def _end(f, name) -> tuple[Optional[str], Optional[int]]:
        """ip:port:interface:hostname; IPv6 comes in a field of its own."""
        ip, _, rest = f.get(name, "").partition(":")
        if not _ip(ip) and _ip(f.get(f"{name}V6")):
            return _ip(f[f"{name}V6"]), _port(rest.split(":")[0])
        return _ip(ip), _port(rest.split(":")[0])

    def _time(self, value: str, zone: ZoneInfo) -> Optional[datetime]:
        try:
            at = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
        return at if value.endswith("UTC") else _utc(at.replace(tzinfo=zone))

    def parse(self, raw, zone):
        f = fields(raw)
        action = self._action(f)
        (src, _), (dst, port) = self._end(f, "src"), self._end(f, "dst")
        if not action or not src or not dst:
            return None
        nat_src, _ = self._end(f, "natSrc")
        nat_dst, nat_port = self._end(f, "natDst")
        name = f.get("proto", "").split("/")[0].lower()
        user = _text(f.get("usr") or f.get("user"))
        app = _text(f.get("appName"))
        return Event(
            src, dst, action, PROTOCOLS.get(name) or _number(name, 255), port,
            nat_src if nat_src != src else None,
            nat_dst if nat_dst != dst else None,
            nat_port if nat_port != port else None,
            _text(f.get("rule")),
            None if user and user.lower().startswith("unknown") else user,
            app,
            self._time(f.get("time", ""), zone),
            (_number(f.get("cdur")) or 0) / 1000,
        )


class FortiGate(Adapter):
    """Default (key=value) format, FortiOS 6 and later."""

    vendor, label = "fortigate", "FortiGate"

    _SIGN = re.compile(r'\blogid="?\d+.*\btype="?\w+')
    _BLOCKED = {"deny", "block", "blocked", "dropped", "drop", "reset", "reset_client", "reset_server", "reset_both"}
    _DETECTED = {"detected", "alert", "monitored"}

    def matches(self, raw):
        return bool(re.search(r'\bdevid="?F', raw) and self._SIGN.search(raw))

    def identity(self, raw):
        f = fields(raw)
        return _text(f.get("devname"), 120), _text(f.get("devid"), 40)

    @staticmethod
    def _time(f, zone) -> Optional[datetime]:
        epoch = _number(f.get("eventtime"))
        if epoch:
            while epoch > 1e11:  # seconds, milliseconds or nanoseconds, depending on the version
                epoch /= 1000
            return datetime(1970, 1, 1) + timedelta(seconds=epoch)
        stamp = f"{f.get('date', '')} {f.get('time', '')}"
        for text, pattern in ((f"{stamp} {f.get('tz', '')}", "%Y-%m-%d %H:%M:%S %z"), (stamp, "%Y-%m-%d %H:%M:%S")):
            try:
                at = datetime.strptime(text, pattern)
            except ValueError:
                continue
            return _utc(at if at.tzinfo else at.replace(tzinfo=zone))
        return None

    @staticmethod
    def _rule(f) -> Optional[str]:
        number, name = f.get("policyid"), f.get("policyname")
        if name:
            return _text(f"{name} (ID {number})" if number else name)
        if number == "0" and f.get("action") == "deny":
            return "Bloqueio implícito (ID 0)"
        return _text(f"ID {number}") if number else None

    def parse(self, raw, zone):
        f = fields(raw)
        src, dst = _ip(f.get("srcip")), _ip(f.get("dstip"))
        if f.get("type") not in ("traffic", "utm") or not src or not dst:
            return None
        action, utm = f.get("action", "").lower(), f.get("utmaction", "").lower()
        if action in self._BLOCKED or utm in self._BLOCKED:
            result = BLOCKED
        elif action in self._DETECTED:
            result = DETECTED
        else:
            result = ALLOWED
        port = _port(f.get("dstport"))
        nat_src, nat_dst, nat_port = _ip(f.get("transip")), _ip(f.get("tranip")), _port(f.get("tranport"))
        return Event(
            src, dst, result, _number(f.get("proto"), 255), port,
            nat_src if nat_src != src else None,
            nat_dst if nat_dst != dst else None,
            nat_port if nat_port != port else None,
            self._rule(f),
            _text(f.get("user") or f.get("unauthuser")),
            _text(f.get("app") or f.get("service")),
            self._time(f, zone),
            _number(f.get("duration"), 10**8) or 0,
        )


ADAPTERS: dict[str, Adapter] = {a.vendor: a for a in (SonicWall(), FortiGate())}


def identify(raw: str) -> Optional[Adapter]:
    return next((a for a in ADAPTERS.values() if a.matches(raw)), None)
