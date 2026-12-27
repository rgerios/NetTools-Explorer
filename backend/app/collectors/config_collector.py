import hashlib
import re
from datetime import date
from typing import Optional

from netmiko import ConnectHandler
from sqlalchemy.orm import Session

from app.collectors.switch_collector import _build_conn_params
from app.models import Switch, SwitchConfigSnapshot


def _hash_config(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _diff_counts(old_text: Optional[str], new_text: str) -> tuple[int, int]:
    """Quick added/removed line counts (order-insensitive) for summaries and feeds."""
    if old_text is None:
        return 0, 0
    old_lines = set(old_text.splitlines())
    new_lines = set(new_text.splitlines())
    added = len(new_lines - old_lines)
    removed = len(old_lines - new_lines)
    return added, removed


_REFUSED = re.compile(r"^\s*[%^]?\s*(?:error:?\s*)?(?:invalid input|unrecognized|unknown|incomplete|ambiguous|illegal|command not found|permission denied|authorization failed|not authorized|insufficient)", re.IGNORECASE | re.MULTILINE)


def check_config(text: str) -> str:
    """A refusal of the switch saved as its configuration would show as if
    everything had been erased."""
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 10 and (not lines or _REFUSED.search(text)):
        raise RuntimeError(f"o switch não devolveu a configuração: {' '.join(text.split())[:200] or 'resposta vazia'}")
    return text


def fetch_running_config(switch: Switch) -> str:
    """Connect to the switch and retrieve its running configuration."""
    with ConnectHandler(**_build_conn_params(switch, timeout=20)) as conn:
        if switch.enable_secret:
            conn.enable()
        return check_config(conn.send_command("show running-config"))


def capture_switch_config(
    switch: Switch, db: Session, snapshot_date: Optional[date] = None
) -> SwitchConfigSnapshot:
    """Capture the switch's current config and store (or update) today's
    daily snapshot, flagging whether it changed from the most recent prior day."""
    snapshot_date = snapshot_date or date.today()
    raw = fetch_running_config(switch).replace("\x00", "")
    config_hash = _hash_config(raw)

    previous = (
        db.query(SwitchConfigSnapshot)
        .filter(
            SwitchConfigSnapshot.switch_id == switch.id,
            SwitchConfigSnapshot.snapshot_date < snapshot_date,
        )
        .order_by(SwitchConfigSnapshot.snapshot_date.desc())
        .first()
    )
    lines_added, lines_removed = _diff_counts(previous.raw_config if previous else None, raw)
    changed = previous is not None and previous.config_hash != config_hash

    snapshot = (
        db.query(SwitchConfigSnapshot)
        .filter(
            SwitchConfigSnapshot.switch_id == switch.id,
            SwitchConfigSnapshot.snapshot_date == snapshot_date,
        )
        .first()
    )
    if snapshot:
        snapshot.raw_config = raw
        snapshot.config_hash = config_hash
        snapshot.changed_from_previous = changed
        snapshot.lines_added = lines_added
        snapshot.lines_removed = lines_removed
    else:
        snapshot = SwitchConfigSnapshot(
            switch_id=switch.id,
            snapshot_date=snapshot_date,
            raw_config=raw,
            config_hash=config_hash,
            changed_from_previous=changed,
            lines_added=lines_added,
            lines_removed=lines_removed,
        )
        db.add(snapshot)

    db.commit()
    db.refresh(snapshot)
    return snapshot
