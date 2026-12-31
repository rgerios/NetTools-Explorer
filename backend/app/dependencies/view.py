"""Reads the dependencies of a period: conversations, graph and VLAN matrix."""

import ipaddress
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.analytics.flows import Sites, locate
from app.capacity.cloud import CloudNames
from app.capacity.days import local_day
from app.dependencies.days import DYNAMIC, INTERNET, get_settings
from app.dependencies.policy import Policy
from app.detection.baseline import get_settings as detection_settings
from app.flows.inventory import NetworkNames
from app.flows.names import AppNames, host_names
from app.models import DependencyDay, KnownNetwork, PolicyRule, Site, Vlan

NODES = 24
UNKNOWN = "Não identificado"


class Hosts:
    """What is known of each address."""

    def __init__(self, db: Session, ips: set[str], macs: dict[str, Optional[str]], since: date):
        networks = NetworkNames(db)
        self.sites, self.cloud, self.macs = Sites(db, networks, locate(db)), CloudNames(db), macs
        self.known = sorted(((ipaddress.ip_network(n.cidr), n) for n in db.query(KnownNetwork).filter(KnownNetwork.status != "container")), key=lambda x: -x[0].prefixlen)
        self.names = host_names(db, ips - {INTERNET})
        self.vlans = self._vlans(db, since)
        self.cache: dict[str, dict] = {}

    @staticmethod
    def _vlans(db: Session, since: date) -> dict[str, int]:
        """VLAN in which each host was mostly seen at its own port."""
        votes: dict[str, Counter] = defaultdict(Counter)
        d = DependencyDay
        for ip, vlan in ((d.client, d.client_vlan), (d.server, d.server_vlan)):
            for host, number, samples in db.query(ip, vlan, func.sum(d.samples)).filter(d.day >= since, vlan.isnot(None)).group_by(ip, vlan):
                votes[host][number] += int(samples)
        return {ip: v.most_common(1)[0][0] for ip, v in votes.items()}

    def __getitem__(self, ip: str) -> dict:
        if ip not in self.cache:
            self.cache[ip] = self._host(ip)
        return self.cache[ip]

    def _host(self, ip: str) -> dict:
        if ip == INTERNET:
            return dict(ip=ip, name="Internet", address=None, public=True, region=None, site_id=None, site=None, network="Internet", network_key=INTERNET, vlan=None)
        address = ipaddress.ip_address(ip)
        found = [(n, row) for n, row in self.known if n.version == address.version and address in n]
        site_id = self.sites.find(ip, self.macs.get(ip))
        public = address.is_global and not found
        region = self.cloud.region(ip) if public else None
        subnet = next(((str(n), row.name) for n, row in found if n.num_addresses > 1), None)
        if public:
            network = (f"aws:{region}", f"AWS {region}") if region else (INTERNET, "Internet")
        elif subnet:
            network = (subnet[0], f"{subnet[1]} ({subnet[0]})")
        else:
            guess = str(ipaddress.ip_network(f"{ip}/{24 if address.version == 4 else 64}", strict=False))
            network = (guess, guess)
        stated = next((row.vlan for _, row in found if row.vlan), None)
        return dict(ip=ip, name=self.names.get(ip), address=address, public=public, region=region, site_id=site_id, site=self.sites.names.get(site_id),
                    network=network[1], network_key=network[0], vlan=stated or self.vlans.get(ip))


def group_of(host: dict, level: str) -> tuple[str, str]:
    if host["public"] or level == "network":
        return host["network_key"], host["network"]
    if level == "asset":
        return host["ip"], host["name"] or host["ip"]
    return (f"site:{host['site_id']}", host["site"]) if host["site_id"] else ("unknown", UNKNOWN)


