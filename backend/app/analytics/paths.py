"""Where equipment is plugged, how switches reach each other and which VLANs
pass, all from what was already collected."""

import re
from collections import Counter, defaultdict, deque
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.analytics.environment import short_name, switch_ids_by_name
from app.collectors.parsers import normalize_port_name
from app.models import ArpEntry, MacEntry, Site, Switch, SwitchPort, Vlan, WifiAp, WifiClient


def mac_digits(text: str) -> str:
    return re.sub(r"[^0-9a-f]", "", text.lower())


def _all_vlans(text: Optional[str]) -> bool:
    return not text or text.strip().lower() in ("all", "1-4094", "1-4093")


def allows(port: Optional[SwitchPort], vlan: int) -> bool:
    """False only when what was collected says that the VLAN does not pass."""
    if port is None or port.port_type == "routed":
        return port is None
    if port.native_vlan == vlan:
        return True
    if port.port_type == "access":
        return port.native_vlan is None
    if _all_vlans(port.allowed_vlans):
        return True
    for part in port.allowed_vlans.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if m is None:
            return True  # a format that is not known
        if int(m[1]) <= vlan <= int(m[2] or m[1]):
            return True
    return False


class Network:
    def __init__(self, db: Session):
        self.switches = {s.id: s for s in db.query(Switch).order_by(Switch.name)}
        self.sites = {s.id: s.name for s in db.query(Site)}
        self.ports = {(p.switch_id, normalize_port_name(p.name)): p for p in db.query(SwitchPort)}
        self.vlans: dict[int, dict[int, str]] = defaultdict(dict)
        for v in db.query(Vlan):
            self.vlans[v.switch_id][v.vlan_id] = v.name
        ap_ports = {(a.switch_id, normalize_port_name(a.switch_port)) for a in db.query(WifiAp).filter(WifiAp.switch_id.isnot(None), WifiAp.switch_port.isnot(None))}
        self.uplinks = {k for k, p in self.ports.items() if p.is_uplink and k not in ap_ports}
        self._links()
        self._hosts(db)

    def site(self, sw: Switch) -> str:
        return self.sites.get(sw.site_id, "Sem localidade")

    def _links(self) -> None:
        """links[a][b] = the port of a that leads to b, or None when only b knows it."""
        ids = switch_ids_by_name(list(self.switches.values()))
        self.links: dict[int, dict[int, Optional[SwitchPort]]] = {i: {} for i in self.switches}
        for (sid, _), p in self.ports.items():
            peer = ids.get(short_name(p.uplink_remote_device)) if p.is_uplink and p.uplink_remote_device else None
            if peer is None or peer == sid or p.status != "up":
                continue
            if self.links[sid].get(peer) is None:
                self.links[sid][peer] = p
            if self.links[peer].get(sid) is None:
                self.links[peer][sid] = self.ports.get((peer, normalize_port_name(p.uplink_remote_port or "")))

    def _hosts(self, db: Session) -> None:
        wifi = {c.mac: (c, ap) for c, ap in db.query(WifiClient, WifiAp.name).join(WifiAp)}
        aps = {a.mac: a for a in db.query(WifiAp)}
        entries = db.query(MacEntry).all()
        addresses: dict[str, list[str]] = defaultdict(list)
        for mac, ip in db.query(ArpEntry.mac, ArpEntry.ip_address).distinct().order_by(ArpEntry.ip_address):
            addresses[mac].append(ip)
        self.crowd = Counter((e.switch_id, normalize_port_name(e.port_name)) for e in entries)
        # The controller knows clients and access points that the last collection
        # of the switch did not see yet: they are behind the port of the access point.
        seen, place = {mac_digits(e.mac_address) for e in entries}, {a.id: a for a in aps.values()}
        for mac, ap, vlan, at in [(a.mac, a, None, None) for a in aps.values()] + [(m, place[c.ap_id], c.vlan, None) for m, (c, _) in wifi.items()]:
            if mac not in seen and ap.switch_id and ap.switch_port:
                entries.append(SimpleNamespace(switch_id=ap.switch_id, port_name=ap.switch_port, mac_address=":".join(mac[i:i + 2] for i in range(0, 12, 2)), vlan_id=vlan, entry_type="wifi", last_seen=at))
        self.hosts = []
        for e in entries:
            if e.switch_id not in self.switches:
                continue
            key, digits = (e.switch_id, normalize_port_name(e.port_name)), mac_digits(e.mac_address)
            port, ip, name, radio = self.ports.get(key), None, None, None
            if digits in wifi:
                c, ap = wifi[digits]
                ip, name, radio = c.ip, c.name, f"{ap}, {c.ssid}" if c.ssid else ap
            elif digits in aps:
                ip, name = aps[digits].ip, aps[digits].name
            elif port is not None and key not in self.uplinks and self.crowd[key] == 1:
                # With more MACs on the port, there is no telling whose name it is.
                ip, name = port.connected_device_ip, port.connected_device_name
            ips = addresses.get(digits, [])
            # The neighbor protocol may be older than the ARP table of the router.
            if ips and (ip is None or (radio is None and digits not in aps)):
                ip = ip if ip in ips else ips[0]
            self.hosts.append({"ips": {i for i in (ip, *ips) if i}, "entry": e, "digits": digits, "key": key, "port": port, "uplink": key in self.uplinks, "ip": ip, "name": name, "wifi": radio})

    # --- search ---

    def search(self, q: str, edge_only: bool, limit: int) -> list[dict[str, Any]]:
        text = q.strip().lower()
        digits = mac_digits(text) if re.fullmatch(r"[0-9a-f:.\-]{2,}", text) else ""
        out = []
        for h in self.hosts:
            sw, e = self.switches[h["entry"].switch_id], h["entry"]
            if edge_only and h["uplink"]:
                continue
            fields = (e.mac_address, *h["ips"], h["name"], h["wifi"], e.port_name, h["port"].description if h["port"] else None, sw.name, self.site(sw))
            if text and not (digits and digits in h["digits"]) and not any(text in f.lower() for f in fields if f):
                continue
            out.append(h)
        out.sort(key=lambda h: (h["uplink"], self.switches[h["entry"].switch_id].name, h["key"][1], h["digits"]))
        return [self._row(h) for h in out[:limit]]

    def _row(self, h: dict) -> dict[str, Any]:
        e, port = h["entry"], h["port"]
        sw = self.switches[e.switch_id]
        return {
            "switch_id": sw.id, "switch_name": sw.name, "switch_ip": sw.ip_address, "site_name": self.site(sw), "port_id": port.id if port else None, "port_name": e.port_name,
            "port_status": port.status if port else None, "port_description": port.description if port else None, "is_uplink": h["uplink"], "mac_address": e.mac_address,
            "ip_address": h["ip"], "other_ips": len(h["ips"]) - 1 if h["ips"] else 0, "hostname": h["name"], "vlan_id": e.vlan_id, "entry_type": e.entry_type, "last_seen": e.last_seen, "wifi": h["wifi"],
        }

    # --- path ---

    def _find(self, q: str) -> dict[str, Any]:
        text = q.strip().lower()
        for sw in self.switches.values():
            if text in (sw.ip_address, short_name(sw.name), short_name(sw.hostname or sw.name)):
                return {"label": sw.name, "ip": sw.ip_address, "mac": None, "vlan_id": None, "switch": sw, "port": None}
        digits = mac_digits(text) if re.fullmatch(r"[0-9a-f:.\-]{12,17}", text) else ""
        edge = [h for h in self.hosts if not h["uplink"]]
        found = [h for h in edge if (len(digits) == 12 and h["digits"] == digits) or text in h["ips"] or text == (h["name"] or "").lower()]
        if not found and len(text) >= 4:
            found = [h for h in edge if text in (h["name"] or "").lower()]
        if not found:
            raise LookupError(f"“{q.strip()[:80]}” não foi encontrado em nenhum switch. Tente o MAC, ou colete os switches de novo.")
        if len({h["digits"] for h in found}) > 1:
            raise LookupError(f"Há mais de um equipamento com “{q.strip()[:80]}”. Use o MAC.")
        h = min(found, key=lambda h: (self.crowd[h["key"]], h["key"]))
        return {"label": h["name"] or h["ip"] or h["entry"].mac_address, "ip": h["ip"], "mac": h["entry"].mac_address, "vlan_id": h["entry"].vlan_id, "switch": self.switches[h["entry"].switch_id], "port": h["port"]}

    def _route(self, a: int, b: int) -> Optional[list[int]]:
        before, queue = {a: None}, deque([a])
        while queue:
            at = queue.popleft()
            if at == b:
                path = []
                while at is not None:
                    path.append(at)
                    at = before[at]
                return path[::-1]
            for peer in self.links[at]:
                if peer not in before:
                    before[peer] = at
                    queue.append(peer)
        return None

    def trace(self, source: str, destination: str) -> dict[str, Any]:
        src, dst = self._find(source), self._find(destination)
        path = self._route(src["switch"].id, dst["switch"].id)
        if path is None:
            raise LookupError(f"Não há ligação ativa conhecida entre {src['switch'].name} e {dst['switch'].name}. O caminho vem dos vizinhos LLDP/CDP coletados.")
        known = {v for v in (src["vlan_id"], dst["vlan_id"]) if v is not None}
        routed = len(known) == 2
        vlan = next(iter(known)) if len(known) == 1 else None
        hops, warnings = [], []
        for n, sid in enumerate(path):
            sw = self.switches[sid]
            into = src["port"] if n == 0 else self.links[sid][path[n - 1]]
            out = dst["port"] if n == len(path) - 1 else self.links[sid][path[n + 1]]
            trunks = ([into] if n else []) + ([out] if n < len(path) - 1 else [])
            blocked = [p.name for p in trunks if p is not None and vlan is not None and not allows(p, vlan)]
            missing = vlan is not None and bool(self.vlans[sid]) and vlan not in self.vlans[sid]
            if missing:
                warnings.append(f"A VLAN {vlan} não existe em {sw.name}.")
            if blocked:
                warnings.append(f"A VLAN {vlan} não passa em {sw.name} ({', '.join(blocked)}).")
            hops.append({
                "step": n + 1, "switch_id": sid, "switch_name": sw.name, "switch_ip": sw.ip_address, "site_name": self.site(sw), "vendor": sw.vendor, "vlan_ok": not (missing or blocked),
                **{k: {"id": p.id, "name": p.name, "status": p.status, "speed": p.speed} if p else None for k, p in (("ingress_port", into), ("egress_port", out))},
            })
        ends = {k: {**{f: e[f] for f in ("label", "ip", "mac", "vlan_id")}, "switch_id": e["switch"].id, "switch_name": e["switch"].name, "port_id": e["port"].id if e["port"] else None, "port_name": e["port"].name if e["port"] else None}
                for k, e in (("source", src), ("destination", dst))}
        return {**ends, "routed": routed, "vlan_id": vlan, "hops": hops, "warnings": warnings}

    # --- VLANs ---

    def _groups(self, vlan: int, members: set[int]) -> list[list[int]]:
        left, groups = set(members), []
        while left:
            group, queue = [], [min(left, key=lambda i: self.switches[i].name)]
            left.discard(queue[0])
            while queue:
                at = queue.pop()
                group.append(at)
                for peer, port in self.links[at].items():
                    if peer in left and allows(port, vlan) and allows(self.links[peer].get(at), vlan):
                        left.discard(peer)
                        queue.append(peer)
            groups.append(group)
        return groups

    def vlan_report(self) -> dict[str, Any]:
        access, trunk, macs = Counter(), Counter(), Counter()
        numbers = {v for by in self.vlans.values() for v in by}
        for (sid, _), p in self.ports.items():
            if p.port_type == "access" and p.native_vlan is not None:
                access[sid, p.native_vlan] += 1
            elif p.port_type == "trunk":
                for v in self.vlans[sid]:
                    trunk[sid, v] += allows(p, v)
        for h in self.hosts:
            if not h["uplink"]:
                macs[h["entry"].switch_id, h["entry"].vlan_id] += 1
        out = []
        for vlan in sorted(numbers):
            members = {sid for sid, by in self.vlans.items() if vlan in by and sid in self.switches}
            names = sorted({self.vlans[sid][vlan] for sid in members})
            warnings = []
            if vlan != 1:  # the default one exists everywhere, used or not
                if len({n.strip().lower() for n in names}) > 1:
                    warnings.append({"text": f"O nome muda entre switches: {', '.join(names)}."})
                groups = self._groups(vlan, members)
                joined = [g for g in groups if any(o is not g and self._route(g[0], o[0]) for o in groups)]
                if len(joined) > 1:
                    text = "; ".join(", ".join(sorted(self.switches[i].name for i in g)) for g in joined)
                    warnings.append({"text": f"Não passa de um grupo de switches a outro: {text}. É normal se a VLAN for local de cada lado."})
            rows = [{
                "switch_id": sid, "switch_name": self.switches[sid].name, "site_name": self.site(self.switches[sid]), "vlan_name": self.vlans[sid][vlan],
                "access_ports": access[sid, vlan], "trunk_ports": trunk[sid, vlan], "mac_count": macs[sid, vlan],
            } for sid in sorted(members, key=lambda i: self.switches[i].name)]
            out.append({
                "vlan_id": vlan, "primary_name": names[0], "names": names, "switch_count": len(rows), "total_switches": len(self.switches), "warnings": warnings, "switches": rows,
                **{k: sum(r[k] for r in rows) for k in ("access_ports", "trunk_ports", "mac_count")},
            })
        return {"total_vlans": len(out), "total_switches": len(self.switches), "with_warnings": sum(bool(v["warnings"]) for v in out), "vlans": out}
