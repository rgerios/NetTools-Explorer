from app.analytics.environment import blast_radius
from app.demo_data import is_demo_address
from app.models import Switch, SwitchPort
from app.syslog.correlate import match_switch_by_hostname


def _switch(id_, name, hostname=None):
    return Switch(id=id_, name=name, hostname=hostname, ip_address=f"10.0.0.{id_}")


def _uplink(switch_id, remote):
    return SwitchPort(switch_id=switch_id, name="Gi1/0/24", status="up", is_uplink=True, uplink_remote_device=remote)


def _host(switch_id, n):
    return SwitchPort(switch_id=switch_id, name=f"Gi1/0/{n}", status="up", is_uplink=False)


def test_hostname_match_prefers_exact_device_over_shared_prefix():
    switches = [_switch(1, "SW-CORE-01"), _switch(2, "SW-CORE-01-B")]
    assert match_switch_by_hostname(switches, "<189>SW-CORE-01-B: %LINK-3-UPDOWN: x").id == 2
    assert match_switch_by_hostname(switches[:1], "<189>SW-CORE-01-B: %LINK-3-UPDOWN: x") is None


def test_hostname_match_ignores_neighbors_named_in_the_body():
    switches = [_switch(1, "SW-CORE-01")]
    raw = "<188>SW-OTHER: %CDP-4-NATIVE_VLAN_MISMATCH: mismatch with SW-CORE-01 Gi1/0/1"
    assert match_switch_by_hostname(switches, raw) is None


def test_blast_radius_chain_and_redundancy():
    switches = [_switch(1, "core"), _switch(2, "dist"), _switch(3, "acc"), _switch(4, "acc2")]
    ports = [_uplink(2, "core.empresa.local"), _uplink(3, "DIST"), _uplink(4, "core"), _host(3, 1), _host(3, 2), _host(2, 1)]
    result = blast_radius(switches, ports, frozenset({1}))
    assert result[1]["is_core"] is True
    assert result[1]["isolated_ids"] == [2, 3, 4]
    assert result[2]["isolated_ids"] == [3]
    assert result[2]["ports_affected"] == 3
    assert result[3]["isolated_ids"] == []

    redundant = blast_radius(switches, ports + [_uplink(3, "core")], frozenset({1}))
    assert redundant[2]["isolated_ids"] == []


def test_demo_addresses_never_match_private_ranges():
    assert is_demo_address("192.0.2.10")
    assert not is_demo_address("10.102.0.96")
    assert not is_demo_address("switch.local")
