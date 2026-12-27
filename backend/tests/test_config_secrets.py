"""Analysts read configurations without the passwords in them."""

from datetime import date

import pytest

from app.collectors.config_secrets import HIDDEN, hide_secrets
from app.models import SwitchConfigSnapshot
from test_robustness import add_switch, api  # noqa: F401

SECRET = "S3gr3d0"


@pytest.mark.parametrize("line", [
    # Cisco
    "enable secret 5 $1$abc$S3gr3d0", "enable password S3gr3d0", "username ana privilege 15 secret 9 S3gr3d0", " password 7 S3gr3d0",
    "snmp-server community S3gr3d0 RO 10", "snmp-server host 10.0.0.9 version 2c S3gr3d0", "snmp-server host 10.0.0.9 S3gr3d0",
    "snmp-server host 10.0.0.9 vrf mgmt version 2c S3gr3d0 udp-port 162", "snmp-server user u g v3 auth sha S3gr3d0 priv aes 128 S3gr3d0",
    "tacacs-server host 10.0.0.9 key 7 S3gr3d0", "radius-server key S3gr3d0", " key S3gr3d0", " key-string 7 S3gr3d0", "ntp authentication-key 1 md5 S3gr3d0 7",
    " ip ospf message-digest-key 1 md5 7 S3gr3d0", " ip ospf authentication-key S3gr3d0", " standby 1 authentication S3gr3d0", " vrrp 1 authentication text S3gr3d0",
    " neighbor 10.0.0.1 password 7 S3gr3d0", "crypto isakmp key S3gr3d0 address 0.0.0.0", " wpa-psk ascii 0 S3gr3d0", "archive path ftp://ana:S3gr3d0@10.0.0.9/x",
    # Dell OS6 and OS10
    'username "admin" password S3gr3d0 privilege 15 encrypted', 'snmp-server community "S3gr3d0" rw', 'snmp-server community-group "S3gr3d0" "DefaultWrite"',
    'snmp-server host 10.0.0.9 traps version 2 "S3gr3d0"', 'snmp-server user "u" "g" auth-md5-key S3gr3d0 priv-des-key S3gr3d0', 'radius server key 7 "S3gr3d0"',
    "username admin password $6$rounds=656000$S3gr3d0 role sysadmin priv-lvl 15", "system-user linuxadmin password $6$S3gr3d0", "radius-server host 10.0.0.9 key 9 S3gr3d0",
    "snmp-server user u g 3 encrypted auth sha S3gr3d0 priv aes S3gr3d0", " authentication-type simple-text S3gr3d0",
    # Extreme and Juniper
    'configure account admin encrypted "S3gr3d0"', 'configure snmpv3 add community "S3gr3d0" name "x" user "v1v2c_ro"', 'configure radius mgmt-access primary shared-secret encrypted "S3gr3d0"',
    'configure snmpv3 add user "u" authentication md5 "S3gr3d0" privacy "S3gr3d0"', '    encrypted-password "$6$S3gr3d0"; ## SECRET-DATA', "    community S3gr3d0 {", "set snmp community S3gr3d0 authorization read-only",
])
def test_secrets_are_hidden(line):
    (out,) = hide_secrets([line])
    assert SECRET not in out and HIDDEN in out
    assert out.split()[0] == line.split()[0]


@pytest.mark.parametrize("line", [
    "hostname SW-KEY", "service password-encryption", "aaa authentication login default group tacacs+ local", "key chain OSPF", " description Key user da recepcao",
    "interface Gi1/0/1", " switchport trunk allowed vlan 10,20", "snmp-server location Sala 1", "snmp-server enable traps", "passwords min-length 8",
    " set community 65000:10", " neighbor 10.0.0.1 send-community", "spanning-tree mst configuration", "ip route 0.0.0.0 0.0.0.0 10.0.0.1", "",
])
def test_the_rest_is_kept(line):
    assert hide_secrets([line]) == [line]


def test_private_key_block_is_hidden():
    out = hide_secrets(["-----BEGIN RSA PRIVATE KEY-----", SECRET, "-----END RSA PRIVATE KEY-----", "end"])
    assert out == ["-----BEGIN RSA PRIVATE KEY-----", HIDDEN, "-----END RSA PRIVATE KEY-----", "end"]


def test_only_the_administrator_reads_the_secrets(api, db):  # noqa: F811
    sw = add_switch(db)
    snaps = [SwitchConfigSnapshot(switch_id=sw.id, snapshot_date=date(2026, 1, day), raw_config=f"hostname a\nsnmp-server community {SECRET}{day} ro\nend", config_hash=str(day), changed_from_previous=day == 2, lines_added=1, lines_removed=1) for day in (1, 2)]
    db.add_all(snaps)
    db.commit()
    full, diff = f"/api/switches/{sw.id}/config/snapshots/{snaps[1].id}", f"/api/switches/{sw.id}/config/diff/{snaps[1].id}"
    admin, ana = api.token(), api.token("ana")

    assert api("GET", full, admin).json()["raw_config"] == snaps[1].raw_config
    assert SECRET + "1" in api("GET", diff, admin).text and SECRET + "2" in api("GET", diff, admin).text

    assert api("GET", full, ana).json()["raw_config"] == f"hostname a\nsnmp-server community {HIDDEN}\nend"
    assert [(x["op"], x["text"]) for x in api("GET", diff, ana).json()["lines"]] == [
        ("context", "hostname a"), ("del", f"snmp-server community {HIDDEN}"), ("add", f"snmp-server community {HIDDEN}"), ("context", "end")]
    for path in (full, diff, f"/api/switches/{sw.id}/config/history", "/api/switches/config-changes/recent"):
        reply = api("GET", path, ana)
        assert reply.status_code == 200 and SECRET not in reply.text and "config_hash" not in reply.text
    db.refresh(snaps[1])
    assert SECRET in snaps[1].raw_config
