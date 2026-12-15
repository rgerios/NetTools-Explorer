from app.collectors.parsers import (
    parse_cisco_interfaces_status,
    parse_cisco_mac_table,
    parse_cisco_vlans,
)
from app.syslog.parser import parse_syslog_line


def test_parse_cisco_interfaces_status():
    sample = """
Port      Name               Status       Vlan       Duplex  Speed Type
Gi1/0/1   Uplink Core        connected    trunk      a-full  a-1000 1000BaseSX
Gi1/0/2   PC-User-01         notconnect   10         auto    auto   10/100/1000BaseTX
"""
    ports = parse_cisco_interfaces_status(sample)
    assert len(ports) == 2
    assert ports[0]["name"] == "Gi1/0/1"
    assert ports[0]["status"] == "up"
    assert ports[0]["port_type"] == "trunk"
    assert ports[0]["is_uplink"] is True
    assert ports[1]["status"] == "down"
    assert ports[1]["native_vlan"] == 10


def test_parse_cisco_vlans():
    sample = """
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active    Gi1/0/1
10   USERS                            active    Gi1/0/2
"""
    vlans = parse_cisco_vlans(sample)
    assert len(vlans) == 2
    assert vlans[1]["vlan_id"] == 10
    assert vlans[1]["name"] == "USERS"


def test_parse_cisco_mac_table():
    sample = """
          Mac Address Table
-------------------------------------------
Vlan    Mac Address       Type        Ports
----    -----------       --------    -----
  10    0011.2233.4455    DYNAMIC     Gi1/0/2
"""
    macs = parse_cisco_mac_table(sample)
    assert len(macs) == 1
    assert macs[0]["mac_address"] == "0011.2233.4455"
    assert macs[0]["port_name"] == "Gi1/0/2"


def test_parse_syslog_line():
    raw = "<189>123: *Dec 15 08:00:00: %LINK-3-UPDOWN: Interface GigabitEthernet1/0/1, changed state to down"
    parsed = parse_syslog_line(raw, source_ip="10.0.0.1")
    assert parsed["severity"] == 5
    assert parsed["severity_label"] == "NOTICE"
    assert parsed["mnemonic"] == "LINK-3-UPDOWN"
    assert "changed state to down" in parsed["message"]
