"""DNS queries in the style of dig, and who owns an IP (RDAP, WHOIS, RIPEstat).

Adapted from the netool project. Private addresses never leave the server, and
nothing here runs against outside services before the admin allows it."""

import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

import dns.exception
import dns.flags
import dns.message
import dns.name
import dns.query
import dns.rcode
import dns.rdatatype
import dns.resolver
import dns.reversename

from app.tools.targets import forbidden, strip_url, valid_host

TYPES = ("A", "AAAA", "CNAME", "MX", "NS", "TXT", "SOA", "SRV", "CAA")
ALL_TYPES = ("A", "AAAA", "CNAME", "MX", "NS", "TXT", "SOA")
PUBLIC_SERVERS = {"cloudflare": "1.1.1.1", "google": "8.8.8.8", "quad9": "9.9.9.9"}
CACHE_SECONDS = 600
CACHE_SIZE = 500
_RIR = re.compile(r"(^|\.)(arin\.net|ripe\.net|apnic\.net|lacnic\.net|afrinic\.net)$", re.IGNORECASE)
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


class NotAllowed(Exception):
    """Would send the query to a service outside the network."""


def scope_of(ip: str) -> str:
    address = ipaddress.ip_address(ip)
    if address.is_loopback or address.is_multicast or address.is_unspecified or address.is_reserved:
        return "special"
    return "public" if address.is_global else "private"


def _nameservers(configured: str) -> list[str]:
    if configured.split():
        return configured.split()
    try:
        return [str(s) for s in dns.resolver.Resolver().nameservers]
    except dns.exception.DNSException:
        return []


def dns_lookup(name: str, kind: str, server: str, configured: str, external: bool) -> dict[str, Any]:
    name = strip_url(name).rstrip(".")
    if server == "system":
        servers = _nameservers(configured)
        if not servers:
            raise LookupError("Nenhum servidor DNS configurado no servidor.")
        address = servers[0]
    else:
        try:
            address = str(ipaddress.ip_address(PUBLIC_SERVERS.get(server, server.strip())))
        except ValueError:
            raise ValueError("O servidor DNS deve ser um IP.")
        if forbidden(address):
            raise ValueError("Esse endereço é do próprio servidor da aplicação.")
        if scope_of(address) == "public" and not external:
            raise NotAllowed("Consultar um DNS público envia o nome pesquisado para fora da rede.")
    try:
        target, types = dns.reversename.from_address(name), ("PTR",)
    except dns.exception.SyntaxError:
        if not valid_host(name):
            raise ValueError("Informe um nome ou IP válido.")
        target, types = dns.name.from_text(name), ALL_TYPES if kind == "ALL" else (kind,)

    def ask(rtype: str):
        query = dns.message.make_query(target, rtype)
        start = time.perf_counter()
        reply, _ = dns.query.udp_with_fallback(query, address, timeout=4)
        return reply, (time.perf_counter() - start) * 1000

    try:
        with ThreadPoolExecutor(len(types)) as pool:
            replies = list(pool.map(ask, types))
    except dns.exception.Timeout:
        raise LookupError(f"O servidor {address} não respondeu.")
    except (OSError, dns.exception.DNSException):
        raise LookupError(f"Não foi possível consultar o servidor {address}.")
    answers = {}
    for reply, _ in replies:
        for group in reply.answer:
            for r in group:
                row = {"name": group.name.to_text(), "ttl": group.ttl, "type": dns.rdatatype.to_text(group.rdtype), "data": r.to_text()}
                answers.setdefault((row["name"], row["type"], row["data"]), row)
    failed = next((r for r, _ in replies if r.rcode() != dns.rcode.NOERROR), replies[0][0])
    return {
        "query": target.to_text(), "types": types, "server": address, "status": dns.rcode.to_text(failed.rcode()), "ms": round(max(ms for _, ms in replies), 1),
        "authoritative": any(r.flags & dns.flags.AA for r, _ in replies), "answers": list(answers.values()),
    }


# --- who owns an IP ---


