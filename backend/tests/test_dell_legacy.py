"""Ports of OS10 and the PowerConnect generations. The tables of the 5400 are
the ones published with ntc-templates; the rest follows Dell's guides."""

import socket
import threading
import time

import paramiko
import pytest

from app.collectors import legacy_ssh, parsers
from app.collectors import switch_collector as c
from app.collectors.port_help import commands
from app.collectors.vendor_profiles import get_vendor_profile
from app.crypto import encrypt_secret
from app.models import AppLog, MacEntry, Switch, SwitchPort, Vlan

OS10_STATUS = """
--------------------------------------------------------------------------------------------------
Port            Description     Status   Speed    Duplex   Mode Vlan Tagged-Vlans
--------------------------------------------------------------------------------------------------
Eth 1/1/1                       up       25G      full     T    -
Eth 1/1/2       link up core    up       25G      full     T    1811 1812-1815,3939
Eth 1/1/3                       down     0        full     A    1    -
Eth 1/1/4:1     SRV 01          up       10G      full     A    20   -
Eth 1/1/54                      up       100G     full     -
"""
OS10_LLDP = """Loc PortID          Rem Host Name        Rem Port Id                Rem Chassis Id
---------------------------------------------------------------------------------
ethernet1/1/2       CORE-01              ethernet1/1/10             00:13:21:57:ca:40
ethernet1/1/3       Not Advertised       50:9a:4c:d5:1e:01          50:9a:4c:d5:1e:01
"""
PC_STATUS = """                                             Flow Link          Back   Mdix
Port     Type         Duplex  Speed Neg      ctrl State       Pressure Mode
-------- ------------ ------  ----- -------- ---- ----------- -------- -------
g1       1G-Copper    Full    1000  Enabled  Off  Up          Disabled On
g6       1G-Copper    Full    100   Enabled  Off  Up          Disabled On
g36      1G-Copper      --      --     --     --  Down           --     --
g48      1G-Combo-F   Full    1000  Enabled  Off  Up          Disabled Off

                                          Flow    Link
Ch       Type    Duplex  Speed  Neg      control  State
-------- ------- ------  -----  -------- -------  -----------
ch1         --     --      --      --       --    Not Present
"""
PC_NAMES = """Port      Description
-------   -----------
g1        TO_SRV05-VSAN_[DRAC]
g36
g48       ADMIN_[1Gbit]

Ch        Description
-------   -----------
ch1
"""
PC_MACS = """Aging time is 300 sec

  Vlan        Mac Address       Port     Type
-------- --------------------- ------ ----------
   5       00:08:e3:ff:fc:28    g48    dynamic
  220      4c:d9:8f:00:31:7a    g1     dynamic
"""
PC_VLANS = """Vlan       Name                   Ports                Type     Authorization
---- ----------------- --------------------------- ------------ -------------
 1           1           g(1-24),ch(1-8)              other        Required
 220      REDE LAN       g(1,6),                    permanent     Required
                         g(36)
"""
PC_CONFIG = """interface range ethernet g(1,6)
switchport access vlan 220
exit
interface ethernet g48
switchport mode trunk
switchport trunk allowed vlan add 5
switchport trunk allowed vlan add 220-222
exit
hostname PC-5448
"""
REPLIES = {
    "show interfaces status": PC_STATUS, "show interfaces description": PC_NAMES, "show running-config": PC_CONFIG,
    "show bridge address-table": PC_MACS, "show vlan": PC_VLANS,
}


def add_switch(db, vendor, **kw):
    sw = Switch(**{"name": "SW-1", "ip_address": "10.0.0.1", "vendor": vendor, "username": "u", "password": encrypt_secret("p"), **kw})
    db.add(sw)
    db.commit()
    return sw


class Fake:
    base_prompt = "SW-1"

    def __init__(self, replies):
        self.replies = replies

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def send_command(self, command, **_):
        return self.replies.get(command, "% Error: Illegal parameter.")


def test_os10_ports(db, monkeypatch):
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake({"show interface status": OS10_STATUS, "show lldp neighbors": OS10_LLDP}))
    assert c.collect_switch_data(add_switch(db, "dell_os10"), db)["ports_collected"] == 5
    p = {x.name: x for x in db.query(SwitchPort)}
    assert list(p) == ["ethernet1/1/1", "ethernet1/1/2", "ethernet1/1/3", "ethernet1/1/4:1", "ethernet1/1/54"]
    core = p["ethernet1/1/2"]
    assert (core.description, core.status, core.speed, core.native_vlan, core.allowed_vlans) == ("link up core", "up", "25G", 1811, "1812-1815,3939")
    assert (core.uplink_remote_device, core.uplink_remote_port) == ("CORE-01", "ethernet1/1/10")
    assert (p["ethernet1/1/3"].status, p["ethernet1/1/3"].speed, p["ethernet1/1/3"].connected_device_type) == ("down", None, "host")
    assert (p["ethernet1/1/4:1"].port_type, p["ethernet1/1/4:1"].native_vlan, p["ethernet1/1/4:1"].description) == ("access", 20, "SRV 01")
    assert p["ethernet1/1/54"].port_type == "routed" and p["ethernet1/1/1"].allowed_vlans is None
    assert get_vendor_profile("dell_os10").interface_detail_cmd("ethernet1/1/4:1") == "show interface ethernet 1/1/4:1"
    assert "show interface status" in commands("dell_os10", core)["blocks"][0]["commands"]


