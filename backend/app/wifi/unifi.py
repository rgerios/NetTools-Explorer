"""Reads a UniFi Network controller, the classic one or on UniFi OS.

Uses the API behind the controller's own screens, which has no contract: every
field may be missing or change of type. Besides the login and logout, only GET
is sent."""

import hashlib
import http.client
import json
import math
import re
import ssl
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import quote

TIMEOUT = 20
MAX_BODY = 64 * 1024 * 1024
BANDS = {"ng": "2.4", "na": "5", "6e": "6"}
# The other numbers are steps of the adoption, or unknown.
STATES = {0: "offline", 1: "online", 4: "updating", 5: "updating", 6: "offline", 7: "updating", 11: "isolated"}


class UnifiError(Exception):
    """The message is shown to the person."""


class LoginError(UnifiError):
    """Trying again would only lock the user out."""


class TooManyLogins(UnifiError):
    """Has to rest before the next try."""


class CertificateChanged(UnifiError):
    pass


class _Expired(Exception):
    pass


class _Pinned(http.client.HTTPSConnection):
    """Controllers come with a self-signed certificate. The first one seen is
    kept, and nothing is sent to a server that shows another."""

    def __init__(self, host: str, port: int, fingerprint: Optional[str]):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        super().__init__(host, port, timeout=TIMEOUT, context=context)
        self.fingerprint = fingerprint

    def connect(self) -> None:
        super().connect()
        seen = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
        if self.fingerprint and seen != self.fingerprint:
            self.close()
            raise CertificateChanged("O certificado do controlador mudou. A senha não foi enviada. Se a troca foi feita por vocês, aceite o novo certificado.")
        self.fingerprint = seen


@dataclass
class Radio:
    band: str
    channel: Optional[int]
    width: Optional[int]
    clients: Optional[int]
    busy_pct: Optional[float]
    retries_pct: Optional[float]
    satisfaction: Optional[int]


@dataclass
class Ap:
    mac: str
    name: str
    site: str
    model: Optional[str]
    version: Optional[str]
    ip: Optional[str]
    state: str
    uptime: Optional[int]
    last_seen: Optional[int]  # epoch
    clients: Optional[int]
    satisfaction: Optional[int]
    cpu_pct: Optional[float]
    mem_pct: Optional[float]
    mesh: bool
    parent_mac: Optional[str]
    radios: list[Radio]


@dataclass
class Station:
    mac: str
    ap_mac: str
    name: Optional[str]
    ip: Optional[str]
    ssid: Optional[str]
    band: Optional[str]
    channel: Optional[int]
    signal: Optional[int]
    vlan: Optional[int]
    satisfaction: Optional[int]
    uptime: Optional[int]


@dataclass
class Snapshot:
    version: Optional[str]
    read_only: Optional[bool]  # None = the controller did not say
    fingerprint: str
    aps: list[Ap] = field(default_factory=list)
    stations: Optional[list[Station]] = None  # None = could not be read


# --- fields that may come in any way ---


def _num(value: Any, low: float, high: float) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and low <= n <= high else None


def _int(value: Any, low: int = 0, high: int = 2**31 - 1) -> Optional[int]:
    n = _num(value, low, high)
    return None if n is None else int(n)


def _text(value: Any, size: int = 120) -> Optional[str]:
    # PostgreSQL refuses the NUL character.
    return (value.replace("\x00", "").strip()[:size] or None) if isinstance(value, str) else None


def _mac(value: Any) -> Optional[str]:
    digits = re.sub(r"[^0-9a-f]", "", value.lower()) if isinstance(value, str) else ""
    return digits if len(digits) == 12 else None


def _rows(value: Any) -> list[dict]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _satisfaction(value: Any) -> Optional[int]:
    return _int(value, 0, 100)  # -1 when there is no client


