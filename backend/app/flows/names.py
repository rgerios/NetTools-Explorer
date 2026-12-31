"""Names for what sFlow only shows as numbers: hosts and applications."""

import ipaddress
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Iterable, Optional

import dns.exception
import dns.resolver
from sqlalchemy import func, literal, or_
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.flows.inventory import NetworkNames
from app.models import AppRule, DnsSettings, FlowRecord, HostName, IpAddress, Machine, Switch, SwitchPort

logger = logging.getLogger(__name__)

SERVICES = {
    20: "FTP", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 67: "DHCP", 68: "DHCP",
    80: "HTTP", 88: "Kerberos", 104: "DICOM", 110: "POP3", 123: "NTP", 135: "RPC", 137: "NetBIOS",
    138: "NetBIOS", 139: "NetBIOS", 143: "IMAP", 161: "SNMP", 162: "SNMP", 389: "LDAP", 443: "HTTPS",
    445: "SMB", 514: "Syslog", 587: "SMTP", 636: "LDAPS", 993: "IMAPS", 1433: "SQL Server",
    1521: "Oracle", 1812: "RADIUS", 3268: "LDAP GC", 3306: "MySQL", 3389: "RDP", 5060: "SIP",
    5061: "SIP TLS", 5432: "PostgreSQL", 5900: "VNC", 6343: "sFlow", 8080: "HTTP alt", 8443: "HTTPS alt",
    9100: "Impressão",
}
PROTOCOLS = {1: "ICMP", 2: "IGMP", 6: "TCP", 17: "UDP", 47: "GRE", 50: "ESP", 58: "ICMPv6", 89: "OSPF", 112: "VRRP"}

# Hosts looked up are the ones seen in this period, busiest first.
LOOKBACK = timedelta(hours=1)
BATCH = 200
WORKERS = 16
TIMEOUT = 3.0
RETRY = timedelta(hours=1)  # after a DNS server failure
FORGET = timedelta(days=90)


class AppNames:
    """Application of a protocol and port. The rules of the user come first,
    and among them the narrowest range."""

    def __init__(self, db: Session):
        self.rules = sorted(db.query(AppRule), key=lambda r: (r.port_to - r.port_from, r.id))

    def _rule(self, protocol: Optional[int], port: Optional[int]) -> Optional[AppRule]:
        if port is None or protocol not in (6, 17):
            return None
        return next((r for r in self.rules if r.protocol in (None, protocol) and r.port_from <= port <= r.port_to), None)

    def key(self, protocol: Optional[int], port: Optional[int]) -> str:
        rule = self._rule(protocol, port)
        return f"app-{rule.id}" if rule else f"{protocol}-{port}"

    def label(self, protocol: Optional[int], port: Optional[int]) -> str:
        rule = self._rule(protocol, port)
        if rule:
            return rule.name
        if port is not None and protocol in (6, 17):
            name = SERVICES.get(port)
            proto = PROTOCOLS[protocol]
            return f"{name} ({proto} {port})" if name else f"{proto} {port}"
        if protocol is None:
            return "Não IP"
        return PROTOCOLS.get(protocol, f"Protocolo {protocol}")

    def condition(self, flow, key: str):
        """Filter for the flows whose key() is `key`. ValueError if unknown."""
        kind, _, rest = key.partition("-")
        if kind != "app":
            protocol, port = (None if v == "None" else int(v) for v in (kind, rest))
            return (flow.protocol.is_(None) if protocol is None else flow.protocol == protocol) & (
                flow.service_port.is_(None) if port is None else flow.service_port == port
            )
        rule = next((r for r in self.rules if r.id == int(rest)), None)
        if rule is None:
            raise ValueError(key)
        parts = [literal(False)]
        for protocol in (6, 17):
            start = None
            # One past the end closes the last range.
            for port in range(rule.port_from, rule.port_to + 2):
                mine = port <= rule.port_to and self._rule(protocol, port) is rule
                if mine and start is None:
                    start = port
                elif not mine and start is not None:
                    parts.append((flow.protocol == protocol) & flow.service_port.between(start, port - 1))
                    start = None
        return or_(*parts)


