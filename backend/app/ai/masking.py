"""Swaps everything that identifies the client for fakes before a text goes to
the AI service, and swaps it back in the answer.

A Masker lives for one question. Its table never leaves this process, and is
not stored. Every text that goes out has to come from mask(): the providers
only accept the Masked type."""

import ipaddress
import re
import unicodedata
from typing import Any, Iterable, NamedTuple, Optional

from sqlalchemy.orm import Session

from app.ai.vocabulary import QUESTION, SYSLOG
from app.collectors.config_secrets import HIDDEN, hide_secrets
from app.models import (
    AppRule,
    Asset,
    Circuit,
    Contact,
    Datastore,
    Firewall,
    HostName,
    IpAddress,
    IpRange,
    KnownNetwork,
    Machine,
    MachineInfo,
    ManualTopology,
    ManualTopologyNode,
    NotificationSettings,
    PingTarget,
    PolicyRule,
    Rack,
    ServerCredential,
    ServerSource,
    Site,
    Switch,
    SwitchNeighbor,
    SwitchPort,
    User,
    Vlan,
    WifiAp,
    WifiClient,
    WifiController,
)


class Masked(str):
    """Text that went through the masker."""


class Free(str):
    """Text written by an equipment or a person: only known words stay."""


class LeakError(Exception):
    """Something that identifies the client was still in the text."""


class Name(NamedTuple):
    kind: str
    value: str
    always: bool  # masked even when made only of ordinary words


_OPEN, _CLOSE = "\ue000", "\ue001"
_MARK = re.compile(f"{_OPEN}(\\d+){_CLOSE}")
KINDS = ("SWITCH", "LOCAL", "CLIENTE", "HOST", "USUARIO", "NOMEVLAN", "APWIFI", "REDEWIFI", "NOME", "TERMO", "EMAIL", "URL", "REDE")
_TOKEN = re.compile(rf"\b(?:{'|'.join(KINDS)})-\d{{3,}}\b", re.IGNORECASE)

_URL = re.compile(r"\b[a-z][a-z0-9+.-]{1,15}://[^\s\"'<>]+", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")
_DOMAIN_USER = re.compile(r"\b[\w.-]+\\[\w.$-]+")
_MAC = re.compile(r"(?<![0-9a-z])(?:[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5,7}|[0-9a-f]{4}(?:[.:-][0-9a-f]{4}){2,3}|[0-9a-f]{12})(?![0-9a-z])", re.IGNORECASE)
_IP4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)")
_IP6 = re.compile(r"(?<![\w:.])(?=[0-9a-f:.]*:[0-9a-f:.]*:)[0-9a-f:]+(?:\d{1,3}(?:\.\d{1,3}){3})?(?![\w:])", re.IGNORECASE)
_FQDN = re.compile(r"(?<![\w.-])(?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W\d_]{2,}(?![\w-])")
_CPF = re.compile(r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-?\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-?\d{2}|\(\d{2}\)\s?\d{4,5}-?\d{4}|\d{4,5}-\d{4}|\+?\d{7,})(?!\d)")
_INTERFACE = re.compile(
    r"(?<![\w-])(?:(?:ten|twentyfive|forty|fifty|hundred|two)?gig(?:abit)?(?:ethernet|e)?|fastethernet|ethernet|eth|gi|te|tw|fo|hu|fa|po|port-?channel|vlan|vl|mgmt|management|loopback|lo|vty|console|unit|slot|port|ifindex|x|xe|ge|et|ae|wan|lan)"
    r"[ -]?\d+(?:/\d+){0,3}(?:[.:]\d+)?(?![\w/])",
    re.IGNORECASE,
)
_CHUNK = re.compile(r"[^\W_](?:[\w.'$&-]*[^\W_])?")
_PIECE = re.compile(r"[^\W_]+")
_FAKE_MAC = re.compile(r"(?<![0-9a-z:])02(?::[0-9a-f]{2}){5}(?![0-9a-z:])", re.IGNORECASE)
_FAKES = re.compile("|".join(rx.pattern for rx in (_TOKEN, _FAKE_MAC, _IP4, _IP6)), re.IGNORECASE)
_NUMBER = re.compile(r"\d{1,6}(?:ms|s|m|h|d|mb|gb|kb|g|w|c|v|bps|mbps|gbps|x)?", re.IGNORECASE)

