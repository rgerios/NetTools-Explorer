from datetime import date, datetime
from typing import Optional

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="analyst")  # admin | analyst
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    color: Mapped[str] = mapped_column(String(32), default="#10b981")

    switches: Mapped[list["Switch"]] = relationship(back_populates="site")


class Switch(Base):
    __tablename__ = "switches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    vendor: Mapped[str] = mapped_column(String(64), default="cisco_ios")
    protocol: Mapped[str] = mapped_column(String(16), default="ssh")  # ssh | telnet
    port: Mapped[int] = mapped_column(Integer, default=22)
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    enable_secret: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Optional, read only. NULL version = not used.
    snmp_version: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)  # 2c | 3
    snmp_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    snmp_community: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # encrypted, like the two passwords
    snmp_username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    snmp_auth_protocol: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    snmp_auth_password: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snmp_priv_protocol: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    snmp_priv_password: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    hostname: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    os_version: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="unknown")  # online | offline | unknown
    last_collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    neighbors_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # last LLDP/CDP reading
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # passive_deletes: PostgreSQL removes the history; loading it here first
    # would bring millions of rows to memory.
    ports: Mapped[list["SwitchPort"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    vlans: Mapped[list["Vlan"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    mac_entries: Mapped[list["MacEntry"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    syslogs: Mapped[list["SyslogMessage"]] = relationship(back_populates="switch", passive_deletes=True)
    stp_instances: Mapped[list["StpVlanInstance"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    metrics: Mapped[list["SwitchMetric"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    config_snapshots: Mapped[list["SwitchConfigSnapshot"]] = relationship(back_populates="switch", cascade="all, delete-orphan", passive_deletes=True)
    site: Mapped[Optional["Site"]] = relationship(back_populates="switches")


class SwitchHardware(Base):
    """Last SNMP reading of a switch. See app/collectors/hardware.py."""

    __tablename__ = "switch_hardware"

    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tried_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)  # of the last try


class ArpEntry(Base):
    """Which IP each MAC uses, according to the switch that routes for them."""

    __tablename__ = "arp_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    ip_address: Mapped[str] = mapped_column(String(45))
    mac: Mapped[str] = mapped_column(String(12), index=True)  # digits only
    interface: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    vlan_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # NULL on rows older than this column


class SwitchMetric(Base):
    __tablename__ = "switch_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(nullable=True)
    packet_loss_pct: Mapped[float] = mapped_column(default=0.0)
    # Answered ICMP or its management port. NULL on samples older than this column.
    reachable: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    jitter_ms: Mapped[Optional[float]] = mapped_column(nullable=True)
    cpu_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    switch: Mapped["Switch"] = relationship(back_populates="metrics")


class SwitchPort(Base):
    __tablename__ = "switch_ports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="down")  # up | down | err-disabled
    speed: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    duplex: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    port_type: Mapped[str] = mapped_column(String(32), default="access")  # access | trunk | routed
    native_vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    allowed_vlans: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    is_uplink: Mapped[bool] = mapped_column(Boolean, default=False)
    uplink_remote_device: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    uplink_remote_port: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    connected_device_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # phone | host | ap
    connected_device_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    connected_device_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    switch: Mapped["Switch"] = relationship(back_populates="ports")


class SwitchNeighbor(Base):
    """What a device plugged into a port tells of itself by LLDP or CDP.
    A port may have more than one."""

    __tablename__ = "switch_neighbors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    local_port: Mapped[str] = mapped_column(String(64))
    protocol: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))  # switch | phone | ap | host | other
    remote_device: Mapped[str] = mapped_column(String(160))
    remote_port: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    remote_port_description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    remote_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    chassis_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Vlan(Base):
    __tablename__ = "vlans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    vlan_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active")

    switch: Mapped["Switch"] = relationship(back_populates="vlans")


class MacEntry(Base):
    __tablename__ = "mac_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    mac_address: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    vlan_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    port_name: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(32), default="dynamic")
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    switch: Mapped["Switch"] = relationship(back_populates="mac_entries")


class StpVlanInstance(Base):
    __tablename__ = "stp_vlan_instances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    vlan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)  # 0 = one tree for every VLAN (RSTP)
    mode: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    topology_changes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # counter of the switch
    last_change_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    changes_per_hour: Mapped[Optional[float]] = mapped_column(nullable=True)  # since the previous collection
    is_root_bridge: Mapped[bool] = mapped_column(Boolean, default=False)
    root_priority: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    root_address: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    bridge_priority: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bridge_address: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    root_port: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    switch: Mapped["Switch"] = relationship(back_populates="stp_instances")
    ports: Mapped[list["StpPortState"]] = relationship(back_populates="instance", cascade="all, delete-orphan")


class StpRootChange(Base):
    """The switch started following another root bridge."""

    __tablename__ = "stp_root_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    vlan_id: Mapped[int] = mapped_column(Integer)
    old_root: Mapped[str] = mapped_column(String(32))
    new_root: Mapped[str] = mapped_column(String(32))
    seen_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class PingTarget(Base):
    """Destination to ping besides the switches: gateway, internet, server, branch."""

    __tablename__ = "ping_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(255), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    latency_limit_ms: Mapped[Optional[float]] = mapped_column(nullable=True)  # None = the general limit


class PingSample(Base):
    __tablename__ = "ping_samples"
    __table_args__ = (Index("ix_ping_samples_target", "target_id", "recorded_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    target_id: Mapped[int] = mapped_column(ForeignKey("ping_targets.id", ondelete="CASCADE"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(nullable=True)
    jitter_ms: Mapped[Optional[float]] = mapped_column(nullable=True)
    packet_loss_pct: Mapped[float] = mapped_column()


class DiagnosticSettings(Base):
    """Single row (id=1). Limits of the network checks."""

    __tablename__ = "diagnostic_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    loss_warn_pct: Mapped[float] = mapped_column(default=2.0)
    loss_critical_pct: Mapped[float] = mapped_column(default=20.0)
    latency_limit_ms: Mapped[float] = mapped_column(default=100.0)
    jitter_limit_ms: Mapped[float] = mapped_column(default=30.0)
    stp_changes_per_hour: Mapped[float] = mapped_column(default=5.0)
    port_errors_pct: Mapped[float] = mapped_column(default=0.01)  # of the packets of the port
    port_discards_pct: Mapped[float] = mapped_column(default=0.1)
    port_min_events: Mapped[int] = mapped_column(Integer, default=100)  # fewer errors or discards than this are ignored
    poe_used_pct: Mapped[float] = mapped_column(default=80.0)


class ToolSettings(Base):
    """Single row (id=1). Who may test and whether queries may leave the network."""

    __tablename__ = "tool_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_lookups: Mapped[bool] = mapped_column(Boolean, default=False)
    analysts_can_test: Mapped[bool] = mapped_column(Boolean, default=True)


class StpPortState(Base):
    __tablename__ = "stp_port_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("stp_vlan_instances.id", ondelete="CASCADE"), index=True)
    interface: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # root | designated | alternate | backup | disabled
    state: Mapped[str] = mapped_column(String(16), nullable=False)  # forwarding | blocking | learning | listening | disabled
    cost: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    priority: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    instance: Mapped["StpVlanInstance"] = relationship(back_populates="ports")


class SyslogMessage(Base):
    __tablename__ = "syslog_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True, index=True)
    source_ip: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    facility: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    severity: Mapped[int] = mapped_column(Integer, default=6, index=True)
    severity_label: Mapped[str] = mapped_column(String(16), default="INFO")
    mnemonic: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raw_message: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    source_type: Mapped[str] = mapped_column(String(16), default="udp")  # udp | tcp | file

    switch: Mapped[Optional["Switch"]] = relationship(back_populates="syslogs", lazy="joined")

    @property
    def switch_name(self) -> Optional[str]:
        return self.switch.name if self.switch else None


class SwitchConfigSnapshot(Base):
    __tablename__ = "switch_config_snapshots"
    __table_args__ = (UniqueConstraint("switch_id", "snapshot_date", name="uq_switch_config_snapshot_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    switch_id: Mapped[int] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    raw_config: Mapped[str] = mapped_column(Text, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    changed_from_previous: Mapped[bool] = mapped_column(Boolean, default=False)
    lines_added: Mapped[int] = mapped_column(Integer, default=0)
    lines_removed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    switch: Mapped["Switch"] = relationship(back_populates="config_snapshots")


class AppLog(Base):
    __tablename__ = "app_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    level: Mapped[str] = mapped_column(String(16), default="error", index=True)  # info | warning | error
    source: Mapped[str] = mapped_column(String(64), index=True)  # collector | config_capture | ping_monitor | config_snapshot
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    switch: Mapped[Optional["Switch"]] = relationship()


class FlowRecord(Base):
    """sFlow samples of one minute, aggregated by exporter, conversation and
    service. bytes/packets are estimates: sampled values x sampling rate."""

    __tablename__ = "flow_records"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bucket: Mapped[datetime] = mapped_column(DateTime, index=True)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_ip: Mapped[str] = mapped_column(String(45))
    src_ip: Mapped[str] = mapped_column(String(45), index=True)
    dst_ip: Mapped[str] = mapped_column(String(45), index=True)
    protocol: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    service_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    src_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    dst_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    input_if: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    packets: Mapped[int] = mapped_column(BigInteger, default=0)
    samples: Mapped[int] = mapped_column(Integer, default=0)
    sampling_rate: Mapped[int] = mapped_column(Integer, default=0)
    output_if: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    tcp_flags: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # OR of the flags seen
    syn_packets: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")  # SYN without ACK
    # Whether the packets go to the service port, that is, from client to server.
    to_service: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # The same packet can be sampled at several points. counted: this row is the
    # one that adds to network totals. counted_switch: same, within its switch.
    counted: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    counted_switch: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class FlowRollup(Base):
    """FlowRecord aggregated by 5 minutes or 1 hour. Only the largest
    conversations of each exporter keep their identity; the rest are added up
    as "outros", so totals stay right."""

    __tablename__ = "flow_rollups"
    __table_args__ = (Index("ix_flow_rollups_resolution_bucket", "resolution", "bucket"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resolution: Mapped[int] = mapped_column(Integer)  # seconds: 300 | 3600
    bucket: Mapped[datetime] = mapped_column(DateTime)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_ip: Mapped[str] = mapped_column(String(45))
    src_ip: Mapped[str] = mapped_column(String(45))
    dst_ip: Mapped[str] = mapped_column(String(45))
    protocol: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    service_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    src_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    dst_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    input_if: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    output_if: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bytes: Mapped[int] = mapped_column(BigInteger)
    packets: Mapped[int] = mapped_column(BigInteger)
    samples: Mapped[int] = mapped_column(BigInteger)
    sampling_rate: Mapped[int] = mapped_column(Integer)
    counted: Mapped[bool] = mapped_column(Boolean)
    counted_switch: Mapped[bool] = mapped_column(Boolean)


class RollupState(Base):
    """How far each rollup got. The collector moves it back when it stores
    minutes late, so they are aggregated again."""

    __tablename__ = "rollup_state"

    resolution: Mapped[int] = mapped_column(Integer, primary_key=True)
    done_until: Mapped[datetime] = mapped_column(DateTime)


class SflowExporter(Base):
    __tablename__ = "sflow_exporters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_ip: Mapped[str] = mapped_column(String(45), unique=True)
    source_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    # The switch, when it is not registered by this address: found in the saved
    # configurations, or chosen by a person. See app/flows/exporters.py.
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True)
    switch_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # NULL = automatic: accepted when it is one of the registered switches.
    authorized: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_flow_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_counter_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sampling_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class SflowExporterHour(Base):
    __tablename__ = "sflow_exporter_hours"

    agent_ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    datagrams: Mapped[int] = mapped_column(BigInteger, default=0)
    lost: Mapped[int] = mapped_column(BigInteger, default=0)
    flow_samples: Mapped[int] = mapped_column(BigInteger, default=0)
    counter_samples: Mapped[int] = mapped_column(BigInteger, default=0)
    agent_drops: Mapped[int] = mapped_column(BigInteger, default=0)  # samples the switch itself discarded
    restarts: Mapped[int] = mapped_column(Integer, default=0)


class SflowInterface(Base):
    """An interface as sFlow names it (exporter + ifIndex). Separate from
    SwitchPort, whose rows are replaced by every collection."""

    __tablename__ = "sflow_interfaces"
    __table_args__ = (UniqueConstraint("agent_ip", "if_index", name="uq_sflow_interface"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_ip: Mapped[str] = mapped_column(String(45))
    if_index: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name_source: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # manual | sflow | snmp | mac | order
    speed_bps: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    capacity_bps: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)  # contracted, when below the port speed
    oper_up: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # access | internal (link to another exporter, left out of totals) | edge
    role_auto: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    role_manual: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    last_counter_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_ingress_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_egress_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    data_since: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # first counters kept

    @property
    def role(self) -> Optional[str]:
        return self.role_manual or self.role_auto


class InterfaceTraffic(Base):
    """Per interface: what the counters measured next to what the flow samples
    estimate. Rates are bytes over counter_seconds, never over the bucket."""

    __tablename__ = "interface_traffic"
    __table_args__ = (Index("ix_interface_traffic_resolution_bucket", "resolution", "bucket"),)

    interface_id: Mapped[int] = mapped_column(ForeignKey("sflow_interfaces.id", ondelete="CASCADE"), primary_key=True)
    resolution: Mapped[int] = mapped_column(Integer, primary_key=True)  # seconds: 60 | 300 | 3600
    bucket: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    counter_seconds: Mapped[float] = mapped_column(default=0.0)
    in_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    out_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    in_packets: Mapped[int] = mapped_column(BigInteger, default=0)
    out_packets: Mapped[int] = mapped_column(BigInteger, default=0)
    errors: Mapped[int] = mapped_column(BigInteger, default=0)
    discards: Mapped[int] = mapped_column(BigInteger, default=0)
    max_in_bps: Mapped[float] = mapped_column(default=0.0)
    max_out_bps: Mapped[float] = mapped_column(default=0.0)
    est_in_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    est_out_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    # Estimate and samples of exactly the time covered by counter_seconds.
    check_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    check_samples: Mapped[int] = mapped_column(BigInteger, default=0)
    in_samples: Mapped[int] = mapped_column(BigInteger, default=0)
    out_samples: Mapped[int] = mapped_column(BigInteger, default=0)


class InterfaceDay(Base):
    """Traffic of an interface in one local day, in bits per second."""

    __tablename__ = "interface_days"

    interface_id: Mapped[int] = mapped_column(ForeignKey("sflow_interfaces.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    seconds: Mapped[float] = mapped_column()  # covered by the counters
    in_avg: Mapped[float] = mapped_column()
    out_avg: Mapped[float] = mapped_column()
    in_p95: Mapped[float] = mapped_column()
    out_p95: Mapped[float] = mapped_column()
    in_max: Mapped[float] = mapped_column()
    out_max: Mapped[float] = mapped_column()


class CapacitySettings(Base):
    """Single row (id=1)."""

    __tablename__ = "capacity_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    limit_pct: Mapped[float] = mapped_column(default=80.0)  # of the capacity: saturated, and target of the projection
    idle_pct: Mapped[float] = mapped_column(default=5.0)
    min_history_days: Mapped[int] = mapped_column(Integer, default=56)
    trend_days: Mapped[int] = mapped_column(Integer, default=180)  # most history used
    horizon_days: Mapped[int] = mapped_column(Integer, default=365)
    horizon_factor: Mapped[float] = mapped_column(default=2.0)  # projects at most this many times the history
    min_day_coverage_pct: Mapped[float] = mapped_column(default=50.0)
    currency: Mapped[str] = mapped_column(String(8), default="US$")

    days_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)  # last day in interface_days


class CloudRanges(Base):
    __tablename__ = "cloud_ranges"

    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    ranges: Mapped[list] = mapped_column(JSON)  # [[network, region]]
    published: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tried_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    auto_update: Mapped[bool] = mapped_column(Boolean, default=False)


class TransferPrice(Base):
    """Price of the volume from one place to another: any | internet | site |
    site:ID | aws | aws:REGION."""

    __tablename__ = "transfer_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    src: Mapped[str] = mapped_column(String(48))
    dst: Mapped[str] = mapped_column(String(48))
    price_per_gb: Mapped[float] = mapped_column()
    free_gb: Mapped[float] = mapped_column(default=0.0)  # per month


class KnownNetwork(Base):
    """A subnet or a single host (/32) with a name people recognize."""

    __tablename__ = "known_networks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cidr: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    critical: Mapped[bool] = mapped_column(Boolean, default=False)
    vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # when it cannot be learned from a port
    # active | reserved | deprecated | container (only groups other networks)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class IpRange(Base):
    """Addresses of a network with one purpose, usually what the DHCP server gives out."""

    __tablename__ = "ip_ranges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_ip: Mapped[str] = mapped_column(String(45), unique=True)
    end_ip: Mapped[str] = mapped_column(String(45))
    kind: Mapped[str] = mapped_column(String(16), default="dhcp")  # dhcp | reserved
    name: Mapped[str] = mapped_column(String(120))


class IpAddress(Base):
    """An address somebody wrote down. What the network shows is in IpSighting."""

    __tablename__ = "ip_addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ip: Mapped[str] = mapped_column(String(45), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | reserved | deprecated
    mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)  # digits only; the one that should use it
    owner: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class IpSighting(Base):
    """An address seen in the network. See app/ipam/sightings.py."""

    __tablename__ = "ip_sightings"

    ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(16))  # of the last time: arp | wifi | neighbor | switch | firewall | ping | flow
    mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class IpMac(Base):
    """Each MAC that used an address, and when. Two at once are a conflict."""

    __tablename__ = "ip_macs"

    ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    mac: Mapped[str] = mapped_column(String(12), primary_key=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime, index=True)


class IpamSettings(Base):
    """Single row (id=1)."""

    __tablename__ = "ipam_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    active_days: Mapped[int] = mapped_column(Integer, default=30)  # seen in this period = in use
    warning_pct: Mapped[int] = mapped_column(Integer, default=80)
    critical_pct: Mapped[int] = mapped_column(Integer, default=95)
    min_hosts: Mapped[int] = mapped_column(Integer, default=14)  # smaller networks are full by design
    conflict_hours: Mapped[int] = mapped_column(Integer, default=24)
    history_days: Mapped[int] = mapped_column(Integer, default=365)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class DependencyDay(Base):
    """A client that used a service of a server on a local day."""

    __tablename__ = "dependency_days"
    __table_args__ = (Index("ix_dependency_days_client", "client", "day"), Index("ix_dependency_days_server", "server", "day"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    # An address, or "internet" for public ones without detail.
    client: Mapped[str] = mapped_column(String(45))
    server: Mapped[str] = mapped_column(String(45))
    protocol: Mapped[int] = mapped_column(Integer)
    service_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None: nobody knows who started it
    bytes: Mapped[int] = mapped_column(BigInteger)
    packets: Mapped[int] = mapped_column(BigInteger)
    samples: Mapped[int] = mapped_column(BigInteger)
    rate: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[bool] = mapped_column(Boolean)  # the service never answered
    client_vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    server_vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    client_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    server_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime)


class DependencySettings(Base):
    """Single row (id=1)."""

    __tablename__ = "dependency_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rare_samples: Mapped[int] = mapped_column(Integer, default=3)  # in the period, up to this many is rare
    internet_detail: Mapped[int] = mapped_column(Integer, default=20)  # public addresses kept per client and day


class PolicyRule(Base):
    """Traffic the user expects or forbids. src and dst: any, internet, aws,
    site:ID, vlan:N or net:CIDR."""

    __tablename__ = "policy_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(8))  # allow | deny
    src: Mapped[str] = mapped_column(String(60))
    dst: Mapped[str] = mapped_column(String(60))
    protocol: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    port_from: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    port_to: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class AppRule(Base):
    """Application name for a range of ports, set by the user."""

    __tablename__ = "app_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    protocol: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 6 | 17 | NULL = both
    port_from: Mapped[int] = mapped_column(Integer)
    port_to: Mapped[int] = mapped_column(Integer)


class DnsSettings(Base):
    """Single row (id=1). Reverse DNS of the hosts seen in the traffic."""

    __tablename__ = "dns_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    servers: Mapped[str] = mapped_column(String(255), default="")  # separated by spaces; empty = the system's
    resolve_public: Mapped[bool] = mapped_column(Boolean, default=False)
    cache_hours: Mapped[int] = mapped_column(Integer, default=24)


class HostName(Base):
    """Cache of reverse DNS answers."""

    __tablename__ = "host_names"

    ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(8))  # found | missing | failed
    next_check_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class DetectionSettings(Base):
    """Single row (id=1). Every threshold of the anomaly detection."""

    __tablename__ = "detection_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    learning_days: Mapped[int] = mapped_column(Integer, default=28)
    deviations: Mapped[float] = mapped_column(default=5.0)  # MADs above the median
    mad_floor_pct: Mapped[float] = mapped_column(default=10.0)  # least deviation, as % of the median
    open_windows: Mapped[int] = mapped_column(Integer, default=3)  # of 5 minutes
    close_windows: Mapped[int] = mapped_column(Integer, default=3)
    min_excess_mbps: Mapped[float] = mapped_column(default=20.0)
    min_excess_pps: Mapped[int] = mapped_column(Integer, default=5000)
    critical_usage_pct: Mapped[float] = mapped_column(default=80.0)

    baseline_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # NULL = compute again
    evaluated_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class InterfaceBaseline(Base):
    """Usual traffic of an interface in one hour of the local week."""

    __tablename__ = "interface_baselines"

    interface_id: Mapped[int] = mapped_column(ForeignKey("sflow_interfaces.id", ondelete="CASCADE"), primary_key=True)
    metric: Mapped[str] = mapped_column(String(8), primary_key=True)  # in_bps | out_bps | in_pps | out_pps
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)  # weekday (Monday = 0) * 24 + hour
    median: Mapped[float] = mapped_column()
    mad: Mapped[float] = mapped_column()
    days: Mapped[int] = mapped_column(Integer)  # distinct days it was learned from


class CalendarException(Base):
    """Holidays and maintenance, left out of the learning. Maintenance also
    holds back new alerts."""

    __tablename__ = "calendar_exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # holiday | maintenance
    name: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), nullable=True)


class SecurityRule(Base):
    """Settings of one rule of app.detection.security, which has the defaults."""

    __tablename__ = "security_rules"

    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    severity: Mapped[str] = mapped_column(String(16))
    window_minutes: Mapped[int] = mapped_column(Integer)
    params: Mapped[dict] = mapped_column(JSON)
    state: Mapped[dict] = mapped_column(JSON)  # written by the engine


class SecurityException(Base):
    """Traffic from or to this address is ignored by the rules."""

    __tablename__ = "security_exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cidr: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(120))
    rules: Mapped[list] = mapped_column(JSON, default=list)  # empty = all


class AdminPair(Base):
    """Administrative access seen between two internal hosts."""

    __tablename__ = "admin_pairs"

    src_ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    dst_ip: Mapped[str] = mapped_column(String(45), primary_key=True)
    port: Mapped[int] = mapped_column(Integer, primary_key=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime, index=True)


class Alert(Base):
    """One incident: a link above its usual traffic, which may cross several
    links, or a security rule matched by a host."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    severity: Mapped[str] = mapped_column(String(16))  # warning | critical
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(24), default="traffic", server_default="traffic")  # traffic | SecurityRule.kind
    subject: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)  # host of a security alert
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # anomaly: left out of the learning. expected: learned as normal.
    verdict: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    judged_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    judged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)

    links: Mapped[list["AlertLink"]] = relationship(back_populates="alert", cascade="all, delete-orphan", order_by="AlertLink.id")


class AlertLink(Base):
    __tablename__ = "alert_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    interface_id: Mapped[int] = mapped_column(ForeignKey("sflow_interfaces.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(8))
    current: Mapped[float] = mapped_column()
    expected: Mapped[float] = mapped_column()
    peak: Mapped[float] = mapped_column()
    started_at: Mapped[datetime] = mapped_column(DateTime)
    last_exceeded_at: Mapped[datetime] = mapped_column(DateTime)  # end of the last window above the limit
    last_data_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    alert: Mapped["Alert"] = relationship(back_populates="links")
    interface: Mapped["SflowInterface"] = relationship()


class InstanceKey(Base):
    """Single row (id=1). Random part of the key that signs the sessions, so a
    session of one instance is worth nothing in another, even with the same .env."""

    __tablename__ = "instance_key"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64))


class NotificationSettings(Base):
    """Single row (id=1). Also what the reports say about the client."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_name: Mapped[str] = mapped_column(String(120), default="")
    app_url: Mapped[str] = mapped_column(String(300), default="")  # link in the messages
    availability_goal: Mapped[float] = mapped_column(default=99.0)
    group_minutes: Mapped[int] = mapped_column(Integer, default=5)
    quiet_start: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)  # local HH:MM; critical alerts ignore it
    quiet_end: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    smtp_host: Mapped[str] = mapped_column(String(255), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_security: Mapped[str] = mapped_column(String(8), default="starttls")  # starttls | ssl | none
    smtp_user: Mapped[str] = mapped_column(String(255), default="")
    smtp_password: Mapped[str] = mapped_column(Text, default="")  # encrypted
    smtp_from: Mapped[str] = mapped_column(String(255), default="")


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16))  # email | teams | slack | webhook
    secret: Mapped[str] = mapped_column(Text)  # encrypted JSON: to, or url and key
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    group: Mapped[str] = mapped_column("alert_group", String(16), default="all")  # all | traffic | security | wifi
    min_severity: Mapped[str] = mapped_column(String(16), default="warning")
    include_details: Mapped[bool] = mapped_column(Boolean, default=False)  # addresses and names leave the network
    send_closed: Mapped[bool] = mapped_column(Boolean, default=True)
    send_report: Mapped[bool] = mapped_column(Boolean, default=False)
    last_report: Mapped[str] = mapped_column(String(7), default="")  # month, YYYY-MM
    after_alert_id: Mapped[int] = mapped_column(Integer, default=0)  # older alerts are not told
    last_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class NotificationEvent(Base):
    __tablename__ = "notification_events"
    __table_args__ = (Index("ix_notification_events_alert", "alert_id", "channel_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("notification_channels.id", ondelete="CASCADE"))
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(16))  # open | critical | closed | reopened
    severity: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | sent | silenced | failed
    created_at: Mapped[datetime] = mapped_column(DateTime)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class NotificationSilence(Base):
    """Alerts that fit every filled field are not told until then."""

    __tablename__ = "notification_silences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reason: Mapped[str] = mapped_column(String(120))
    until: Mapped[datetime] = mapped_column(DateTime, index=True)
    kind: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    subject: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="CASCADE"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))


class Firewall(Base):
    """A firewall that sends its logs by syslog, known by the address they come from."""

    __tablename__ = "firewalls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_ip: Mapped[str] = mapped_column(String(45), unique=True)
    vendor: Mapped[str] = mapped_column(String(16))  # key of app.firewall.adapters.ADAPTERS
    name: Mapped[str] = mapped_column(String(120))
    serial: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")  # of logs without one
    authorized: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)  # NULL = seen, nobody decided yet
    first_seen: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_log_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # last traffic log
    clock_offset: Mapped[Optional[float]] = mapped_column(nullable=True)  # seconds behind this server


class FirewallLog(Base):
    """Equal connections logged by a firewall within one minute."""

    __tablename__ = "firewall_logs"
    __table_args__ = (
        Index("ix_firewall_logs_src", "src_ip", "bucket"),
        Index("ix_firewall_logs_nat_src", "nat_src_ip", "bucket", postgresql_where=text("nat_src_ip IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    firewall_id: Mapped[int] = mapped_column(ForeignKey("firewalls.id", ondelete="CASCADE"))
    bucket: Mapped[datetime] = mapped_column(DateTime, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)  # start of the oldest session
    last_at: Mapped[datetime] = mapped_column(DateTime)
    src_ip: Mapped[str] = mapped_column(String(45))
    dst_ip: Mapped[str] = mapped_column(String(45))
    protocol: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    dst_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    nat_src_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    nat_dst_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    nat_dst_port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(8))  # allowed | blocked | detected
    rule: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    user: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    app: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    clock_ok: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)  # NULL = the log had no time
    records: Mapped[int] = mapped_column(Integer, default=1)


class FirewallSettings(Base):
    """Single row (id=1)."""

    __tablename__ = "firewall_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tolerance_seconds: Mapped[int] = mapped_column(Integer, default=120)  # between the log and the sampled traffic
    max_clock_skew_seconds: Mapped[int] = mapped_column(Integer, default=60)


class AutomationSettings(Base):
    """Single row (id=1): schedule, retention (days, 0 = forever) and last runs."""

    __tablename__ = "automation_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collect_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    collect_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    metrics_retention_days: Mapped[int] = mapped_column(Integer, default=90)
    syslog_retention_days: Mapped[int] = mapped_column(Integer, default=90)
    app_log_retention_days: Mapped[int] = mapped_column(Integer, default=90)
    flow_retention_days: Mapped[int] = mapped_column(Integer, default=30)
    firewall_retention_days: Mapped[int] = mapped_column(Integer, default=30)
    flow_5m_retention_days: Mapped[int] = mapped_column(Integer, default=90)
    flow_1h_retention_days: Mapped[int] = mapped_column(Integer, default=395)
    dependency_retention_days: Mapped[int] = mapped_column(Integer, default=180)
    sflow_silent_minutes: Mapped[int] = mapped_column(Integer, default=10)

    collect_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    last_collect_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_collect_ok: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_collect_failed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_collect_skipped: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_cleanup_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_cleanup_removed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class ManualTopology(Base):
    __tablename__ = "manual_topologies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True, index=True)
    background_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    nodes: Mapped[list["ManualTopologyNode"]] = relationship(
        back_populates="diagram", cascade="all, delete-orphan"
    )
    edges: Mapped[list["ManualTopologyEdge"]] = relationship(
        back_populates="diagram", cascade="all, delete-orphan"
    )


class ManualTopologyNode(Base):
    __tablename__ = "manual_topology_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    diagram_id: Mapped[int] = mapped_column(ForeignKey("manual_topologies.id", ondelete="CASCADE"), index=True)
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    icon: Mapped[str] = mapped_column(String(32), default="switch")  # switch|phone|pc|server|router|ap|generic
    color: Mapped[str] = mapped_column(String(32), default="#10b981")
    x: Mapped[float] = mapped_column(default=50.0)  # percent, 0-100
    y: Mapped[float] = mapped_column(default=50.0)  # percent, 0-100

    diagram: Mapped["ManualTopology"] = relationship(back_populates="nodes")
    switch: Mapped[Optional["Switch"]] = relationship()


class ManualTopologyEdge(Base):
    __tablename__ = "manual_topology_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    diagram_id: Mapped[int] = mapped_column(ForeignKey("manual_topologies.id", ondelete="CASCADE"), index=True)
    from_node_id: Mapped[int] = mapped_column(ForeignKey("manual_topology_nodes.id", ondelete="CASCADE"))
    to_node_id: Mapped[int] = mapped_column(ForeignKey("manual_topology_nodes.id", ondelete="CASCADE"))
    label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    diagram: Mapped["ManualTopology"] = relationship(back_populates="edges")


class AiSettings(Base):
    """Single row (id=1): questions to an AI service. Off until somebody turns it on."""

    __tablename__ = "ai_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    provider: Mapped[str] = mapped_column(String(16), default="claude")
    analysts_can_ask: Mapped[bool] = mapped_column(Boolean, default=False)
    daily_limit: Mapped[int] = mapped_column(Integer, default=100)  # questions a day, of everybody
    max_steps: Mapped[int] = mapped_column(Integer, default=8)  # rounds of queries in one question
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=180)
    retention_days: Mapped[int] = mapped_column(Integer, default=30)  # of the questions kept here


class AiProvider(Base):
    """Key and model of each AI service."""

    __tablename__ = "ai_providers"

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)  # key of app.ai.providers.PROVIDERS
    api_key: Mapped[str] = mapped_column(Text)  # encrypted
    model: Mapped[str] = mapped_column(String(120))


class AiQuestion(Base):
    """A question and its answer, with real names, as the person saw them."""

    __tablename__ = "ai_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(8), default="working")  # working | done | failed | removed
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text, default="")  # or the reason it failed
    queries: Mapped[list] = mapped_column(JSON, default=list)  # [title], of what was looked up
    sent: Mapped[list] = mapped_column(JSON, default=list)  # [{title, text}], masked, exactly what went out
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class WifiController(Base):
    __tablename__ = "wifi_controllers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer, default=8443)
    username: Mapped[str] = mapped_column(String(120))
    password: Mapped[str] = mapped_column(Text)  # encrypted
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # SHA-256 of the certificate
    version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    read_only: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    clients_read: Mapped[bool] = mapped_column(Boolean, default=True)
    # The login was refused: only a person makes it try again.
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    last_try_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_ok_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_sample_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class WifiAp(Base):
    __tablename__ = "wifi_aps"
    __table_args__ = (UniqueConstraint("controller_id", "mac"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    controller_id: Mapped[int] = mapped_column(ForeignKey("wifi_controllers.id", ondelete="CASCADE"))
    mac: Mapped[str] = mapped_column(String(12))  # digits only
    name: Mapped[str] = mapped_column(String(120))
    site: Mapped[str] = mapped_column(String(120))
    model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    state: Mapped[str] = mapped_column(String(16))  # online | offline | updating | isolated | disabled | other
    offline_since: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    uptime: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    clients: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    satisfaction: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cpu_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    mem_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    mesh: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_mac: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    radios: Mapped[list] = mapped_column(JSON, default=list)
    # Where the switches saw it last. Kept when it goes down.
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), nullable=True)
    switch_port: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class WifiSample(Base):
    """One radio at one moment."""

    __tablename__ = "wifi_samples"
    __table_args__ = (Index("ix_wifi_samples_ap", "ap_id", "recorded_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ap_id: Mapped[int] = mapped_column(ForeignKey("wifi_aps.id", ondelete="CASCADE"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    band: Mapped[str] = mapped_column(String(4))
    clients: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    busy_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    retries_pct: Mapped[Optional[float]] = mapped_column(nullable=True)


class WifiClient(Base):
    """Who is connected now. Replaced at each reading; no history is kept."""

    __tablename__ = "wifi_clients"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ap_id: Mapped[int] = mapped_column(ForeignKey("wifi_aps.id", ondelete="CASCADE"), index=True)
    mac: Mapped[str] = mapped_column(String(12), index=True)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    ssid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    band: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    channel: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    signal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # dBm
    vlan: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    satisfaction: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uptime: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)


class WifiSettings(Base):
    """Single row (id=1)."""

    __tablename__ = "wifi_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=120)
    offline_minutes: Mapped[int] = mapped_column(Integer, default=5)
    offline_severity: Mapped[str] = mapped_column(String(16), default="warning")
    busy_pct: Mapped[int] = mapped_column(Integer, default=70)
    retries_pct: Mapped[int] = mapped_column(Integer, default=30)
    max_clients: Mapped[int] = mapped_column(Integer, default=40)
    weak_signal_dbm: Mapped[int] = mapped_column(Integer, default=-75)
    weak_clients: Mapped[int] = mapped_column(Integer, default=3)


class Rack(Base):
    __tablename__ = "racks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    room: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    u_height: Mapped[int] = mapped_column(Integer, default=42)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Asset(Base):
    """A piece of equipment. The ones the application monitors come in by
    themselves and keep their name, model and serial number up to date."""

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # see app.inventory.assets.KINDS
    name: Mapped[str] = mapped_column(String(120))
    switch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("switches.id", ondelete="SET NULL"), unique=True, nullable=True)
    ap_id: Mapped[Optional[int]] = mapped_column(ForeignKey("wifi_aps.id", ondelete="SET NULL"), unique=True, nullable=True)
    firewall_id: Mapped[Optional[int]] = mapped_column(ForeignKey("firewalls.id", ondelete="SET NULL"), unique=True, nullable=True)
    machine_id: Mapped[Optional[int]] = mapped_column(ForeignKey("machines.id", ondelete="SET NULL"), unique=True, nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    serial: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    replaced_serial: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)  # the network shows another one; nobody checked the dates yet
    asset_tag: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | stock | maintenance | retired
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    rack_id: Mapped[Optional[int]] = mapped_column(ForeignKey("racks.id", ondelete="SET NULL"), nullable=True)
    position: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # lowest unit it takes
    u_height: Mapped[int] = mapped_column(Integer, default=1)
    face: Mapped[str] = mapped_column(String(8), default="both")  # front | rear | both
    purchase_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    warranty_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    support_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)  # the maker stops fixing it
    supplier: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Circuit(Base):
    """A link bought from an operator."""

    __tablename__ = "circuits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(120))
    cid: Mapped[str] = mapped_column(String(120))  # how the operator calls it
    kind: Mapped[str] = mapped_column(String(16), default="internet")  # internet | mpls | l2 | mobile | other
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | planned | cancelled
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    down_mbps: Mapped[Optional[float]] = mapped_column(nullable=True)
    up_mbps: Mapped[Optional[float]] = mapped_column(nullable=True)
    monthly_cost: Mapped[Optional[float]] = mapped_column(nullable=True)
    contract_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    public_ips: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    support: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    interface_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sflow_interfaces.id", ondelete="SET NULL"), nullable=True)
    ping_target_id: Mapped[Optional[int]] = mapped_column(ForeignKey("ping_targets.id", ondelete="SET NULL"), nullable=True)


class Contact(Base):
    """Who to call. Personal data: never goes to the AI, nor its values to the history."""

    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    company: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    site_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    circuit_id: Mapped[Optional[int]] = mapped_column(ForeignKey("circuits.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class InventorySettings(Base):
    __tablename__ = "inventory_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expiry_days: Mapped[int] = mapped_column(Integer, default=60)  # warn this long before a contract or warranty ends
    history_days: Mapped[int] = mapped_column(Integer, default=730)


class ChangeLog(Base):
    """Who changed what in the application, and notes of what was done in the network."""

    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True, default=datetime.utcnow)
    username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # NULL = the application, from what it read
    action: Mapped[str] = mapped_column(String(8))  # create | update | delete | note
    kind: Mapped[str] = mapped_column(String(24))  # see app.inventory.history.AUDITED
    object_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    changes: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # {field: [before, after]}
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ServerCredential(Base):
    """A read-only user or community, used by sources and by scans."""

    __tablename__ = "server_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # ssh | snmp | redfish | vmware | proxmox
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    secret: Mapped[str] = mapped_column(Text)  # encrypted JSON: password, auth_password, priv_password
    options: Mapped[dict] = mapped_column(JSON, default=dict)  # SNMP: version and protocols


class ServerSource(Base):
    """Where servers are read from: a vCenter, a Proxmox, or one server itself."""

    __tablename__ = "server_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16))  # see app.servers.sync.READERS
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer)
    credential_id: Mapped[int] = mapped_column(ForeignKey("server_credentials.id"))
    device: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # SNMP: server | ups | storage
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # SHA-256 of the certificate or SSH key
    version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    read_only: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)  # the login was refused
    last_try_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_ok_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class Machine(Base):
    """What one source says of one server, virtual machine, UPS or storage.
    The same server read in two ways has two rows, joined by same_as_id."""

    __tablename__ = "machines"
    __table_args__ = (UniqueConstraint("source_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("server_sources.id", ondelete="CASCADE"), index=True)
    same_as_id: Mapped[Optional[int]] = mapped_column(ForeignKey("machines.id", ondelete="SET NULL"), nullable=True, index=True)
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(16))  # host | vm | container | server | ups | storage
    name: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(16))  # on | off | suspended | maintenance | unknown
    parent_key: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    cluster: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hostname: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    os: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    kernel: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    virtual: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    serial: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    uuid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cpu_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    cpu_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cpu_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    mem_total: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    mem_used: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    uptime: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    health: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    annotation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    guest_tools: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    macs: Mapped[list] = mapped_column(JSON, default=list)
    ips: Mapped[list] = mapped_column(JSON, default=list)
    disks: Mapped[list] = mapped_column(JSON, default=list)
    services: Mapped[list] = mapped_column(JSON, default=list)
    ports: Mapped[list] = mapped_column(JSON, default=list)
    programs: Mapped[list] = mapped_column(JSON, default=list)
    snapshots: Mapped[list] = mapped_column(JSON, default=list)
    parts: Mapped[list] = mapped_column(JSON, default=list)
    power: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    gone_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # the source no longer has it