def parse_radios(d: dict) -> list[Radio]:
    setup = {r.get("name") or r.get("radio"): r for r in _rows(d.get("radio_table"))}
    out: dict[str, Radio] = {}
    for r in _rows(d.get("radio_table_stats")):
        own = setup.get(r.get("name") or r.get("radio"), {})
        band = BANDS.get(r.get("radio") or own.get("radio"))
        if band is None or band in out:
            continue
        sent, again = _num(r.get("tx_packets"), 0, 1e18), _num(r.get("tx_retries"), 0, 1e18)
        out[band] = Radio(
            band, _int(r.get("channel"), 1, 300), _int(own.get("ht"), 5, 640), _int(r.get("num_sta")), _num(r.get("cu_total"), 0, 100),
            round(100 * again / (sent + again), 1) if sent and again is not None else None, _satisfaction(r.get("satisfaction")),
        )
    return [out[b] for b in sorted(out, key=float)]


def parse_ap(d: dict, site: str) -> Optional[Ap]:
    mac = _mac(d.get("mac"))
    if mac is None or d.get("type") != "uap" or d.get("adopted") is False:
        return None
    system, up = _dict(d.get("system-stats")), _dict(d.get("uplink")) or _dict(d.get("last_uplink"))
    state = "disabled" if d.get("disabled") is True else STATES.get(_int(d.get("state")), "other")
    clients = _int(d.get("num_sta"))
    return Ap(
        mac=mac, name=_text(d.get("name")) or ":".join(re.findall("..", mac)), site=site, model=_text(d.get("model"), 64), version=_text(d.get("version"), 64), ip=_text(d.get("ip"), 45),
        state=state, uptime=_int(d.get("uptime")), last_seen=_int(d.get("last_seen")), clients=clients, satisfaction=_satisfaction(d.get("satisfaction")),
        cpu_pct=_num(system.get("cpu"), 0, 100), mem_pct=_num(system.get("mem"), 0, 100),
        mesh=up.get("type") == "wireless", parent_mac=_mac(up.get("uplink_mac")), radios=parse_radios(d),
    )


def parse_station(d: dict) -> Optional[Station]:
    mac, ap = _mac(d.get("mac")), _mac(d.get("ap_mac"))
    if mac is None or ap is None or d.get("is_wired") is True:
        return None
    return Station(
        mac=mac, ap_mac=ap, name=_text(d.get("name")) or _text(d.get("hostname")), ip=_text(d.get("ip"), 45), ssid=_text(d.get("essid"), 64), band=BANDS.get(d.get("radio")),
        channel=_int(d.get("channel"), 1, 300), signal=_int(d.get("signal"), -120, -1), vlan=_int(d.get("vlan"), 1, 4094),
        satisfaction=_satisfaction(d.get("satisfaction")), uptime=_int(d.get("uptime")),
    )


# --- the connection ---


