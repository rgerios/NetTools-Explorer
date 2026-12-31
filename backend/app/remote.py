"""HTTPS to equipment with its own certificate, and the care with what it
answers: every field may be missing or change of type."""

import hashlib
import http.client
import json
import math
import re
import ssl
from typing import Any, Optional

TIMEOUT = 20
MAX_BODY = 64 * 1024 * 1024


class RemoteError(Exception):
    """The message is shown to the person."""


class LoginError(RemoteError):
    """Trying again would only lock the user out."""


class CertificateChanged(RemoteError):
    pass


CHANGED = "O certificado mudou. A senha não foi enviada. Se a troca foi feita por vocês, aceite o novo certificado."


class Pinned(http.client.HTTPSConnection):
    """Self-signed certificates are the rule here. The first one seen is kept,
    and nothing is sent to a server that shows another."""

    def __init__(self, host: str, port: int, fingerprint: Optional[str], timeout: float = TIMEOUT):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        super().__init__(host, port, timeout=timeout, context=context)
        self.fingerprint = fingerprint

    def connect(self) -> None:
        super().connect()
        seen = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
        if self.fingerprint and seen != self.fingerprint:
            self.close()
            raise CertificateChanged(CHANGED)
        self.fingerprint = seen


class Link:
    """One HTTPS connection, with errors a person understands."""

    def __init__(self, host: str, port: int, fingerprint: Optional[str] = None, timeout: float = TIMEOUT):
        self._http = Pinned(host, port, fingerprint, timeout)

    @property
    def fingerprint(self) -> str:
        return self._http.fingerprint or ""

    def send(self, method: str, path: str, body: Optional[bytes] = None, headers: Optional[dict[str, str]] = None) -> tuple[int, bytes, list[tuple[str, str]]]:
        try:
            self._http.request(method, path, body, {"User-Agent": "DCTools", **(headers or {})})
            res = self._http.getresponse()
            content = res.read(MAX_BODY + 1)
        except (OSError, http.client.HTTPException) as exc:
            self._http.close()
            if isinstance(exc, TimeoutError):
                raise RemoteError("O endereço não respondeu a tempo.") from exc
            if isinstance(exc, ConnectionRefusedError):
                raise RemoteError("O endereço recusou a conexão. Confira a porta.") from exc
            if isinstance(exc, ssl.SSLError):
                raise RemoteError("A porta não respondeu como HTTPS. Confira a porta.") from exc
            raise RemoteError("Sem conexão. Confira o endereço e o firewall.") from exc
        if len(content) > MAX_BODY:
            self._http.close()
            raise RemoteError("Resposta grande demais.")
        return res.status, content, res.getheaders()

    def close(self) -> None:
        self._http.close()


# --- fields that may come in any way ---


def num(value: Any, low: float = 0, high: float = 1e18) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and low <= n <= high else None


def integer(value: Any, low: int = 0, high: int = 2**62) -> Optional[int]:
    n = num(value, low, high)
    return None if n is None else int(n)


def text(value: Any, size: int = 120) -> Optional[str]:
    # PostgreSQL refuses the NUL character.
    return (value.replace("\x00", "").strip()[:size] or None) if isinstance(value, str) else None


def mac(value: Any) -> Optional[str]:
    digits = re.sub(r"[^0-9a-f]", "", value.lower()) if isinstance(value, str) else ""
    return digits if len(digits) == 12 and digits != "0" * 12 else None


def rows(value: Any) -> list[dict]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def parse_json(content: bytes) -> dict:
    try:
        return mapping(json.loads(content))
    except ValueError:
        return {}


def percent(used: Optional[float], total: Optional[float]) -> Optional[float]:
    return round(min(100.0, 100 * used / total), 1) if used is not None and total else None