MIN_NAME = 3  # shorter ones say nothing, and would match everywhere
FAKE_INSIDE, FAKE_OUTSIDE, FAKE_IP6 = (ipaddress.ip_network(n) for n in ("198.18.0.0/16", "198.19.0.0/16", "2001:db8::/64"))


def fold(text: str) -> str:
    """Lower case without accents, one character for each one received."""
    out = []
    for c in text:
        base = unicodedata.normalize("NFD", c)[0].lower()
        out.append(base if len(base) == 1 else c)
    return "".join(out)


def _ordinary(text: str, words: frozenset) -> bool:
    return all(p in words or _NUMBER.fullmatch(p) for p in _PIECE.findall(fold(text)))


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def known_names(db: Session) -> list[Name]:
    """Every name registered or seen that can point to the client."""
    names: list[Name] = []

    def add(kind: str, values: Iterable[Any], always: bool = False) -> None:
        names.extend(Name(kind, str(v), always) for v in values if v)

    def columns(*cols) -> Iterable[Any]:
        for col in cols:
            yield from (v for (v,) in db.query(col).filter(col.isnot(None)).distinct())

    add("SWITCH", columns(Switch.name, Switch.hostname), True)
    add("LOCAL", columns(Site.name, WifiAp.site), True)
    add("APWIFI", columns(WifiAp.name), True)
    add("REDEWIFI", columns(WifiClient.ssid), True)
    add("HOST", columns(WifiClient.name, WifiController.name, WifiController.host), True)
    add("USUARIO", columns(WifiController.username))
    add("CLIENTE", columns(NotificationSettings.client_name), True)
    add("USUARIO", columns(User.username, Switch.username))
    add("HOST", columns(SwitchPort.connected_device_name, SwitchPort.uplink_remote_device, SwitchNeighbor.remote_device, HostName.name, IpAddress.name, PingTarget.name, PingTarget.address, Firewall.name), True)
    add("HOST", columns(Asset.name, Rack.name), True)
    add("NOME", columns(Circuit.cid, Circuit.provider, Contact.name, Contact.company, Asset.serial, Asset.replaced_serial, Asset.asset_tag), True)
    add("HOST", columns(Machine.name, Machine.hostname, Machine.cluster, ServerSource.name, ServerSource.host, Datastore.name), True)
    add("USUARIO", columns(ServerCredential.username, MachineInfo.owner))
    add("NOME", columns(Machine.serial, MachineInfo.application, MachineInfo.sectors), True)
    add("REDE", columns(KnownNetwork.name, IpRange.name), True)
    add("NOMEVLAN", columns(Vlan.name))
    add("NOME", columns(Switch.serial_number, Firewall.serial, SwitchPort.description, Site.description, AppRule.name, PolicyRule.name, ManualTopology.name, ManualTopologyNode.label))
    return names


