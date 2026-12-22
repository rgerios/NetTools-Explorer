"""Volume between sites, to the internet and to the cloud, and what it costs."""

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics.flows import Sites, locate
from app.capacity.cloud import CloudNames, cloud_row
from app.capacity.days import get_settings
from app.flows.inventory import NetworkNames
from app.models import FlowRollup, Site, TransferPrice

TOP = 40
GB = 1024**3  # as in the AWS bill
UNKNOWN = ("unknown", "Não identificado")


def _kind(zone: str) -> str:
    return zone.partition(":")[0]


def category(src: str, dst: str) -> str:
    kinds = {_kind(src), _kind(dst)}
    if "aws" in kinds:
        return "aws"
    if "internet" in kinds:
        return "internet"
    if "unknown" in kinds:
        return "unknown"
    return "inside" if src == dst else "between"


def _fits(rule: str, zone: str) -> Optional[int]:
    """How specific the match is; None when there is none."""
    if rule == zone:
        return 2
    if rule == "any":
        return 0
    return 1 if rule == _kind(zone) else None


def pick_price(prices: list[TransferPrice], src: str, dst: str) -> Optional[TransferPrice]:
    """The most specific one, so no volume is charged twice."""
    best, score = None, -1
    for p in prices:
        a, b = _fits(p.src, src), _fits(p.dst, dst)
        if a is not None and b is not None and a + b > score:
            best, score = p, a + b
    return best


def zone_label(zone: str, sites: dict[int, str]) -> str:
    kind, _, detail = zone.partition(":")
    if kind == "site":
        return sites.get(int(detail), "Localidade removida") if detail else "Qualquer localidade"
    if kind == "aws":
        return f"AWS {detail}" if detail else "AWS, qualquer região"
    return {"internet": "Internet", "unknown": UNKNOWN[1], "any": "Qualquer lugar"}[kind]


def traffic_matrix(db: Session, days: int, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    since = now - timedelta(days=days)
    flow = FlowRollup
    base = db.query(flow).filter(flow.resolution == 3600, flow.bucket >= since, flow.counted.is_(True))
    sites, cloud = Sites(db, NetworkNames(db), locate(db)), CloudNames(db)
    zones: dict[str, str] = {}

    def zone(ip: str, mac: Optional[str]) -> str:
        if ip not in zones:
            if ip == "outros":
                zones[ip] = "unknown"
            else:
                key, _ = sites.group(ip, mac)
                region = cloud.region(ip) if key == "internet" else None
                zones[ip] = f"aws:{region}" if region else key if key in ("internet", "unknown") else f"site:{key}"
        return zones[ip]

    volumes: dict[tuple[str, str], int] = {}
    small = 0
    for src, dst, src_mac, dst_mac, size in base.with_entities(
        flow.src_ip, flow.dst_ip, func.max(flow.src_mac), func.max(flow.dst_mac), func.sum(flow.bytes)
    ).group_by(flow.src_ip, flow.dst_ip):
        pair = (zone(src, src_mac), zone(dst, dst_mac))
        volumes[pair] = volumes.get(pair, 0) + int(size)
        if src == "outros":
            small += int(size)

    first = db.query(func.min(flow.bucket)).filter(flow.resolution == 3600, flow.bucket >= since).scalar()
    covered = (now - first).total_seconds() / 86400 if first else 0.0
    prices = db.query(TransferPrice).order_by(TransferPrice.id).all()
    charged: dict[int, int] = {}
    totals: dict[str, int] = {}
    for (src, dst), size in volumes.items():
        kind = category(src, dst)
        totals[kind] = totals.get(kind, 0) + size
        price = pick_price(prices, src, dst)
        if price:
            charged[price.id] = charged.get(price.id, 0) + size
    names = {s.id: s.name for s in db.query(Site)}
    costs = []
    if covered >= 1:
        for p in prices:
            volume = charged.get(p.id, 0) / GB / covered * 30
            costs.append({"id": p.id, "name": p.name, "gb_month": volume, "cost_month": max(volume - p.free_gb, 0) * p.price_per_gb})
    total = sum(volumes.values())
    ordered = sorted(volumes.items(), key=lambda v: -v[1])
    return {
        "days": days,
        "since": first,
        "covered_days": covered,
        "total_bytes": total,
        "small_bytes": small,
        "categories": totals,
        "pairs": [
            {"src": zone_label(a, names), "dst": zone_label(b, names), "category": category(a, b), "bytes": size, "pct": 100 * size / total if total else 0}
            for (a, b), size in ordered[:TOP]
        ],
        "more_pairs": max(len(ordered) - TOP, 0),
        "costs": costs,
        "currency": get_settings(db).currency,
        "aws_ready": bool(cloud_row(db).ranges),
    }