class _OnlyRegistries(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlparse(newurl)
        if url.scheme != "https" or not _RIR.search(url.hostname or ""):
            raise urllib.error.URLError("redirecionamento para servidor não reconhecido")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _json(url: str) -> tuple[dict[str, Any], str]:
    request = urllib.request.Request(url, headers={"Accept": "application/rdap+json, application/json", "User-Agent": "rdap-client/1.0"})
    with urllib.request.build_opener(_OnlyRegistries()).open(request, timeout=7) as reply:
        return json.loads(reply.read(2_000_000).decode("utf-8", errors="replace")), urllib.parse.urlparse(reply.geturl()).hostname


def _card(entity: Optional[dict[str, Any]], field: str) -> Optional[str]:
    for row in ((entity or {}).get("vcardArray") or [None, []])[1]:
        if len(row) > 3 and row[0] == field and isinstance(row[3], str) and row[3].strip():
            return row[3].strip()
    return None


def parse_rdap(data: dict[str, Any], source: str) -> dict[str, Any]:
    entities: list[dict[str, Any]] = []

    def collect(items) -> None:
        for e in items or []:
            entities.append(e)
            collect(e.get("entities"))

    collect(data.get("entities"))
    event = lambda action: next((e.get("eventDate") for e in data.get("events") or [] if e.get("eventAction") == action), None)  # noqa: E731
    contacts = {(role, _card(e, "fn") or _card(e, "org"), _card(e, "email")): None for e in entities for role in e.get("roles") or []}
    owner = next((e for e in entities if "registrant" in (e.get("roles") or [])), None)
    start, end = data.get("startAddress"), data.get("endAddress")
    return {
        "source": source, "handle": data.get("handle"), "name": data.get("name"), "type": data.get("type"), "country": data.get("country"),
        "range": f"{start} a {end}" if start and end else None,
        "cidr": [f"{c.get('v4prefix') or c.get('v6prefix')}/{c.get('length')}" for c in data.get("cidr0_cidrs") or [] if c.get("v4prefix") or c.get("v6prefix")],
        "registered_at": event("registration"), "changed_at": event("last changed"),
        "organization": _card(owner, "fn") or _card(owner, "org"),
        "contacts": [{"role": r, "name": n, "email": m} for r, n, m in contacts if n or m][:8],
    }


def _ask_whois(server: str, query: str) -> str:
    with socket.create_connection((server, 43), timeout=6) as s:
        s.settimeout(6)
        s.sendall(f"{query}\r\n".encode())
        data = b""
        while len(data) < 64_000 and (chunk := s.recv(4096)):
            data += chunk
    return data.decode("utf-8", errors="replace").strip()


def _raw_whois(ip: str) -> tuple[str, str]:
    root = _ask_whois("whois.iana.org", ip)
    m = re.search(r"^(?:refer|whois):\s*(whois\.[a-z0-9.-]+)\s*$", root, re.IGNORECASE | re.MULTILINE)
    server = m.group(1).lower() if m else ""
    if not _RIR.search(server.removeprefix("whois.")):
        return "whois.iana.org", root
    return server, _ask_whois(server, f"n + {ip}" if server == "whois.arin.net" else ip)


def _ripestat(ip: str) -> dict[str, Any]:
    quoted = urllib.parse.quote(ip, safe="")
    data = _json(f"https://stat.ripe.net/data/prefix-overview/data.json?resource={quoted}")[0].get("data") or {}
    owner = (data.get("asns") or [{}])[0]
    return {"asn": owner.get("asn"), "asn_org": owner.get("holder"), "prefix": data.get("resource"), "announced": data.get("announced")}


def _reverse(ip: str, configured: str) -> Optional[str]:
    try:
        answers = dns_lookup(ip, "PTR", "system", configured, False)["answers"]
        return next((a["data"].rstrip(".") for a in answers if a["type"] == "PTR"), None)
    except (LookupError, ValueError):
        return None


def whois_lookup(query: str, configured: str, external: bool) -> dict[str, Any]:
    query = strip_url(query)
    if not valid_host(query):
        raise ValueError("Informe um IP ou domínio válido.")
    resolved: list[str] = []
    try:
        ip = str(ipaddress.ip_address(query))
    except ValueError:
        try:
            resolved = list(dict.fromkeys(i[4][0] for i in socket.getaddrinfo(query, None)))
        except (OSError, UnicodeError):
            raise LookupError(f"Não foi possível resolver {query}.")
        ip = next((a for a in resolved if ":" not in a and scope_of(a) == "public"), resolved[0])
    scope = scope_of(ip)
    out: dict[str, Any] = {
        "query": query, "ip": ip, "resolved": resolved, "scope": scope, "external": external, "reverse_dns": _reverse(ip, configured), "asn": None, "asn_org": None,
        "prefix": None, "announced": None, "country": None, "rdap": None, "raw": None, "raw_server": None, "errors": [],
    }
    if scope != "public" or not external:
        return out
    with _lock:
        hit = _cache.get(ip)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return {**out, **hit[1]}
    found: dict[str, Any] = {"errors": []}
    with ThreadPoolExecutor(3) as pool:
        rdap = pool.submit(lambda: parse_rdap(*_json(f"https://rdap.arin.net/registry/ip/{urllib.parse.quote(ip, safe='')}")))
        raw, stat = pool.submit(_raw_whois, ip), pool.submit(_ripestat, ip)
        for label, job, keep in (("Registro (RDAP)", rdap, lambda r: {"rdap": r, "country": r["country"]}), ("WHOIS clássico, porta 43", raw, lambda r: {"raw_server": r[0], "raw": r[1]}), ("Rota e ASN (RIPEstat)", stat, dict)):
            try:
                found.update(keep(job.result()))
            except Exception:  # each source can fail alone; the others still help
                found["errors"].append(label)
    if len(found["errors"]) < 3:
        with _lock:
            if len(_cache) >= CACHE_SIZE:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
            _cache[ip] = (time.time(), found)
    return {**out, **found}
