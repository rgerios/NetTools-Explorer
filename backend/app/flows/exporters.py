"""Which switch each sFlow exporter is. The address a switch writes in its
sFlow is often not the one it is managed by, for example of a routed VLAN."""

import re
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import FlowRecord, FlowRollup, SflowExporter, SflowInterface, Switch, SwitchConfigSnapshot

_ADDRESS = re.compile(r"^\s*ip(?:v4)? address (\d+(?:\.\d+){3})\b", re.IGNORECASE | re.MULTILINE)


def switches_by_agent(db: Session) -> dict[str, Switch]:
    by_id = {s.id: s for s in db.query(Switch)}
    linked = db.query(SflowExporter.agent_ip, SflowExporter.switch_id).filter(SflowExporter.switch_id.isnot(None))
    # The registered address wins.
    return {ip: by_id[sid] for ip, sid in linked if sid in by_id} | {s.ip_address: s for s in by_id.values()}


def link(db: Session, exporter: SflowExporter, switch_id: Optional[int]) -> None:
    """Without commit. What was already received goes along, so that the
    filters by switch find it."""
    if exporter.switch_id == switch_id:
        return
    exporter.switch_id = switch_id
    for model in (FlowRecord, FlowRollup):
        db.execute(update(model).where(model.agent_ip == exporter.agent_ip).values(switch_id=switch_id))
    # Names found through the previous switch no longer hold.
    db.execute(
        update(SflowInterface)
        .where(SflowInterface.agent_ip == exporter.agent_ip, SflowInterface.name_source.in_(("snmp", "mac", "order")))
        .values(name=None, name_source=None)
    )
    db.execute(update(SflowInterface).where(SflowInterface.agent_ip == exporter.agent_ip).values(role_auto=None))


def link_by_configuration(db: Session) -> None:
    """The saved configuration says which addresses each switch has."""
    registered = {ip for (ip,) in db.query(Switch.ip_address)}
    waiting = [
        e for e in db.query(SflowExporter).filter(SflowExporter.switch_id.is_(None), SflowExporter.switch_manual.is_(False))
        if e.agent_ip not in registered
    ]
    if not waiting:
        return
    latest = (
        db.query(SwitchConfigSnapshot.switch_id, SwitchConfigSnapshot.raw_config)
        .distinct(SwitchConfigSnapshot.switch_id)
        .order_by(SwitchConfigSnapshot.switch_id, SwitchConfigSnapshot.snapshot_date.desc())
    )
    owners: dict[str, set[int]] = {}
    for switch_id, config in latest:
        for ip in _ADDRESS.findall(config):
            owners.setdefault(ip, set()).add(switch_id)
    for e in waiting:
        found = owners.get(e.agent_ip, set())
        if len(found) == 1:  # an address in two switches says nothing
            link(db, e, next(iter(found)))