def test_unknown_table_is_explained(db, monkeypatch):
    monkeypatch.setattr(c, "ConnectHandler", lambda **_: Fake({}))
    assert c.collect_switch_data(add_switch(db, "dell_os10"), db)["ports_collected"] == 0
    assert any("Nenhuma porta reconhecida" in x.message and "Illegal parameter" in x.message for x in db.query(AppLog))


def test_powerconnect_other_generations():
    pc6200 = """Port   Type                            Duplex  Speed    Neg  Link  Flow Control
                                                               State Status
-----  ------------------------------  ------  -------  ---- --------- ------------
1/g1   Gigabit - Level                 Full    1000     Auto  Up     Active
1/xg3  10G - Level                     N/A     Unknown  Auto  Down   Inactive
ch1    Link Aggregate                                         Up     N/A
"""
    assert [(p["name"], p["status"], p["speed"]) for p in parsers.parse_powerconnect_interfaces_status(pc6200)] == [("1/g1", "up", "1000"), ("1/xg3", "down", None), ("ch1", "up", None)]
    pc5500 = "gi1/0/1  1G-Copper    Full    1000  Enabled  Off  Up          Disabled On\ngi1/0/2  1G-Copper      --      --     --     --  Down           --     --"
    ports = parsers.parse_powerconnect_interfaces_status(pc5500)
    parsers.apply_powerconnect_config(ports, "interface gigabitethernet1/0/2\n switchport mode general\n switchport general allowed vlan add 10 tagged\n switchport general pvid 7\n!\n")
    assert [(p["name"], p["port_type"], p["native_vlan"], p["allowed_vlans"]) for p in ports] == [("gi1/0/1", "access", None, None), ("gi1/0/2", "trunk", 7, "10")]
    # The newest ones answer with the table of OS6.
    assert parsers.parse_powerconnect_interfaces_status("Gi1/0/1   SRV             Full   1000    Auto Up     Off   A  500")[0]["native_vlan"] == 500
    assert parsers.parse_powerconnect_mac_table("1    0000.E26D.2C2A   Dynamic   Gi1/0/3")[0]["port_name"] == "Gi1/0/3"
    ranges = parsers._powerconnect_range
    assert ranges("range ethernet g(1-3,6),g9") == ["g1", "g2", "g3", "g6", "g9"]
    assert ranges("range ethernet 1/g1-1/g3") == ["1/g1", "1/g2", "1/g3"]
    assert ranges("range gi1/0/1-2") == ["gigabitethernet1/0/1", "gigabitethernet1/0/2"]
    assert ranges("port-channel 1") == ranges("range port-channel 1") == [parsers.powerconnect_port_key("ch1")]
    lldp = "Port       Device ID          Port ID       System Name    Capabilities\n--------- ----------------- ------------- -------------- ------------\ng1        0060.704C.73FE    1             ts-7800-2      B\ng2        0060.704C.73FD    1             ts-7800-2      B, T\n"
    assert [(n["local_port"], n["remote_device"], parsers.classify_neighbor_capabilities(n["capabilities"])) for n in parsers.parse_powerconnect_lldp(lldp)] == [("g1", "ts-7800-2", "switch"), ("g2", "ts-7800-2", "phone")]


class OldServer(legacy_ssh.LegacyTransport):
    """Speaks only what the oldest PowerConnect does."""
    _preferred_kex = ("diffie-hellman-group1-sha1",)
    _preferred_keys = ("ssh-rsa",)
    _preferred_ciphers = ("3des-cbc",)
    _preferred_macs = ("hmac-sha1",)


class Rules(paramiko.ServerInterface):
    def __init__(self, inside):
        self.inside = inside

    def get_allowed_auths(self, _):
        return "password"

    def check_auth_none(self, _):
        return paramiko.AUTH_SUCCESSFUL if self.inside else paramiko.AUTH_FAILED

    def check_auth_password(self, user, password):
        return paramiko.AUTH_SUCCESSFUL if (user, password) == ("u", "p") else paramiko.AUTH_FAILED

    def check_channel_request(self, *_):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_pty_request(self, *_):
        return True

    def check_channel_shell_request(self, _):
        return True