class Conversations:
    """Every conversation of the period. A public address keeps its identity
    only in the details of one asset; otherwise it is the internet or a cloud
    region."""

    def __init__(self, db: Session, days: int, ip: Optional[str] = None, now: Optional[datetime] = None):
        self.db, self.days, self.ip = db, days, ip
        self.settings = get_settings(db)
        today = local_day(now or datetime.utcnow(), ZoneInfo(detection_settings(db).timezone))
        self.since, self.until = today - timedelta(days=days - 1), today
        self.before = self.since - timedelta(days=days)
        self.first_day = db.query(func.min(DependencyDay.day)).scalar()
        # Without the whole earlier period, everything would look new.
        self.comparable = self.first_day is not None and self.first_day <= self.before
        self.apps, self.rate = AppNames(db), 0
        self.rows = self._load()

    def _load(self) -> list[dict]:
        d = DependencyDay
        q = self.db.query(d)
        if self.ip:
            q = q.filter(or_(d.client == self.ip, d.server == self.ip))
        key = (d.client, d.server, d.protocol, d.service_port)
        found = q.filter(d.day >= self.since).with_entities(
            *key, func.sum(d.bytes), func.sum(d.packets), func.sum(d.samples), func.max(d.rate), func.bool_and(d.attempt),
            func.count(func.distinct(d.day)), func.min(d.first_seen), func.max(d.last_seen), func.max(d.client_mac), func.max(d.server_mac),
        ).group_by(*key).all()
        macs = {}
        for r in found:
            macs[r[0]], macs[r[1]] = r[12] or macs.get(r[0]), r[13] or macs.get(r[1])
        self.hosts = Hosts(self.db, set(macs), macs, min(self.since, self.until - timedelta(days=30)))
        self.policy = Policy(self.db.query(PolicyRule).order_by(PolicyRule.position, PolicyRule.id).all())
        merged: dict[tuple, dict] = {}
        for client, server, protocol, port, size, packets, samples, rate, attempt, days, first, last, _, _ in found:
            c, s = self.hosts[client], self.hosts[server]
            self.rate = max(self.rate, rate)
            shown = server if self.ip or not s["public"] else s["network_key"]
            rule = self.policy.find(c, s, protocol, port) if self.policy.rules else None
            place = client, shown, protocol, port, rule and rule.id
            row = merged.get(place)
            if row is None:
                merged[place] = dict(
                    client=c, server=s, server_key=shown, protocol=protocol, port=port, bytes=int(size), packets=int(packets), samples=int(samples),
                    attempt=attempt, days=days, rule=rule, first_seen=first, last_seen=last,
                )
                continue
            for field, value in (("bytes", size), ("packets", packets), ("samples", samples)):
                row[field] += int(value)
            row["attempt"] = row["attempt"] and attempt
            row["days"] = max(row["days"], days)
            row["first_seen"], row["last_seen"] = min(row["first_seen"], first), max(row["last_seen"], last)
        earlier = self._earlier(q, key) if self.comparable else set()
        for row in merged.values():
            c, s = row["client"], row["server"]
            row["app"] = self.app_label(row["protocol"], row["port"])
            row["rare"] = row["samples"] <= self.settings.rare_samples
            row["new"] = self.comparable and not row["attempt"] and self._identity(c["ip"], s, row["protocol"], row["port"]) not in earlier
            row["verdict"] = None if not self.policy.rules else row["rule"].action if row["rule"] else "uncovered"
        return sorted(merged.values(), key=lambda r: -r["bytes"])

    @staticmethod
    def _identity(client: str, server: dict, protocol: int, port: Optional[int]) -> tuple:
        """Public addresses of a service change all the time: compared as one."""
        return client, INTERNET if server["public"] else server["ip"], protocol, port

    def _earlier(self, q, key) -> set[tuple]:
        d = DependencyDay
        rows = q.filter(d.day >= self.before, d.day < self.since, d.attempt.is_(False)).with_entities(*key).distinct()
        return {self._identity(c, self.hosts[s], proto, port) for c, s, proto, port in rows}

    def app_label(self, protocol: int, port: Optional[int]) -> str:
        if port == DYNAMIC:
            return f"{'TCP' if protocol == 6 else 'UDP'}, porta dinâmica ({DYNAMIC} ou acima)"
        return self.apps.label(protocol, port)

    def pick(self, only: str = "all") -> list[dict]:
        test = {
            "all": lambda r: True,
            "new": lambda r: r["new"],
            "rare": lambda r: r["rare"] and not r["attempt"],
            "attempt": lambda r: r["attempt"],
            "deny": lambda r: r["verdict"] == "deny",
            "uncovered": lambda r: r["verdict"] == "uncovered" and not r["attempt"],
        }[only]
        return [r for r in self.rows if test(r)]

    def info(self) -> dict[str, Any]:
        # Seen with 95% certainty: 1 - (1 - 1/rate)^packets >= 0.95
        sure = math.ceil(math.log(0.05) / math.log(1 - 1 / self.rate)) if self.rate > 1 else 0
        return {
            "days": self.days, "since": self.since, "until": self.until, "first_day": self.first_day,
            "comparable": self.comparable, "before": self.before, "needed_days": 2 * self.days,
            "history_days": (self.until - self.first_day).days + 1 if self.first_day else 0,
            "sampling_rate": self.rate, "sure_packets": sure, "rare_samples": self.settings.rare_samples,
            "has_policy": bool(self.policy.rules),
        }

    def counts(self) -> dict[str, int]:
        return {k: len(self.pick(k)) for k in ("all", "new", "rare", "attempt", "deny", "uncovered")}


