"""TCP and ping tests on demand, made from the server."""

import asyncio
import json
import socket
import ssl
import time
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Optional

from cryptography import x509
from cryptography.x509.oid import NameOID

from app.collectors.ping_monitor import PingMissing, ping_host
from app.tools.targets import forbidden

PARALLEL = 50
MAX_RUNS = 6
BANNER_WAIT = 0.6
_running = 0


async def resolve(host: str, timeout: float) -> str:
    """First address of the host, IPv4 before IPv6. LookupError says why not."""
    try:
        found = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM), max(timeout, 3))
    except (OSError, UnicodeError, asyncio.TimeoutError):
        raise LookupError("Nome não encontrado no DNS")
    ip = sorted(found, key=lambda x: x[0] != socket.AF_INET)[0][4][0]
    if forbidden(ip):
        raise LookupError("Endereço interno do próprio servidor, não é testado")
    return ip


async def _close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), 1)
    except (OSError, asyncio.TimeoutError, ssl.SSLError):
        pass


async def _tls(ip: str, host: str, port: int, timeout: float) -> dict[str, Any]:
    """The certificate is read, not judged: internal ones are often self-signed."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port, ssl=context, server_hostname=host), max(timeout, 3))
    except (OSError, asyncio.TimeoutError, ValueError) as exc:
        return {"ok": False, "error": "Sem resposta de TLS" if isinstance(exc, asyncio.TimeoutError) else "A porta não fala TLS ou recusou a negociação"}
    try:
        link = writer.get_extra_info("ssl_object")
        out: dict[str, Any] = {"ok": True, "version": link.version(), "cipher": link.cipher()[0], "name": None, "expires_at": None, "days_left": None}
        cert = x509.load_der_x509_certificate(link.getpeercert(binary_form=True))
        names = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        expires = cert.not_valid_after_utc
        out.update(name=str(names[0].value) if names else None, expires_at=expires.date().isoformat(), days_left=(expires - datetime.now(timezone.utc)).days)
        return out
    except (ValueError, TypeError):
        return out
    finally:
        await _close(writer)


async def test_port(host: str, ip: str, port: int, timeout: float, tls: bool) -> dict[str, Any]:
    out: dict[str, Any] = {"host": host, "port": port, "ip": ip, "status": "open", "latency_ms": None, "banner": None, "tls": None}
    start = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
    except ConnectionRefusedError:
        return {**out, "status": "refused", "latency_ms": round((time.perf_counter() - start) * 1000, 2)}
    except asyncio.TimeoutError:
        return {**out, "status": "timeout"}
    except OSError:
        return {**out, "status": "unreachable"}
    out["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
    try:
        data = await asyncio.wait_for(reader.read(1024), BANNER_WAIT)
        text = "".join(c if c.isprintable() else " " for c in data.decode("utf-8", errors="replace"))
        out["banner"] = " ".join(text.split())[:200] or None
    except (OSError, asyncio.TimeoutError):
        pass
    await _close(writer)
    if tls:
        out["tls"] = await _tls(ip, host, port, timeout)
    return out


async def _ping(host: str, ip: str) -> dict[str, Any]:
    try:
        latency, jitter, loss = await ping_host(ip)
    except PingMissing:
        return {"host": host, "port": None, "ip": ip, "status": "error", "error": "O servidor não tem o comando ping", "latency_ms": None}
    return {"host": host, "port": None, "ip": ip, "status": "timeout" if loss >= 100 else "open", "latency_ms": latency, "jitter_ms": jitter, "loss_pct": loss}


async def run_tests(hosts: dict[str, list[int]], ping: bool, timeout: float, tls: bool) -> AsyncIterator[str]:
    """One JSON per line, as each result arrives. hosts: name -> ports to test."""
    global _running
    line = lambda **kw: json.dumps(kw, ensure_ascii=False) + "\n"  # noqa: E731
    if _running >= MAX_RUNS:
        yield line(type="error", message="Há muitos testes em andamento no servidor. Tente de novo em instantes.")
        return
    _running += 1
    tasks: list[asyncio.Task] = []
    try:
        slots = asyncio.Semaphore(PARALLEL)
        addresses = {h: asyncio.ensure_future(resolve(h, timeout)) for h in hosts}

        async def one(host: str, port: Optional[int]) -> dict[str, Any]:
            try:
                ip = await addresses[host]
            except LookupError as exc:
                return {"host": host, "port": port, "ip": None, "status": "error", "error": str(exc), "latency_ms": None}
            async with slots:
                return await (_ping(host, ip) if port is None else test_port(host, ip, port, timeout, tls))

        tasks = [asyncio.ensure_future(one(h, p)) for h, ports in hosts.items() for p in ([None] if ping else []) + ports]
        yield line(type="start", total=len(tasks))
        for done in asyncio.as_completed(tasks):
            yield line(type="result", **await done)
        yield line(type="done")
    finally:
        _running -= 1
        for t in tasks:  # the person closed the screen
            t.cancel()
