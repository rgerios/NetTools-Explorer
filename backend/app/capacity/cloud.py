"""Public address ranges of AWS, to tell cloud from the rest of the internet."""

import ipaddress
import json
from datetime import datetime, timedelta
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import CloudRanges

URL = "https://ip-ranges.amazonaws.com/ip-ranges.json"
MAX_BYTES = 20_000_000
REFRESH = timedelta(days=1)
RETRY = timedelta(hours=1)


def cloud_row(db: Session) -> CloudRanges:
    row = db.get(CloudRanges, "aws")
    if row is None:
        row = CloudRanges(provider="aws", ranges=[])
        db.add(row)
        db.commit()
    return row


def parse(content: bytes) -> tuple[Optional[str], list[list[str]]]:
    """(publication, [[network, region]])"""
    try:
        data = json.loads(content)
        found = [(p["ip_prefix"], p["region"]) for p in data["prefixes"]] + [(p["ipv6_prefix"], p["region"]) for p in data.get("ipv6_prefixes", [])]
        ranges = sorted({(str(ipaddress.ip_network(cidr)), str(region)[:40]) for cidr, region in found})
    except (ValueError, KeyError, TypeError, AttributeError):
        ranges = []
    if not ranges:
        raise ValueError("O arquivo não é o ip-ranges.json publicado pela AWS")
    return str(data.get("createDate") or "")[:40] or None, [list(r) for r in ranges]


def store(db: Session, content: bytes, now: Optional[datetime] = None) -> None:
    published, ranges = parse(content)
    row = cloud_row(db)
    row.published, row.ranges, row.updated_at, row.error = published, ranges, now or datetime.utcnow(), None
    db.commit()


def download(db: Session) -> None:
    """Only asks for a public file; nothing about the network is sent."""
    row = cloud_row(db)
    row.tried_at = datetime.utcnow()
    db.commit()
    try:
        content = b""
        with httpx.stream("GET", URL, timeout=20) as r:
            r.raise_for_status()
            for part in r.iter_bytes():
                content += part
                if len(content) > MAX_BYTES:
                    raise ValueError("Arquivo maior que o esperado")
        store(db, content)
    except (httpx.HTTPError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "Não foi possível baixar da AWS. Verifique se o servidor acessa a internet ou envie o arquivo."
        row.error = reason[:255]
        db.commit()


def refresh_if_due() -> None:
    db = SessionLocal()
    try:
        row, now = cloud_row(db), datetime.utcnow()
        if row.auto_update and (row.updated_at is None or now - row.updated_at > REFRESH) and (row.tried_at is None or now - row.tried_at > RETRY):
            download(db)
    finally:
        db.close()


class CloudNames:
    """Region of an address, by its most specific range."""

    def __init__(self, db: Session):
        self.tables: dict[tuple[int, int], dict[int, str]] = {}
        for cidr, region in cloud_row(db).ranges:
            address, _, length = cidr.partition("/")
            network = ipaddress.ip_address(address)
            shift = network.max_prefixlen - int(length)
            self.tables.setdefault((network.version, shift), {})[int(network) >> shift] = region
        self.order = sorted(self.tables)

    def region(self, ip: str) -> Optional[str]:
        address = ipaddress.ip_address(ip)
        value = int(address)
        for version, shift in self.order:  # smallest networks first
            if version == address.version:
                region = self.tables[version, shift].get(value >> shift)
                if region:
                    return region
        return None