def _side(host: dict) -> dict:
    return {k: host[k] for k in ("ip", "name", "site", "network", "vlan", "public", "region")}


def row_out(r: dict, detailed: bool) -> dict:
    server = _side(r["server"])
    if r["server"]["public"] and not detailed:
        server |= {"ip": None, "name": r["server"]["network"]}
    return {
        "client": _side(r["client"]) | ({"ip": None} if r["client"]["ip"] == INTERNET else {}), "server": server,
        **{k: r[k] for k in ("protocol", "port", "app", "bytes", "packets", "samples", "days", "first_seen", "last_seen", "attempt", "rare", "new", "verdict")},
        "rule": r["rule"].name if r["rule"] else None,
    }


def graph(c: Conversations, level: str, only: str = "all", focus: Optional[str] = None) -> dict[str, Any]:
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str], dict] = {}

    def node(host: dict) -> dict:
        key, label = group_of(host, level)
        return nodes.setdefault(key, {"key": key, "label": label, "bytes": 0, "inside": 0, "assets": set()})

    for r in c.pick(only):
        if r["attempt"] and only != "attempt":
            continue
        a, b = node(r["client"]), node(r["server"])
        a["assets"].add(r["client"]["ip"])
        b["assets"].add(r["server_key"])
        if a is b:
            a["inside"] += r["bytes"]
            continue
        edge = edges.setdefault((a["key"], b["key"]), {"src": a["key"], "dst": b["key"], "bytes": 0, "conversations": 0, "new": 0, "deny": 0, "apps": Counter()})
        edge["bytes"] += r["bytes"]
        edge["conversations"] += 1
        edge["new"] += r["new"]
        edge["deny"] += r["verdict"] == "deny"
        edge["apps"][r["app"]] += r["bytes"]
        a["bytes"] += r["bytes"]
        b["bytes"] += r["bytes"]
    if focus in nodes:
        near = {k for e in edges for k in e if focus in e} | {focus}
        edges = {k: e for k, e in edges.items() if focus in k}
        nodes = {k: n for k, n in nodes.items() if k in near}
        volume = Counter()
        for (a, b), e in edges.items():
            volume[b if a == focus else a] += e["bytes"]
        order = [focus] + [k for k, _ in volume.most_common()]
    else:
        order = sorted(nodes, key=lambda k: -(nodes[k]["bytes"] or nodes[k]["inside"] / 1e18))
    shown = order[:NODES]
    return {
        "nodes": [{**nodes[k], "assets": len(nodes[k]["assets"])} for k in shown],
        "edges": [
            {**e, "apps": [name for name, _ in e["apps"].most_common(4)]}
            for e in sorted(edges.values(), key=lambda e: -e["bytes"]) if e["src"] in shown and e["dst"] in shown
        ],
        "more_nodes": len(order) - len(shown),
    }


def vlan_matrix(c: Conversations, site_id: Optional[int] = None) -> dict[str, Any]:
    names: dict[int, Counter] = defaultdict(Counter)
    for number, name in c.db.query(Vlan.vlan_id, Vlan.name):
        names[number][name] += 1
    cells: dict[tuple[str, str], dict] = {}
    totals: Counter = Counter()

    def key(host: dict) -> str:
        return INTERNET if host["public"] else str(host["vlan"] or "unknown")

    for r in c.rows:
        if r["attempt"] or site_id and site_id not in (r["client"]["site_id"], r["server"]["site_id"]):
            continue
        pair = key(r["client"]), key(r["server"])
        cell = cells.setdefault(pair, {"client": pair[0], "server": pair[1], "bytes": 0, "conversations": 0, "new": 0, "deny": 0, "apps": Counter()})
        cell["bytes"] += r["bytes"]
        cell["conversations"] += 1
        cell["new"] += r["new"]
        cell["deny"] += r["verdict"] == "deny"
        cell["apps"][r["app"]] += r["bytes"]
        for k in set(pair):
            totals[k] += r["bytes"]
    order = sorted(totals, key=lambda k: (not k.isdecimal(), int(k) if k.isdecimal() else 0, k))

    def label(k: str) -> str:
        if not k.isdecimal():
            return {"internet": "Internet", "unknown": "VLAN desconhecida"}[k]
        name = names[int(k)].most_common(1)
        return f"{k} {name[0][0]}" if name else k

    return {
        "vlans": [{"key": k, "label": label(k)} for k in order],
        "cells": [{**v, "apps": [n for n, _ in v["apps"].most_common(4)]} for v in cells.values()],
    }
