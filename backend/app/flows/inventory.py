"""Names and roles of the interfaces sFlow identifies only by ifIndex."""

import ipaddress
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.collectors.parsers import normalize_port_name
from app.flows.exporters import link_by_configuration, switches_by_agent
from app.models import FlowRecord, KnownNetwork, MacEntry, SflowExporter, SflowInterface, SwitchHardware, SwitchPort

LOOKBACK = timedelta(hours=24)
# Share of the MACs seen on an ifIndex that must agree on the port.
MIN_AGREEMENT = 0.6


def norm_mac(mac: str) -> str:
    return "".join(c for c in mac.lower() if c in "0123456789abcdef")


def ports_by_mac(db: Session, since: datetime) -> dict[tuple[str, int], str]:
    """The switch says in which port it learned each MAC, and sFlow in which
    ifIndex that MAC came in. Crossing both names the ifIndex on any vendor."""
    switches = {ip: s.id for ip, s in switches_by_agent(db).items()}
    learned = {(m.switch_id, norm_mac(m.mac_address)): m.port_name for m in db.query(MacEntry)}
    votes: dict[tuple[str, int], Counter] = defaultdict(Counter)
    seen = (
        db.query(FlowRecord.agent_ip, FlowRecord.input_if, FlowRecord.src_mac)
        .filter(FlowRecord.bucket >= since, FlowRecord.input_if.isnot(None), FlowRecord.src_mac.isnot(None))
        .distinct()
    )
    for agent, index, mac in seen:
        port = learned.get((switches.get(agent), mac))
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


def names_by_order(rows: list[SflowInterface], ports: list[str]) -> dict[int, str]:
    """ifIndex -> port, for the ones nothing identified. Switches number the
    ports of a kind in sequence: when at least two known ones keep the same
    distance between number and ifIndex, and none disagrees, the others of
    that kind follow. Only ports the switch really listed."""
    split = lambda name: re.fullmatch(r"(.*?)(\d+)", normalize_port_name(name))  # noqa: E731
    known: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for i in rows:
        if i.name and i.name_source != "order" and (m := split(i.name)):
            known[m[1]].add((i.if_index, int(m[2])))
    taken_index = {i.if_index for i in rows if i.name and i.name_source != "order"}
    taken_name = {normalize_port_name(i.name) for i in rows if i.name and i.name_source != "order"}
    out: dict[int, str] = {}
    repeated = set()
    for name in ports:
        m = split(name)
        pairs = known.get(m[1], set()) if m else set()
        distances = {index - number for index, number in pairs}
        if len(pairs) < 2 or len(distances) != 1 or normalize_port_name(name) in taken_name:
            continue
        index = next(iter(distances)) + int(m[2])
        if index in out:
            repeated.add(index)
        if index not in taken_index:
            out[index] = name
    return {index: name for index, name in out.items() if index not in repeated}


def name_interfaces(db: Session) -> None:
    """Without commit. A name given by a person or by the switch in its own
    sFlow is never replaced; then SNMP, then the MACs, then the sequence."""
    switches = switches_by_agent(db)
    learned = ports_by_mac(db, datetime.utcnow() - LOOKBACK)
    snmp = {r.switch_id: (r.data or {}).get("if_names", {}) for r in db.query(SwitchHardware)}
    ports: dict[int, list[str]] = defaultdict(list)
    for switch_id, name in db.query(SwitchPort.switch_id, SwitchPort.name):
        ports[switch_id].append(name)
    by_agent: dict[str, list[SflowInterface]] = defaultdict(list)
    for i in db.query(SflowInterface):
        by_agent[i.agent_ip].append(i)
    for agent, rows in by_agent.items():
        switch = switches.get(agent)
        told = snmp.get(switch.id, {}) if switch else {}
        free = [i for i in rows if i.name_source not in ("manual", "sflow")]
        for i in free:
            if name := told.get(str(i.if_index)):
                i.name, i.name_source = name[:64], "snmp"
            elif i.name_source != "snmp" and (agent, i.if_index) in learned:
                i.name, i.name_source = learned[(agent, i.if_index)], "mac"
        if switch:
            guessed = names_by_order(rows, ports[switch.id])
            for i in free:
                if i.name_source == "order" or not i.name:
                    name = guessed.get(i.if_index)
                    i.name, i.name_source = (name, "order") if name else (None, None)


def sync_interfaces(db: Session) -> None:
    link_by_configuration(db)
    db.flush()
    name_interfaces(db)
    db.flush()
    since = datetime.utcnow() - LOOKBACK
    switches = switches_by_agent(db)
    # Only switches sending flow samples count their side of a link.
    exporting = set()
    for e in db.query(SflowExporter).filter(SflowExporter.last_flow_at >= since, SflowExporter.authorized.isnot(False)):
        if e.agent_ip in switches:
            exporting |= {_short(switches[e.agent_ip].name), _short(switches[e.agent_ip].hostname)}
    exporting.discard("")
    ports = {(p.switch_id, normalize_port_name(p.name)): p for p in db.query(SwitchPort)}
    for i in db.query(SflowInterface):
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
            ((ipaddress.ip_network(n.cidr), n) for n in db.query(KnownNetwork).filter(KnownNetwork.status != "container")), key=lambda x: x[0].prefixlen, reverse=True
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
