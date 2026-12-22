"""Names and roles of the interfaces sFlow identifies only by ifIndex."""

import ipaddress
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.collectors.parsers import normalize_port_name
from app.models import FlowRecord, KnownNetwork, MacEntry, SflowExporter, SflowInterface, Switch, SwitchPort

LOOKBACK = timedelta(hours=24)
# Share of the MACs seen on an ifIndex that must agree on the port.
MIN_AGREEMENT = 0.6


def norm_mac(mac: str) -> str:
    return "".join(c for c in mac.lower() if c in "0123456789abcdef")


def ports_by_mac(db: Session, since: datetime) -> dict[tuple[str, int], str]:
    """The switch says in which port it learned each MAC, and sFlow in which
    ifIndex that MAC came in. Crossing both names the ifIndex on any vendor."""
    learned = {(m.switch_id, norm_mac(m.mac_address)): m.port_name for m in db.query(MacEntry)}
    votes: dict[tuple[str, int], Counter] = defaultdict(Counter)
    seen = (
        db.query(FlowRecord.switch_id, FlowRecord.agent_ip, FlowRecord.input_if, FlowRecord.src_mac)
        .filter(FlowRecord.bucket >= since, FlowRecord.input_if.isnot(None), FlowRecord.src_mac.isnot(None))
        .distinct()
    )
    for switch_id, agent, index, mac in seen:
        port = learned.get((switch_id, mac))
        if port:
            votes[(agent, index)][port] += 1
    names = {}
    for key, ports in votes.items():
        port, n = ports.most_common(1)[0]
        if n / sum(ports.values()) >= MIN_AGREEMENT:
            names[key] = port
    return names


def _short(name: Optional[str]) -> str:
    return (name or "").strip().lower().split(".")[0]


def port_role(port: SwitchPort, exporting: set[str]) -> str:
    if not port.is_uplink:
        return "access"
    return "internal" if _short(port.uplink_remote_device) in exporting else "edge"


def sync_interfaces(db: Session) -> None:
    since = datetime.utcnow() - LOOKBACK
    switches = {s.ip_address: s for s in db.query(Switch)}
    # Only switches sending flow samples count their side of a link.
    exporting = set()
    for e in db.query(SflowExporter).filter(SflowExporter.last_flow_at >= since, SflowExporter.authorized.isnot(False)):
        if e.agent_ip in switches:
            exporting |= {_short(switches[e.agent_ip].name), _short(switches[e.agent_ip].hostname)}
    exporting.discard("")
    ports = {(p.switch_id, normalize_port_name(p.name)): p for p in db.query(SwitchPort)}
    learned = ports_by_mac(db, since)
    for i in db.query(SflowInterface):
        if i.name_source in (None, "mac") and (i.agent_ip, i.if_index) in learned:
            i.name, i.name_source = learned[(i.agent_ip, i.if_index)], "mac"
        switch = switches.get(i.agent_ip)
        port = ports.get((switch.id, normalize_port_name(i.name))) if switch and i.name else None
        if port:
            i.role_auto = port_role(port, exporting)
    db.commit()


class NetworkNames:
    """Finds the most specific known network of an address."""

    def __init__(self, db: Session):
        self.cache: dict[str, Optional[dict]] = {}
        self.networks = sorted(
            ((ipaddress.ip_network(n.cidr), n) for n in db.query(KnownNetwork)), key=lambda x: x[0].prefixlen, reverse=True
        )

    def find(self, ip: str) -> Optional[dict]:
        if ip not in self.cache:
            self.cache[ip] = self._find(ip) if self.networks else None
        return self.cache[ip]

    def _find(self, ip: str) -> Optional[dict]:
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return None
        found = [(n, row) for n, row in self.networks if address.version == n.version and address in n]
        if not found:
            return None
        network, row = found[0]
        # A host registered without a site belongs to the site of its subnet.
        site_id = next((r.site_id for _, r in found if r.site_id), None)
        return {"name": row.name, "critical": row.critical, "host": network.num_addresses == 1, "site_id": site_id}
