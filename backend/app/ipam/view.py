"""The plan of addresses: what was written down, crossed with what the network shows."""

import ipaddress
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import islice
from typing import Any, Iterator, Optional

from sqlalchemy.orm import Session

from app.analytics.paths import Network, mac_digits
from app.demo_data import is_demo_address
from app.flows.names import host_names
from app.ipam.discovery import discover
from app.ipam.sightings import conflicts, get_settings, host
from app.ipam.space import Interval, Net, Tree, address, clip, free_blocks, gaps, merge, size, span, usable
from app.models import ArpEntry, IpAddress, IpRange, IpSighting, KnownNetwork, Site, Switch, WifiClient

MAX_ROWS = 5000
MAX_GAPS = 1000
MAX_BLOCKS = 64
CANDIDATES = 5
JS_SAFE = 2**53


def colon(mac: Optional[str]) -> Optional[str]:
    return ":".join(mac[i : i + 2] for i in range(0, 12, 2)) if mac else None


def _count(n: int) -> Optional[int]:
    """An IPv6 network has more addresses than the browser can count."""
    return n if n < JS_SAFE else None


class Plan:
    """Everything known, read once."""

    def __init__(self, db: Session, now: Optional[datetime] = None):
        self.db, self.now, self.s = db, now or datetime.utcnow(), get_settings(db)
        self.active_since = self.now - timedelta(days=self.s.active_days)
        rows = [(ipaddress.ip_network(k.cidr), k) for k in db.query(KnownNetwork)]
        self.networks: dict[Net, KnownNetwork] = {n: k for n, k in rows if n.num_addresses > 1}
        self.tree = Tree(self.networks)
        self.documented: dict[str, dict[str, Any]] = {str(n.network_address): {"id": None, "name": k.name, "status": k.status, "mac": None, "owner": None, "description": k.description} for n, k in rows if n.num_addresses == 1}
        for a in db.query(IpAddress):
            self.documented[a.ip] = {"id": a.id, "name": a.name, "status": a.status, "mac": a.mac, "owner": a.owner, "description": a.description}
        self.seen = {x.ip: x for x in db.query(IpSighting)}
        self.conflicts = conflicts(db, self.s, self.now)
        found = discover(db)
        self.gateways, self.pools = found["addresses"], found["pools"]
        self.own: dict[str, list[dict[str, Any]]] = defaultdict(list)  # addresses of the switches themselves
        for g in self.gateways:
            self.own[g["ip"]].append(g)
        self.ranges = [self._range(r.id, r.name, r.kind, r.start_ip, r.end_ip, None) for r in db.query(IpRange)]
        for p in self.pools:
            version = ipaddress.ip_network(p["network"]).version
            self.ranges += [self._range(None, p["name"], "dhcp", address(a, version), address(b, version), p["switch"]) for a, b in p["ranges"]]
        self.members: dict[Net, set[str]] = defaultdict(set)
        self.loose: set[str] = set()  # in no registered network
        for ip in {*self.seen, *self.documented, *self.own}:
            around = self.tree.around(ip)
            for net in around:
                self.members[net].add(ip)
            if all(self.networks[n].status == "container" for n in around):
                self.loose.add(ip)
        self.children: dict[Net, list[Net]] = defaultdict(list)
        self.parent: dict[Net, Optional[Net]] = {}
        for net in self.networks:
            around = self.tree.around(net)[1:]
            self.parent[net] = around[0] if around else None
            for above in around:
                self.children[above].append(net)
        self.visible = self._visible()

    @staticmethod
    def _range(row_id, name, kind, start, end, switch) -> dict[str, Any]:
        first = ipaddress.ip_address(start)
        return {"id": row_id, "name": name, "kind": kind, "start_ip": start, "end_ip": end, "switch": switch, "_version": first.version, "_span": (int(first), int(ipaddress.ip_address(end)))}

    def _visible(self) -> set[Net]:
        """Networks where somebody tells which addresses are in use. Without
        ARP or Wi-Fi, a silent address looks free and may not be."""
        out: set[Net] = set()
        recent = self.now - timedelta(days=2)
        rows = self.db.query(ArpEntry.ip_address, ArpEntry.read_at, Switch.ip_address).join(Switch).filter(ArpEntry.read_at.isnot(None))
        # Clients of the access point say nothing of who is on the cable.
        told = {ip for ip, at, switch in rows if at >= recent or is_demo_address(switch)}
        for ip in told:
            if host(ip):
                out.update(self.tree.around(ip))
        return out

    # --- one address ---

    def is_active(self, ip: str) -> bool:
        x = self.seen.get(ip)
        return x is not None and x.last_seen >= self.active_since

    def is_used(self, ip: str) -> bool:
        doc = self.documented.get(ip)
        return self.is_active(ip) or ip in self.own or (doc is not None and doc["status"] != "deprecated")

    def problems(self, ip: str) -> list[dict[str, str]]:
        out, doc, seen = [], self.documented.get(ip), self.seen.get(ip)
        if ip in self.conflicts:
            macs = " e ".join(colon(r.mac) for r in self.conflicts[ip][:3])
            out.append({"kind": "conflict", "text": f"dois equipamentos usam este IP: {macs}"})
        fixed = {(g["switch_id"], g["vrf"]) for g in self.own.get(ip, []) if not g["virtual"]}
        if len({s for s, _ in fixed}) > 1 and len({v for _, v in fixed}) == 1:
            names = sorted({g["switch"] for g in self.own[ip] if not g["virtual"]})
            out.append({"kind": "duplicate", "text": f"configurado em mais de um switch: {', '.join(names)}"})
        if doc and self.is_active(ip):
            if doc["mac"] and seen.mac and seen.mac != doc["mac"]:
                out.append({"kind": "other-mac", "text": f"em uso por {colon(seen.mac)}, mas está cadastrado para {colon(doc['mac'])}"})
            if doc["status"] == "reserved":
                out.append({"kind": "reserved-used", "text": "está reservado e já aparece em uso"})
            if doc["status"] == "deprecated":
                out.append({"kind": "retired-used", "text": "está como desativado e ainda aparece em uso"})
        return out

    def _state(self, ip: str) -> str:
        if self.is_active(ip) or ip in self.own:
            return "active"
        doc = self.documented.get(ip)
        if doc and doc["status"] != "deprecated":
            return "reserved" if doc["status"] == "reserved" else "documented"
        return "gone"  # seen long ago, or retired

    def in_range(self, ip: str) -> Optional[dict[str, Any]]:
        a = ipaddress.ip_address(ip)
        return next((r for r in self.ranges if r["_version"] == a.version and r["_span"][0] <= int(a) <= r["_span"][1]), None)

    def rows(self, ips: list[str]) -> list[dict[str, Any]]:
        names, place = host_names(self.db, ips), {}
        wanted = {self.seen[ip].mac for ip in ips if ip in self.seen and self.seen[ip].mac}
        if wanted:
            for h in (net := Network(self.db)).hosts:
                if h["digits"] in wanted and (h["digits"] not in place or not h["uplink"]):
                    sw = net.switches[h["entry"].switch_id]
                    place[h["digits"]] = {"switch_id": sw.id, "switch": sw.name, "port": h["entry"].port_name, "port_id": h["port"].id if h["port"] else None, "wifi": h["wifi"], "name": h["name"], "uplink": h["uplink"]}
        out = []
        for ip in ips:
            doc, seen = self.documented.get(ip) or {}, self.seen.get(ip)
            mac = seen.mac if seen else None
            at, own, inside = place.get(mac), self.own.get(ip), self.in_range(ip)
            label = doc.get("name") or (f"{own[0]['switch']} ({own[0]['interface'] or 'interface'}{', virtual' if own[0]['virtual'] else ''})" if own else None) or names.get(ip) or (at or {}).get("name")
            out.append({
                "ip": ip, "id": doc.get("id"), "state": self._state(ip), "status": doc.get("status"), "name": label, "documented": bool(doc), "owner": doc.get("owner"), "description": doc.get("description"),
                "expected_mac": colon(doc.get("mac")), "mac": colon(mac), "vlan": seen.vlan if seen else None, "first_seen": seen.first_seen if seen else None, "last_seen": seen.last_seen if seen else None,
                "source": seen.source if seen else None, "range": inside["name"] if inside else None, "gateway": bool(own),
                # Behind an uplink, the port says only the way there.
                "place": at if at and not at["uplink"] else None, "problems": self.problems(ip),
            })
        return out

    # --- one network ---

    def _spans(self, net: Net, kind: Optional[str] = None) -> list[Interval]:
        return clip((r["_span"] for r in self.ranges if r["_version"] == net.version and kind in (None, r["kind"])), usable(net))

    def next_free(self, net: Net) -> Iterator[str]:
        """Outside the DHCP and the reserved ranges, first the ones never seen."""
        used = [(n, n) for ip in self.members[net] if self.is_used(ip) for n in (int(ipaddress.ip_address(ip)),)]
        used += [span(c) for c in self.children[net]]
        old = {int(ipaddress.ip_address(ip)) for ip in self.members[net] if ip in self.seen}
        open_gaps = list(islice(gaps([*used, *self._spans(net)], usable(net)), MAX_GAPS))
        for want_old in (False, True):
            for a, b in open_gaps:
                for n in range(a, b + 1):
                    if (n in old) == want_old:
                        yield address(n, net.version)
                    elif want_old and b - a > 4096:
                        break

    def summary(self, net: Net) -> dict[str, Any]:
        k, bounds = self.networks[net], usable(net)
        total, inside = size(bounds), [ip for ip in self.members[net] if bounds[0] <= int(ipaddress.ip_address(ip)) <= bounds[1]]
        base = {
            "id": k.id, "cidr": k.cidr, "name": k.name, "status": k.status, "description": k.description, "site_id": k.site_id, "vlan": k.vlan, "critical": k.critical, "version": net.version,
            "parent_id": self.networks[self.parent[net]].id if self.parent[net] else None, "depth": len(self.tree.around(net)) - 1, "total": _count(total),
        }
        if k.status == "container":
            taken = sum(size(i) for i in merge(span(c) for c in self.children[net]))
            return base | {"used_pct": round(100 * taken / net.num_addresses, 1), "level": "ok", "networks": len(self.children[net])}
        used = {ip for ip in inside if self.is_used(ip)}
        ranges = self._spans(net)
        in_ranges = sum(1 for ip in used if any(a <= int(ipaddress.ip_address(ip)) <= b for a, b in ranges))
        pool = self._spans(net, "dhcp")
        leased = sum(1 for ip in inside if self.is_active(ip) and any(a <= int(ipaddress.ip_address(ip)) <= b for a, b in pool))
        pool_size = sum(map(size, pool))
        used_pct, pool_pct = 100 * len(used) / total, 100 * leased / pool_size if pool_size else None
        last = max((self.seen[ip].last_seen for ip in inside if ip in self.seen), default=None)
        stated = {g["vlan"] for g in self.gateways if g["network"] == k.cidr and g["vlan"]}
        return base | {
            "used": len(used), "active": sum(self.is_active(ip) or ip in self.own for ip in inside), "waiting": sum(self._state(ip) in ("documented", "reserved") for ip in inside),
            "free": _count(total - len(used) - (sum(map(size, ranges)) - in_ranges)), "used_pct": round(used_pct, 1),
            "dhcp": {"total": _count(pool_size), "used": leased, "pct": round(pool_pct, 1)} if pool_size else None,
            "level": self._level(total, used_pct), "dhcp_level": self._level(pool_size, pool_pct) if pool_size else "ok",
            "visible": net in self.visible, "last_seen": last, "problems": sum(bool(self.problems(ip)) for ip in inside),
            "gateways": sorted({g["ip"] for g in self.gateways if g["network"] == k.cidr}), "vlan_seen": sorted(stated), "vlan_differs": bool(k.vlan and stated and k.vlan not in stated),
        }

    def _level(self, total: int, pct: float) -> str:
        if total < self.s.min_hosts:
            return "ok"
        return "critical" if pct >= self.s.critical_pct else "warning" if pct >= self.s.warning_pct else "ok"

    def summaries(self) -> list[dict[str, Any]]:
        return [self.summary(n) for n in sorted(self.networks, key=lambda n: (n.version, int(n.network_address), n.prefixlen))]

    # --- what is missing in the plan ---

    def suggestions(self) -> list[dict[str, Any]]:
        """Networks of the switches nobody registered and, for the addresses
        left, the /24 around them, which is only a guess."""
        found: dict[str, dict[str, Any]] = {}
        for g in self.gateways:
            net = ipaddress.ip_network(g["network"])
            if net.num_addresses == 1 or net in self.networks:
                continue
            row = found.setdefault(g["network"], {"cidr": g["network"], "vlan": None, "switches": set(), "interface": g["interface"], "source": g["source"], "guess": False, "site_id": None, "seen": 0})
            row["switches"].add(g["switch"])
            row["vlan"] = row["vlan"] or g["vlan"]
        known = Tree([ipaddress.ip_network(c) for c in found])
        for ip in self.loose:
            if not self.is_active(ip):
                continue
            around = known.around(ip)
            if around:
                found[str(around[0])]["seen"] += 1
                continue
            a = ipaddress.ip_address(ip)
            if a.version == 6 or a.is_global:
                continue
            cidr = str(ipaddress.ip_network(f"{ip}/24", strict=False))
            row = found.setdefault(cidr, {"cidr": cidr, "vlan": None, "switches": set(), "interface": None, "source": "endereços vistos", "guess": True, "site_id": None, "seen": 0})
            row["seen"] += 1
        return [r | {"switches": sorted(r["switches"])} for r in sorted(found.values(), key=lambda r: (r["guess"], ipaddress.ip_network(r["cidr"]).version, ipaddress.ip_network(r["cidr"])))]

    def trouble(self) -> list[dict[str, Any]]:
        bad = [ip for ip in {*self.conflicts, *self.documented, *self.own} if self.problems(ip)]
        return self.rows(sorted(bad, key=lambda ip: (ipaddress.ip_address(ip).version, int(ipaddress.ip_address(ip)))))