class MachineInfo(Base):
    """What people write about a server."""

    __tablename__ = "machine_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"), unique=True)
    application: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    owner: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sectors: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    environment: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    criticality: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class MachineSample(Base):
    __tablename__ = "machine_samples"
    __table_args__ = (Index("ix_machine_samples_machine_time", "machine_id", "recorded_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id", ondelete="CASCADE"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    cpu_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    mem_pct: Mapped[Optional[float]] = mapped_column(nullable=True)
    disk_pct: Mapped[Optional[float]] = mapped_column(nullable=True)  # the fullest one


class Datastore(Base):
    __tablename__ = "datastores"
    __table_args__ = (UniqueConstraint("source_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("server_sources.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    total: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    used: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    shared: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    available: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)


class ServerSettings(Base):
    __tablename__ = "server_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    cpu_pct: Mapped[int] = mapped_column(Integer, default=90, server_default="90")
    mem_pct: Mapped[int] = mapped_column(Integer, default=90, server_default="90")
    disk_warn_pct: Mapped[int] = mapped_column(Integer, default=85, server_default="85")
    disk_critical_pct: Mapped[int] = mapped_column(Integer, default=95, server_default="95")
    snapshot_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    gone_days: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    eol_days: Mapped[int] = mapped_column(Integer, default=180, server_default="180")


class ServerScan(Base):
    """One search for servers in the network, asked by a person."""

    __tablename__ = "server_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str] = mapped_column(String(64))
    targets: Mapped[str] = mapped_column(String(500))
    credential_ids: Mapped[list] = mapped_column(JSON)
    max_refusals: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | done | cancelled | failed
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ServerScanHit(Base):
    __tablename__ = "server_scan_hits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("server_scans.id", ondelete="CASCADE"), index=True)
    host: Mapped[str] = mapped_column(String(45))
    kind: Mapped[str] = mapped_column(String(16))
    port: Mapped[int] = mapped_column(Integer)
    credential_id: Mapped[Optional[int]] = mapped_column(ForeignKey("server_credentials.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # found | refused | untried | error | known
    device: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    os: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
