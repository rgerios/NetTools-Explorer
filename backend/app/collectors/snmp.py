"""Reads a switch over SNMP v2c or v3. Only GET and GETBULK: this module has
no way to write, and the switch needs a read-only community or user."""

import asyncio
from dataclasses import dataclass
from typing import Any, Optional

from pysnmp.hlapi.v3arch import asyncio as api
from pysnmp.proto import errind, rfc1902, rfc1905

from app.crypto import decrypt_saved
from app.models import Switch

TIMEOUT = 3
RETRIES = 1
BULK = 25
MAX_ROWS = 20_000  # of one table
MAX_SECONDS = 120  # of one switch

AUTH = {
    "md5": api.USM_AUTH_HMAC96_MD5,
    "sha": api.USM_AUTH_HMAC96_SHA,
    "sha256": api.USM_AUTH_HMAC192_SHA256,
    "sha512": api.USM_AUTH_HMAC384_SHA512,
}
PRIV = {"des": api.USM_PRIV_CBC56_DES, "aes": api.USM_PRIV_CFB128_AES, "aes256": api.USM_PRIV_CFB256_AES}

Oid = tuple[int, ...]


class SnmpError(RuntimeError):
    pass


@dataclass(frozen=True)
class Access:
    host: str
    version: str  # 2c | 3
    port: int = 161
    community: Optional[str] = None
    username: Optional[str] = None
    auth_protocol: Optional[str] = None
    auth_password: Optional[str] = None
    priv_protocol: Optional[str] = None
    priv_password: Optional[str] = None


def access_of(sw: Switch) -> Access:
    saved = {k: decrypt_saved(v) if v else None for k, v in (("community", sw.snmp_community), ("auth_password", sw.snmp_auth_password), ("priv_password", sw.snmp_priv_password))}
    return Access(
        host=sw.ip_address, version=sw.snmp_version, port=sw.snmp_port or 161, username=sw.snmp_username,
        auth_protocol=sw.snmp_auth_protocol, priv_protocol=sw.snmp_priv_protocol, **saved,
    )


def oid(text: str) -> Oid:
    return tuple(int(p) for p in text.split("."))


def _plain(value: Any) -> Any:
    if isinstance(value, (rfc1905.NoSuchObject, rfc1905.NoSuchInstance, rfc1905.EndOfMibView)):
        return None
    if isinstance(value, rfc1902.IpAddress):
        return ".".join(str(b) for b in bytes(value))
    if isinstance(value, rfc1902.ObjectIdentifier):
        return tuple(value)
    try:
        return bytes(value) if isinstance(value, rfc1902.OctetString) else int(value)
    except (TypeError, ValueError):
        return None


def _explain(error: Any, access: Access) -> str:
    if isinstance(error, errind.RequestTimedOut):
        if access.version == "3":
            return "o switch não respondeu. Confira se o SNMP está ligado, se ele aceita o IP deste servidor, a porta UDP e a senha de criptografia"
        return "o switch não respondeu. Confira a community, se o SNMP está ligado, se ele aceita o IP deste servidor e a porta UDP"
    known = {
        "UnknownUserName": "o switch não conhece este usuário SNMP",
        "WrongDigest": "senha ou protocolo de autenticação incorretos",
        "UnsupportedSecurityLevel": "o usuário existe, mas o switch exige outro nível de segurança (autenticação ou criptografia)",
        "UnsupportedSecLevel": "o usuário existe, mas o switch exige outro nível de segurança (autenticação ou criptografia)",
        "AuthorizationError": "o usuário não tem permissão de leitura",
        "DecryptionError": "senha ou protocolo de criptografia incorretos",
        "NotInTimeWindow": "o relógio SNMP do switch não confere. Tente de novo em instantes",
    }
    return known.get(type(error).__name__, str(error))


class Session:
    def __init__(self, access: Access):
        self.access = access
        self.engine = api.SnmpEngine()
        self.context = api.ContextData()
        if access.version == "3":
            self.auth = api.UsmUserData(
                access.username, authKey=access.auth_password or None, privKey=access.priv_password or None,
                authProtocol=AUTH[access.auth_protocol] if access.auth_protocol else api.USM_AUTH_NONE,
                privProtocol=PRIV[access.priv_protocol] if access.priv_protocol else api.USM_PRIV_NONE,
            )
        else:
            self.auth = api.CommunityData(access.community, mpModel=1)

    async def __aenter__(self) -> "Session":
        kind = api.Udp6TransportTarget if ":" in self.access.host else api.UdpTransportTarget
        try:
            self.target = await kind.create((self.access.host, self.access.port), timeout=TIMEOUT, retries=RETRIES)
        except Exception as exc:
            self.engine.close_dispatcher()
            raise SnmpError(f"o endereço {self.access.host} não pôde ser usado: {exc}") from exc
        return self

    async def __aexit__(self, *_: Any) -> None:
        self.engine.close_dispatcher()

    @staticmethod
    def _name(o: Oid) -> Any:
        return api.ObjectType(api.ObjectIdentity(o))

    async def get(self, *oids: Oid) -> list[Any]:
        error, status, _, binds = await api.get_cmd(self.engine, self.auth, self.target, self.context, *map(self._name, oids), lookupMib=False)
        if error:
            raise SnmpError(_explain(error, self.access))
        if status and status.prettyPrint() in ("authorizationError", "noAccess"):
            raise SnmpError("o switch recusou a leitura. Confira a permissão do usuário e se ele exige criptografia")
        if status and int(status):
            raise SnmpError(f"o switch recusou a leitura ({status.prettyPrint()})")
        return [_plain(b[1]) for b in binds]

    async def walk(self, base: Oid) -> dict[Oid, Any]:
        """Rows under base, by the rest of their identifier."""
        rows: dict[Oid, Any] = {}
        at = base
        while len(rows) < MAX_ROWS:
            error, status, _, binds = await api.bulk_cmd(self.engine, self.auth, self.target, self.context, 0, BULK, self._name(at), lookupMib=False)
            if error:
                raise SnmpError(_explain(error, self.access))
            if status and int(status):
                break
            if not binds:
                break
            for name, value in ((tuple(b[0]), b[1]) for b in binds):
                # An agent that goes back would keep this loop forever.
                if name[: len(base)] != base or name <= at or isinstance(value, rfc1905.EndOfMibView):
                    return rows
                at = name
                if (plain := _plain(value)) is not None:
                    rows[name[len(base):]] = plain
        return rows


def run(coroutine: Any) -> Any:
    """For the threads of the collectors, which have no event loop."""

    async def limited() -> Any:
        async with asyncio.timeout(MAX_SECONDS):
            return await coroutine

    try:
        return asyncio.run(limited())
    except TimeoutError as exc:
        raise SnmpError(f"a leitura passou de {MAX_SECONDS} segundos") from exc