class Controller:
    """One logged-in controller. Keeps the session between readings, since
    UniFi OS limits how often one can log in."""

    def __init__(self, host: str, port: int, username: str, password: str, fingerprint: Optional[str] = None):
        self.username, self.password = username, password
        self._link = _Pinned(host, port, fingerprint)
        self._cookies: dict[str, str] = {}
        self._csrf: Optional[str] = None
        self._os: Optional[bool] = None

    def _send(self, method: str, path: str, body: Optional[dict] = None) -> tuple[int, bytes]:
        headers = {"Accept": "application/json", "User-Agent": "NetTools"}
        if self._cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
        if self._csrf:
            headers["X-CSRF-Token"] = self._csrf
        data = json.dumps(body).encode() if body is not None else None
        if data:
            headers["Content-Type"] = "application/json"
        try:
            self._link.request(method, path, data, headers)
            res = self._link.getresponse()
            content = res.read(MAX_BODY + 1)
        except (OSError, http.client.HTTPException) as exc:
            self._link.close()
            if isinstance(exc, TimeoutError):
                raise UnifiError("O controlador não respondeu a tempo.") from exc
            if isinstance(exc, ConnectionRefusedError):
                raise UnifiError("O controlador recusou a conexão. Confira a porta.") from exc
            if isinstance(exc, ssl.SSLError):
                raise UnifiError("A porta não respondeu como HTTPS. Confira a porta.") from exc
            raise UnifiError("Sem conexão com o controlador. Confira o endereço e o firewall.") from exc
        if len(content) > MAX_BODY:
            self._link.close()
            raise UnifiError("Resposta grande demais do controlador.")
        for name, value in res.getheaders():
            if name.lower() == "set-cookie":
                key, _, rest = value.partition("=")
                self._cookies[key.strip()] = rest.split(";", 1)[0]
            elif name.lower() in ("x-csrf-token", "x-updated-csrf-token"):
                self._csrf = value
        return res.status, content

    @staticmethod
    def _json(content: bytes) -> dict:
        try:
            return _dict(json.loads(content))
        except ValueError:
            return {}

    def _login(self) -> None:
        self._cookies, self._csrf = {}, None
        if self._os is None:
            status, page = self._send("GET", "/")
            self._os = status == 200 and b"/manage/" not in page[:20_000]
        credentials = {"username": self.username, "password": self.password}
        for _ in range(2):
            status, content = self._send("POST", "/api/auth/login" if self._os else "/api/login", credentials)
            if status != 404:
                break
            self._os = not self._os
        data = self._json(content)
        reason = str(_dict(data.get("meta")).get("msg") or data.get("code") or "")
        if status == 429 or "LIMIT" in reason.upper():
            raise TooManyLogins("O controlador bloqueou o login por excesso de tentativas. Nova tentativa em 10 minutos.")
        if status == 499 or "2fa" in reason.lower():
            raise LoginError("Este usuário pede verificação em duas etapas. Crie um usuário local só de leitura para a aplicação.")
        if status in (400, 401, 403):
            raise LoginError("Usuário ou senha recusados pelo controlador.")
        if status != 200:
            self._os = None
            raise UnifiError(f"O endereço não respondeu como um controlador UniFi (HTTP {status}).")

    def _get(self, path: str) -> list[dict]:
        status, content = self._send("GET", ("/proxy/network" if self._os else "") + path)
        data = self._json(content)
        reason = str(_dict(data.get("meta")).get("msg") or "")
        if status == 401 or reason == "api.err.LoginRequired":
            raise _Expired
        if status == 403 or reason == "api.err.NoPermission":
            raise UnifiError("O usuário não tem permissão para ler este controlador.")
        if status != 200 or not isinstance(data.get("data"), list):
            raise UnifiError(f"Resposta inesperada do controlador (HTTP {status}). A versão pode ter mudado a API.")
        return _rows(data["data"])

    def read(self) -> Snapshot:
        try:
            return self._read_logged_in()
        finally:
            self._link.close()  # the login stays; an idle connection would not

    def _read_logged_in(self) -> Snapshot:
        if self._cookies:
            try:
                return self._read()
            except _Expired:
                pass
        self._login()
        try:
            return self._read()
        except _Expired:
            raise UnifiError("O controlador aceitou o login, mas recusou a leitura.")

    def _read(self) -> Snapshot:
        sites = self._get("/api/self/sites")
        roles = {s.get("role") for s in sites if isinstance(s.get("role"), str)}
        out = Snapshot(None, roles == {"readonly"} if roles else None, self._link.fingerprint or "", stations=[])
        for site in sites:
            key, label = _text(site.get("name")), _text(site.get("desc"))
            if not key:
                continue
            base = f"/api/s/{quote(key, safe='')}/stat"
            # One site missing would look like its access points were removed.
            out.aps += [ap for d in self._get(f"{base}/device") if (ap := parse_ap(d, label or key))]
            try:
                if out.stations is not None:
                    out.stations += [st for d in self._get(f"{base}/sta") if (st := parse_station(d))]
            except UnifiError:
                out.stations = None
            try:
                if out.version is None:
                    out.version = next((_text(d.get("version"), 32) for d in self._get(f"{base}/sysinfo")), None)
            except UnifiError:
                pass
        return out

    def close(self) -> None:
        """Ends the session there. Never fails."""
        try:
            if self._cookies:
                self._send("POST", "/api/auth/logout" if self._os else "/api/logout", {})
        except UnifiError:
            pass
        self._cookies = {}
        self._link.close()