def host_names(db: Session, ips: Iterable[str]) -> dict[str, str]:
    """Best name known of each IP: registered host or address, switch, neighbour seen by
    LLDP or CDP, server or virtual machine, and then reverse DNS."""
    ips = {ip for ip in ips if ip and ip != "outros"}
    if not ips:
        return {}
    names = {h.ip: h.name for h in db.query(HostName).filter(HostName.ip.in_(ips), HostName.name.isnot(None))}
    names |= {ip: name for name, own in db.query(Machine.name, Machine.ips).filter(Machine.gone_at.is_(None)).order_by(Machine.same_as_id.isnot(None).desc()) for ip in own if ip in ips}
    names |= {
        ip: name
        for ip, name in db.query(SwitchPort.connected_device_ip, SwitchPort.connected_device_name).filter(
            SwitchPort.connected_device_ip.in_(ips), SwitchPort.connected_device_name.isnot(None), SwitchPort.is_uplink.isnot(True)
        )
        if name
    }
    names |= dict(db.query(Switch.ip_address, Switch.name).filter(Switch.ip_address.in_(ips)).all())
    names |= dict(db.query(IpAddress.ip, IpAddress.name).filter(IpAddress.ip.in_(ips), IpAddress.status != "deprecated").all())
    networks = NetworkNames(db)
    for ip in ips:
        network = networks.find(ip)
        if network and network["host"]:
            names[ip] = network["name"]
    return names


# --- reverse DNS ---


def dns_settings(db: Session) -> DnsSettings:
    row = db.get(DnsSettings, 1)
    if row is None:
        row = DnsSettings(id=1)
        db.add(row)
        db.commit()
    return row


def _worth_asking(ip: str, public: bool) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if address.is_multicast or address.is_loopback or address.is_unspecified or address.is_link_local or ip == "255.255.255.255":
        return False
    return public or not address.is_global


def _lookup(resolver: dns.resolver.Resolver, ip: str) -> tuple[str, Optional[str]]:
    try:
        name = str(resolver.resolve_address(ip)[0].target).rstrip(".")
        return ("found", name[:255]) if name else ("missing", None)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return "missing", None
    except (dns.exception.DNSException, OSError):
        return "failed", None


def resolve_hosts(now: Optional[datetime] = None) -> int:
    """Look up the recently seen hosts that are not in the cache."""
    now = now or datetime.utcnow()
    db = SessionLocal()
    try:
        s = dns_settings(db)
        if not s.enabled:
            return 0
        recent = FlowRecord.bucket >= now - LOOKBACK
        both = (
            db.query(FlowRecord.src_ip.label("ip"), FlowRecord.bytes.label("bytes"))
            .filter(recent)
            .union_all(db.query(FlowRecord.dst_ip, FlowRecord.bytes).filter(recent))
            .subquery()
        )
        fresh = db.query(HostName.ip).filter(HostName.next_check_at > now)
        seen = db.query(both.c.ip).filter(both.c.ip.notin_(fresh)).group_by(both.c.ip).order_by(func.sum(both.c.bytes).desc())
        ips = []
        for (ip,) in seen:
            if _worth_asking(ip, s.resolve_public):
                ips.append(ip)
                if len(ips) == BATCH:
                    break
        db.query(HostName).filter(HostName.next_check_at < now - FORGET).delete(synchronize_session=False)
        servers, keep = s.servers.split(), timedelta(hours=s.cache_hours)
        db.commit()  # no transaction open while waiting for the network
        if not ips:
            return 0
        resolver = dns.resolver.Resolver(configure=not servers)
        if servers:
            resolver.nameservers = servers
        resolver.timeout = min(TIMEOUT, 1.5)
        resolver.lifetime = TIMEOUT
        with ThreadPoolExecutor(WORKERS) as pool:
            results = list(pool.map(lambda ip: _lookup(resolver, ip), ips))
        for ip, (status, name) in zip(ips, results):
            row = db.get(HostName, ip) or HostName(ip=ip)
            row.status = status
            if status != "failed":  # a failure keeps the last known name
                row.name = name
            row.next_check_at = now + (RETRY if status == "failed" else keep)
            db.add(row)
        db.commit()
        return len(ips)
    finally:
        db.close()
