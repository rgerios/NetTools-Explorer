"""Creates and upgrades the database schema. Every container runs it at start."""

import secrets

from sqlalchemy import text

from app.database import Base, engine
from app import models  # noqa: F401  (registers the tables)

# create_all() never alters existing tables, so columns added to them after a
# deployment already exists have to be added here.
_COLUMNS = (
    ("switch_metrics", "reachable BOOLEAN"),
    ("switches", "snmp_version VARCHAR(4)"),
    ("switches", "neighbors_at TIMESTAMP"),
    ("switches", "snmp_port INTEGER"),
    ("switches", "snmp_community TEXT"),
    ("switches", "snmp_username VARCHAR(64)"),
    ("switches", "snmp_auth_protocol VARCHAR(12)"),
    ("switches", "snmp_auth_password TEXT"),
    ("switches", "snmp_priv_protocol VARCHAR(12)"),
    ("switches", "snmp_priv_password TEXT"),
    ("diagnostic_settings", "poe_used_pct DOUBLE PRECISION NOT NULL DEFAULT 80"),
    ("automation_settings", "flow_retention_days INTEGER DEFAULT 30"),
    ("automation_settings", "flow_5m_retention_days INTEGER NOT NULL DEFAULT 90"),
    ("automation_settings", "flow_1h_retention_days INTEGER NOT NULL DEFAULT 395"),
    ("automation_settings", "sflow_silent_minutes INTEGER NOT NULL DEFAULT 10"),
    ("automation_settings", "firewall_retention_days INTEGER NOT NULL DEFAULT 30"),
    ("automation_settings", "dependency_retention_days INTEGER NOT NULL DEFAULT 180"),
    ("known_networks", "vlan INTEGER"),
    ("known_networks", "status VARCHAR(16) NOT NULL DEFAULT 'active'"),
    ("known_networks", "description VARCHAR(255)"),
    ("arp_entries", "read_at TIMESTAMP"),
    ("switch_metrics", "jitter_ms DOUBLE PRECISION"),
    ("stp_vlan_instances", "mode VARCHAR(24)"),
    ("stp_vlan_instances", "topology_changes INTEGER"),
    ("stp_vlan_instances", "last_change_at TIMESTAMP"),
    ("stp_vlan_instances", "changes_per_hour DOUBLE PRECISION"),
    ("alerts", "judged_at TIMESTAMP"),
    ("alerts", "judged_by VARCHAR(64)"),
    ("sflow_interfaces", "capacity_bps BIGINT"),
    ("sflow_interfaces", "data_since TIMESTAMP"),
    ("sflow_exporters", "switch_id INTEGER REFERENCES switches(id) ON DELETE SET NULL"),
    ("sflow_exporters", "switch_manual BOOLEAN NOT NULL DEFAULT FALSE"),
    ("alerts", "kind VARCHAR(24) NOT NULL DEFAULT 'traffic'"),
    ("alerts", "subject VARCHAR(45)"),
    ("alerts", "last_seen_at TIMESTAMP"),
    ("assets", "machine_id INTEGER UNIQUE REFERENCES machines(id) ON DELETE SET NULL"),
    ("flow_records", "to_service BOOLEAN"),
    ("flow_records", "output_if BIGINT"),
    ("flow_records", "tcp_flags INTEGER"),
    ("flow_records", "syn_packets BIGINT NOT NULL DEFAULT 0"),
    ("flow_records", "counted BOOLEAN NOT NULL DEFAULT TRUE"),
    ("flow_records", "counted_switch BOOLEAN NOT NULL DEFAULT TRUE"),
)
_LOCK = 7_236_343


def prepare_database() -> None:
    with engine.begin() as conn:
        # The containers start together; one upgrades while the others wait.
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
        first_sflow_health = conn.execute(text("SELECT to_regclass('sflow_exporters') IS NULL")).scalar()
        Base.metadata.create_all(bind=conn)
        for table, column in _COLUMNS:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}"))
        conn.execute(text("INSERT INTO instance_key (id, key) VALUES (1, :key) ON CONFLICT DO NOTHING"), {"key": secrets.token_hex(32)})
        if first_sflow_health:
            # Exporters already in use before authorization existed stay accepted.
            conn.execute(
                text(
                    "INSERT INTO sflow_exporters (agent_ip, authorized, first_seen, last_seen, last_flow_at, sampling_rate) "
                    "SELECT agent_ip, TRUE, min(bucket), max(bucket), max(bucket), max(sampling_rate) FROM flow_records GROUP BY agent_ip"
                )
            )