def overview(db: Session) -> dict[str, Any]:
    p = Plan(db)
    nets = p.summaries()
    real = [n for n in nets if n["status"] != "container"]
    return {
        "networks": nets, "suggestions": p.suggestions(), "problems": p.trouble(), "last_run_at": p.s.last_run_at, "sites": {x.id: x.name for x in db.query(Site)},
        "totals": {"networks": len(real), "active": sum(p.is_active(ip) for ip in p.seen), "documented": len(p.documented), "tight": sum(n["level"] != "ok" or n["dhcp_level"] != "ok" for n in real)},
    }


def network_detail(db: Session, row: KnownNetwork) -> dict[str, Any]:
    p, net = Plan(db), ipaddress.ip_network(row.cidr)
    if net not in p.networks:
        raise ValueError("um endereço único não é uma rede")
    out = p.summary(net)
    if row.status == "container":
        blocks = free_blocks(net, p.children[net])
        return out | {"blocks": [{"cidr": str(b), "total": _count(size(usable(b)))} for b in blocks[:MAX_BLOCKS]], "more_blocks": max(0, len(blocks) - MAX_BLOCKS), "addresses": [], "ranges": [], "candidates": []}
    ips = sorted(p.members[net], key=lambda ip: int(ipaddress.ip_address(ip)))
    bounds = span(net)
    ranges = [{k: v for k, v in r.items() if k[0] != "_"} | {"total": _count(size(r["_span"]))} for r in p.ranges if r["_version"] == net.version and r["_span"][0] <= bounds[1] and r["_span"][1] >= bounds[0]]
    return out | {"addresses": p.rows(ips[:MAX_ROWS]), "more": max(0, len(ips) - MAX_ROWS), "ranges": ranges, "candidates": list(islice(p.next_free(net), CANDIDATES)), "blocks": [], "active_days": p.s.active_days}


def search(db: Session, text: str, limit: int = 200) -> list[dict[str, Any]]:
    p, text = Plan(db), text.strip().lower()
    digits = mac_digits(text) if len(mac_digits(text)) >= 4 and all(c in "0123456789abcdef:.-" for c in text) else ""
    names = host_names(db, set(p.seen))
    names |= {c.ip: c.name for c in db.query(WifiClient).filter(WifiClient.ip.isnot(None), WifiClient.name.isnot(None))}
    hits = []
    for ip in {*p.seen, *p.documented, *p.own}:
        doc, seen = p.documented.get(ip) or {}, p.seen.get(ip)
        words = (ip, names.get(ip), doc.get("name"), doc.get("owner"), doc.get("description"), *(g["switch"] for g in p.own.get(ip, [])))
        macs = [m for m in (seen.mac if seen else None, doc.get("mac")) if m]
        if any(text in w.lower() for w in words if w) or (digits and any(digits in m for m in macs)):
            hits.append(ip)
    hits.sort(key=lambda ip: (ipaddress.ip_address(ip).version, int(ipaddress.ip_address(ip))))
    return p.rows(hits[:limit])
