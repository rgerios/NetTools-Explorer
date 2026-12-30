import re
from datetime import date, datetime
from ipaddress import ip_address
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator


def _password(value: str) -> str:
    if len(value.encode()) > 72 or "\x00" in value:
        raise ValueError("a senha passa do limite de 72 bytes (letras com acento contam em dobro)")
    return value


def _host(value: str) -> str:
    """Reaches the ping command and SSH, so it has to be an address and nothing else."""
    value = value.strip()
    try:
        return str(ip_address(value))
    except ValueError:
        if re.fullmatch(r"(?!-)[A-Za-z0-9.-]{1,64}", value) and not re.fullmatch(r"[\d.]+", value):
            return value
    raise ValueError("informe um IP ou nome de host válido")


Password = Annotated[str, Field(min_length=8, max_length=72), AfterValidator(_password)]
Host = Annotated[str, AfterValidator(_host)]
Port = Annotated[int, Field(ge=1, le=65535)]
Name = Annotated[str, Field(min_length=1, max_length=120)]
Protocol = Literal["ssh", "telnet"]


class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordChange(BaseModel):
    current: str
    new: Password


class PasswordReset(BaseModel):
    password: Password


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class SiteCreate(BaseModel):
    name: str
    description: Optional[str] = None
    color: str = "#10b981"


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: Optional[str] = None
    color: str


SnmpPassword = Annotated[str, Field(min_length=8, max_length=128)]


class SnmpFields(BaseModel):
    """Empty passwords mean "keep the saved one"."""

    snmp_version: Optional[Literal["2c", "3"]] = None
    snmp_port: Optional[Port] = None
    snmp_community: Optional[Annotated[str, Field(max_length=128)]] = None
    snmp_username: Optional[Annotated[str, Field(max_length=32)]] = None
    snmp_auth_protocol: Optional[Literal["md5", "sha", "sha256", "sha512"]] = None
    snmp_auth_password: Optional[SnmpPassword] = None
    snmp_priv_protocol: Optional[Literal["des", "aes", "aes256"]] = None
    snmp_priv_password: Optional[SnmpPassword] = None


class SnmpTest(SnmpFields):
    snmp_version: Literal["2c", "3"]
    ip_address: Host
    vendor: str = "cisco_ios"
    switch_id: Optional[int] = None


class SwitchBase(SnmpFields):
    name: Name
    ip_address: Host
    site_id: Optional[int] = None
    vendor: str = "cisco_ios"
    model: Optional[str] = None
    image_url: Optional[str] = None
    protocol: Protocol = "ssh"
    port: Port = 22
    username: str
    password: str
    enable_secret: Optional[str] = None


class SwitchCreate(SwitchBase):
    pass


class SwitchCloneRequest(BaseModel):
    name: Name
    ip_address: Host
    site_id: Optional[int] = None


class SwitchUpdate(SnmpFields):
    name: Optional[Name] = None
    ip_address: Optional[Host] = None
    site_id: Optional[int] = None
    vendor: Optional[str] = None
    model: Optional[str] = None
    image_url: Optional[str] = None
    protocol: Optional[Protocol] = None
    port: Optional[Port] = None
    username: Optional[str] = None
    password: Optional[str] = None
    enable_secret: Optional[str] = None

    @model_validator(mode="after")
    def _required_stay(self):
        """Sending null for one of these means "leave it", there is no switch without them."""
        self.model_fields_set.difference_update(
            f for f in ("name", "ip_address", "vendor", "protocol", "port", "username", "password") if getattr(self, f) is None
        )
        return self


class SwitchPortOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: Optional[str] = None
    status: str
    speed: Optional[str] = None
    duplex: Optional[str] = None
    port_type: str
    native_vlan: Optional[int] = None
    allowed_vlans: Optional[str] = None
    is_uplink: bool
    uplink_remote_device: Optional[str] = None
    uplink_remote_port: Optional[str] = None
    connected_device_type: Optional[str] = None
    connected_device_name: Optional[str] = None
    connected_device_ip: Optional[str] = None
    # Read over SNMP
    poe: Optional[dict] = None
    sfp: Optional[dict] = None
    counters: Optional[dict] = None
    growth: Optional[dict] = None
    changed_seconds: Optional[int] = None


class VlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    vlan_id: int
    name: str
    status: str


class MacEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    mac_address: str
    vlan_id: Optional[int] = None
    port_name: str
    entry_type: str
    last_seen: datetime


class StpPortStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    interface: str
    role: str
    state: str
    cost: Optional[int] = None
    priority: Optional[int] = None


class StpVlanInstanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    vlan_id: int
    is_root_bridge: bool
    mode: Optional[str] = None
    topology_changes: Optional[int] = None
    last_change_at: Optional[datetime] = None
    root_priority: Optional[int] = None
    root_address: Optional[str] = None
    bridge_priority: Optional[int] = None
    bridge_address: Optional[str] = None
    root_port: Optional[str] = None
    collected_at: datetime
    ports: list[StpPortStateOut] = []


class SwitchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    site_id: Optional[int] = None
    name: str
    ip_address: str
    vendor: str
    protocol: str
    port: int
    username: str
    hostname: Optional[str] = None
    model: Optional[str] = None
    image_url: Optional[str] = None
    os_version: Optional[str] = None
    serial_number: Optional[str] = None
    status: str
    last_collected_at: Optional[datetime] = None
    created_at: datetime
    # The passwords never leave the server.
    snmp_version: Optional[str] = None
    snmp_port: Optional[int] = None
    snmp_username: Optional[str] = None
    snmp_auth_protocol: Optional[str] = None
    snmp_priv_protocol: Optional[str] = None


class SnmpStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    read_at: Optional[datetime] = None
    tried_at: Optional[datetime] = None
    error: Optional[str] = None


class SwitchDetailOut(SwitchOut):
    hardware: Optional[dict] = None
    port_channels: list[dict] = []
    snmp: Optional[SnmpStatus] = None
    ports: list[SwitchPortOut] = []
    vlans: list[VlanOut] = []
    mac_entries: list[MacEntryOut] = []
    stp_instances: list[StpVlanInstanceOut] = []


class SyslogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    switch_id: Optional[int] = None
    switch_name: Optional[str] = None
    source_ip: str
    facility: Optional[int] = None
    severity: int
    severity_label: str
    mnemonic: Optional[str] = None
    message: str
    raw_message: str
    timestamp: Optional[datetime] = None
    received_at: datetime
    source_type: str


class SyslogStatsOut(BaseModel):
    total: int
    by_severity: dict[str, int]
    top_mnemonics: list[dict[str, object]]
    top_sources: list[dict[str, object]]


class ConfigSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    switch_id: int
    snapshot_date: date
    changed_from_previous: bool
    lines_added: int
    lines_removed: int
    created_at: datetime


class ConfigSnapshotDetailOut(ConfigSnapshotOut):
    raw_config: str


class ConfigDiffLineOut(BaseModel):
    op: str
    text: str


class ConfigDiffOut(BaseModel):
    switch_id: int
    from_date: Optional[date] = None
    to_date: date
    lines: list[ConfigDiffLineOut]


class ConfigChangeFeedItemOut(BaseModel):
    snapshot_id: int
    switch_id: int
    switch_name: str
    snapshot_date: date
    lines_added: int
    lines_removed: int


class ManualTopologyNodeCreate(BaseModel):
    switch_id: Optional[int] = None
    label: str
    icon: str = "switch"
    color: str = "#10b981"
    x: float = 50.0
    y: float = 50.0


class ManualTopologyNodeUpdate(BaseModel):
    label: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None


class ManualTopologyNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    switch_id: Optional[int] = None
    label: str
    icon: str
    color: str
    x: float
    y: float


class ManualTopologyEdgeCreate(BaseModel):
    from_node_id: int
    to_node_id: int
    label: Optional[str] = None


class ManualTopologyEdgeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    from_node_id: int
    to_node_id: int
    label: Optional[str] = None


class ManualTopologyCreate(BaseModel):
    name: str
    site_id: Optional[int] = None


class ManualTopologyUpdate(BaseModel):
    name: Optional[str] = None
    site_id: Optional[int] = None


class ManualTopologyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    site_id: Optional[int] = None
    background_image_url: Optional[str] = None
    updated_at: datetime


class ManualTopologyDetailOut(ManualTopologyOut):
    nodes: list[ManualTopologyNodeOut] = []
    edges: list[ManualTopologyEdgeOut] = []


class AppLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    level: str
    source: str
    switch_id: Optional[int] = None
    switch_name: Optional[str] = None
    message: str
    created_at: datetime


ALLOWED_USER_ROLES = {"admin", "analyst"}


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: Password
    role: str = "analyst"

    @field_validator("role")
    @classmethod
    def _validate_role(cls, v: str) -> str:
        if v not in ALLOWED_USER_ROLES:
            raise ValueError(f"role deve ser um de: {', '.join(sorted(ALLOWED_USER_ROLES))}")
        return v


RetentionDays = Literal[0, 30, 60, 90, 180, 365, 395]


class AutomationIn(BaseModel):
    collect_enabled: bool
    collect_interval_minutes: int = Field(ge=15, le=1440)
    metrics_retention_days: RetentionDays
    syslog_retention_days: RetentionDays
    app_log_retention_days: RetentionDays
    firewall_retention_days: RetentionDays
    dependency_retention_days: RetentionDays
    flow_retention_days: RetentionDays
    flow_5m_retention_days: RetentionDays
    flow_1h_retention_days: RetentionDays
    sflow_silent_minutes: int = Field(ge=3, le=1440)