class Masker:
    def __init__(self, names: Iterable[Name] = ()):
        self.real: list[str] = []  # by the number inside a mark
        self.fake: list[str] = []
        self._ids: dict[tuple[str, str], int] = {}
        self._count: dict[str, int] = {}
        self._back: dict[str, str] = {}
        self._names: dict[str, list[tuple[str, str]]] = {}  # first word -> [(folded name, kind)], longest first
        self._parts: set[str] = set()  # words of the names, for who types only a part
        seen = set()
        for kind, value, always in names:
            folded = fold(unicodedata.normalize("NFC", value)).strip()
            words = re.findall(r"\w+", folded)
            if not words or _is_ip(folded):
                continue
            folded = folded[folded.index(words[0]): folded.rindex(words[-1]) + len(words[-1])]
            if len(folded) < MIN_NAME or folded.isdigit() or folded in seen or not always and _ordinary(folded, SYSLOG):
                continue
            seen.add(folded)
            self._names.setdefault(words[0], []).append((folded, kind))
            if kind in ("SWITCH", "LOCAL", "CLIENTE", "HOST", "APWIFI", "REDEWIFI"):
                self._parts.update(p for p in _PIECE.findall(folded) if len(p) >= MIN_NAME and p not in QUESTION and not p.isdigit())
        for group in self._names.values():
            group.sort(key=lambda n: -len(n[0]))

    # --- fakes ---

    def _new_fake(self, kind: str, value: str) -> str:
        n = self._count[kind] = self._count.get(kind, 0) + 1
        if kind == "MAC":
            return ":".join(f"{n:012x}"[i: i + 2] for i in range(0, 12, 2)).replace("00", "02", 1)
        if kind in ("inside", "outside", "ip6"):
            net = {"inside": FAKE_INSIDE, "outside": FAKE_OUTSIDE, "ip6": FAKE_IP6}[kind]
            if n >= net.num_addresses - 1:
                raise LeakError("endereços demais em uma pergunta")
            return str(net[n])
        return f"{kind}-{n:03d}"

    def _mark(self, kind: str, value: str) -> str:
        """The placeholder of a value, the same for every way of writing it."""
        key = fold(value)
        if kind == "MAC":
            key = re.sub(r"[^0-9a-f]", "", key)
        n = self._ids.get((kind, key))
        if n is None:
            n = self._ids[(kind, key)] = len(self.real)
            self.real.append(value)
            self.fake.append(self._new_fake(kind, value))
            self._back[self.fake[n].lower()] = value
        return f"{_OPEN}{n}{_CLOSE}"

    def _ip(self, m: re.Match) -> str:
        try:
            address = ipaddress.ip_address(m.group(0))
        except ValueError:
            # Not an address, but close enough not to go out as it is.
            return self._mark("TERMO", m.group(0)) if "." in m.group(0) else m.group(0)
        if address.is_loopback or address.is_unspecified or m.group(0) in ("255.255.255.255",):
            return m.group(0)
        return self._mark("ip6" if address.version == 6 else "outside" if address.is_global else "inside", m.group(0))

    # --- the stages ---

    def _patterns(self, text: str) -> str:
        for rx, kind in ((_TOKEN, "TERMO"), (_URL, "URL"), (_EMAIL, "EMAIL"), (_DOMAIN_USER, "USUARIO")):
            text = rx.sub(lambda m, k=kind: self._mark(k, m.group(0)), text)
        text = _IP6.sub(self._ip, text)  # before the MACs, that would match a piece of it
        text = _MAC.sub(lambda m: self._mark("MAC", m.group(0)), text)
        text = _IP4.sub(self._ip, text)
        return text

    def _find_names(self, text: str) -> Iterable[tuple[int, int, str]]:
        low, end = fold(text), 0
        for m in re.finditer(r"\w+", low):
            if m.start() < end:
                continue
            # A name can start in the middle of a word joined by "_".
            for start in [m.start()] + [m.start() + i + 1 for i, c in enumerate(m.group(0)) if c == "_"]:
                first = re.match(r"\w+", low[start:])
                candidates = self._names.get(first.group(0), []) if first else []
                if not candidates and first and "_" in first.group(0):
                    candidates = self._names.get(first.group(0).split("_")[0], [])
                hit = next((c for c in candidates if low.startswith(c[0], start) and not low[start + len(c[0]): start + len(c[0]) + 1].isalnum()), None)
                if hit and start >= end:
                    end = start + len(hit[0])
                    yield start, end, hit[1]

    def _known(self, text: str) -> str:
        out, last = [], 0
        for start, end, kind in self._find_names(text):
            out += text[last:start], self._mark(kind, text[start:end])
            last = end
        return "".join(out) + text[last:]

    def _outside_marks(self, text: str, rx: re.Pattern, change) -> str:
        """Applies to what is not masked yet."""
        parts = re.split(f"({_OPEN}\\d+{_CLOSE})", text)
        return "".join(p if i % 2 else rx.sub(change, p) for i, p in enumerate(parts))

    def _words(self, text: str, keep) -> str:
        spans: list[tuple[int, int]] = []

        def change(m: re.Match) -> str:
            return m.group(0) if keep(m, spans) else self._mark("TERMO", m.group(0))

        parts, out = re.split(f"({_OPEN}\\d+{_CLOSE})", text), []
        for i, part in enumerate(parts):
            if i % 2:
                out.append(part)
                continue
            spans = [m.span() for m in _INTERFACE.finditer(part)]
            out.append(_CHUNK.sub(change, part))
        return "".join(out)

    def _finish(self, text: str) -> Masked:
        self._check(text)
        return Masked(_MARK.sub(lambda m: self.fake[int(m.group(1))], text))

    def _check(self, text: str) -> None:
        """The last look, at what stayed as it was. Stops the sending."""
        rest = _MARK.sub(" | ", text)
        if _OPEN in rest or _CLOSE in rest or next(iter(self._find_names(rest)), None):
            raise LeakError("nome conhecido no texto")
        for rx in (_EMAIL, _MAC, _URL):
            if rx.search(rest):
                raise LeakError("endereço no texto")
        for m in _IP4.finditer(rest):
            if _is_ip(m.group(0)) and not ipaddress.ip_address(m.group(0)).is_loopback and m.group(0) not in ("0.0.0.0", "255.255.255.255"):
                raise LeakError("endereço no texto")

    @staticmethod
    def _clean(text: str) -> str:
        return unicodedata.normalize("NFC", text).replace(_OPEN, "").replace(_CLOSE, "")

    # --- what the rest of the application uses ---

    def text(self, value: str) -> Masked:
        """Text of this application, with names and addresses inside."""
        marked = self._patterns(self._clean(value))
        marked = self._known(marked)
        marked = self._outside_marks(marked, _FQDN, lambda m: self._mark("HOST", m.group(0)))
        return self._finish(marked)

    def free(self, value: str) -> Masked:
        """Log text: hides secrets for good, and masks the unknown words."""
        marked = self._patterns(self._clean("\n".join(hide_secrets(value.splitlines()))).replace(HIDDEN, "***"))
        marked = self._outside_marks(self._known(marked), _FQDN, lambda m: self._mark("HOST", m.group(0)))
        marked = self._outside_marks(marked, _CPF, lambda m: self._mark("TERMO", m.group(0)))

        def keep(m: re.Match, interfaces: list) -> bool:
            return _ordinary(m.group(0), SYSLOG) or any(a <= m.start() and m.end() <= b for a, b in interfaces)

        return self._finish(self._words(marked, keep))

    def question(self, value: str) -> Masked:
        """What a person typed: masks what looks like a name, a code or a
        part of a known name. Ordinary words have to stay, or nobody would
        understand the question."""
        marked = self._patterns(self._clean("\n".join(hide_secrets(value.splitlines()))).replace(HIDDEN, "***"))
        marked = self._outside_marks(self._known(marked), _FQDN, lambda m: self._mark("HOST", m.group(0)))
        marked = self._outside_marks(marked, _CPF, lambda m: self._mark("TERMO", m.group(0)))

        def keep(m: re.Match, interfaces: list) -> bool:
            word, pieces = m.group(0), _PIECE.findall(fold(m.group(0)))
            if any(a <= m.start() and m.end() <= b for a, b in interfaces) or _ordinary(word, QUESTION):
                return True
            coded = any(c.isdigit() for c in word) or word != word.lower()
            return not coded and not any(p in self._parts for p in pieces)

        return self._finish(self._words(marked, keep))

    def value(self, data: Any) -> Any:
        """A result of a query, with every text in it masked. Keys are written
        in this code, so they stay."""
        if isinstance(data, Masked):
            return data
        if isinstance(data, Free):
            return self.free(data)
        if isinstance(data, str):
            return self.text(data)
        if isinstance(data, dict):
            return {k: self.value(v) for k, v in data.items()}
        if isinstance(data, (list, tuple)):
            return [self.value(v) for v in data]
        if data is None or isinstance(data, (bool, int, float)):
            return data
        return self.text(str(data))

    def unmask(self, text: str) -> str:
        """Puts the real values back. A fake that was never given, which the
        AI made up, is said to be so instead of passing for real."""
        def real(m: re.Match) -> str:
            found = m.group(0)
            if known := self._back.get(found.lower()):
                return known
            if _TOKEN.fullmatch(found):
                return "(não identificado)"
            if not _is_ip(found):
                return "(MAC não identificado)" if _FAKE_MAC.fullmatch(found) else found
            ip = ipaddress.ip_address(found)
            made_up = any(ip.version == net.version and ip in net for net in (FAKE_INSIDE, FAKE_OUTSIDE, FAKE_IP6))
            return "(IP não identificado)" if made_up else found

        # One pass, so a real value is never taken for a fake one.
        return _FAKES.sub(real, text)

    def unmask_argument(self, value: Optional[str]) -> Optional[str]:
        return self.unmask(value).strip() if value else None