def serve(listener, inside, sent, pager=None):
    sock, _ = listener.accept()
    t = OldServer(sock)
    t.server_key_dict["ssh-rsa"] = legacy_ssh._RsaSha1(key=paramiko.RSAKey.generate(1024).key)
    t.start_server(server=Rules(inside))
    ch = t.accept(10)

    def line(echo=True):
        text = ""
        while True:
            x = ch.recv(1).decode()
            if x in ("\r", "\n", ""):
                return text
            text += x
            if echo:
                ch.send(x)

    if inside:
        ch.send("\r\nUser Name:")
        user = line()
        ch.send("\r\nPassword:")
        if (user, line(False)) != ("u", "p"):
            ch.send("\r\nauthentication failed\r\nUser Name:")
            return
    ch.send("\r\nPC-5448# ")
    while t.is_active():
        command = line().strip()
        if command:
            sent.append(command)
        reply = REPLIES.get(command, "" if not command else "% Unrecognized command").split("\n")
        ch.send("\r\n")
        for i, text in enumerate(reply):
            if pager and i and i % 5 == 0:
                ch.send(pager[:8])
                time.sleep(0.1)
                ch.send(pager[8:])
                if ch.recv(1) != b" ":
                    return
                ch.send("\r" + " " * len(pager) + "\r" if i % 2 else "\b \b" * len(pager))
            ch.send(text + "\r\n")
        ch.send("PC-5448# ")


@pytest.mark.parametrize("inside", [True, False])
def test_powerconnect_over_its_old_ssh(db, inside):
    listener, sent = socket.create_server(("127.0.0.1", 0)), []
    threading.Thread(target=serve, args=(listener, inside, sent), daemon=True).start()
    sw = add_switch(db, "dell_powerconnect", ip_address="127.0.0.1", port=listener.getsockname()[1])
    result = c.collect_switch_data(sw, db)
    assert (result["ports_collected"], result["vlans_collected"], result["macs_collected"], sw.hostname) == (4, 2, 2, "PC-5448")
    p = {x.name: x for x in db.query(SwitchPort)}
    assert (p["g1"].description, p["g1"].port_type, p["g1"].native_vlan, p["g1"].speed) == ("TO_SRV05-VSAN_[DRAC]", "access", 220, "1000")
    assert (p["g48"].port_type, p["g48"].allowed_vlans, p["g36"].status, p["g36"].native_vlan) == ("trunk", "5,220-222", "down", None)
    assert [(v.vlan_id, v.name) for v in db.query(Vlan)] == [(1, "1"), (220, "REDE LAN")]
    assert {m.port_name for m in db.query(MacEntry)} == {"g1", "g48"}
    assert all(x.startswith(("show ", "terminal ")) for x in sent)
    listener.close()


@pytest.mark.parametrize("pager", ["--More-- or (q)uit", "More: <space>,  Quit: q, One line: <return>"])
def test_pages_are_turned(db, pager):
    from app.collectors.config_collector import fetch_running_config

    listener = socket.create_server(("127.0.0.1", 0))
    sw = add_switch(db, "dell_powerconnect", ip_address="127.0.0.1", port=listener.getsockname()[1])
    threading.Thread(target=serve, args=(listener, True, [], pager), daemon=True).start()
    assert fetch_running_config(sw).splitlines() == PC_CONFIG.strip().splitlines()
    threading.Thread(target=serve, args=(listener, True, [], pager), daemon=True).start()
    result = c.collect_switch_data(sw, db)
    assert (result["ports_collected"], result["vlans_collected"], result["macs_collected"]) == (4, 2, 2)
    listener.close()


def test_silence_is_explained(db, monkeypatch):
    monkeypatch.setattr(legacy_ssh._Paged, "IDLE", 1)
    monkeypatch.setitem(REPLIES, "show interfaces status", "Port\n" * 7)
    listener = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=serve, args=(listener, True, [], "Tecla desconhecida?"), daemon=True).start()
    with pytest.raises(RuntimeError, match="parou de responder a 'show interfaces status' depois de"):
        c.collect_switch_data(add_switch(db, "dell_powerconnect", ip_address="127.0.0.1", port=listener.getsockname()[1]), db)
    listener.close()


def test_wrong_password_is_explained(db):
    listener = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=serve, args=(listener, True, []), daemon=True).start()
    with pytest.raises(RuntimeError, match="recusou o usuário ou a senha"):
        c.collect_switch_data(add_switch(db, "dell_powerconnect", ip_address="127.0.0.1", port=listener.getsockname()[1], password=encrypt_secret("x")), db)
    listener.close()


def test_old_algorithms_stay_with_powerconnect():
    from netmiko.ssh_dispatcher import CLASS_MAPPER

    assert not any(x.endswith("-sha1") for x in paramiko.Transport._preferred_kex) and "ssh-rsa" not in paramiko.Transport._preferred_keys
    assert "ssh-rsa" not in paramiko.RSAKey.HASHES
    assert [v for v, k in CLASS_MAPPER.items() if k is legacy_ssh.PowerConnectSSH] == ["dell_powerconnect"]
    assert get_vendor_profile("dell_powerconnect").interface_detail_cmd("g1") == "show interfaces status ethernet g1\nshow interfaces counters ethernet g1"
