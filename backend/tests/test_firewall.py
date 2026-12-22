from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.firewall.adapters import identify

SP = ZoneInfo("America/Sao_Paulo")
FORTI = (
    '<189>date=2026-12-15 time=09:59:30 devname="FW-MATRIZ" devid="FGT60F0000000001" eventtime=1797339570123456789 tz="-0300" logid="0000000013" '
    'type="traffic" subtype="forward" level="notice" vd="root" srcip=10.1.0.66 srcport=51514 srcintf="lan" dstip=203.0.113.50 dstport=443 dstintf="wan1" '
    'sessionid=12345 proto=6 action="close" policyid=7 policyname="Saida \\"web\\"" service="HTTPS" trandisp="snat" transip=198.51.100.1 transport=40001 '
    'duration=600 sentbyte=1420 rcvdbyte=6310 app="Google.Drive" user="maria"'
)
SONIC = (
    '<134>  id=firewall sn=C0EAE4000001 time="2026-12-15 12:59:30 UTC" fw=198.51.100.9 pri=6 c=1024 m=537 msg="Connection Closed" n=101 usr="CORP\\joao" '
    'src=10.1.0.66:51515:X0:pc.local dst=203.0.113.50:443:X1 natSrc=198.51.100.9:40001 natDst=203.0.113.50:443 proto=tcp/https sent=798 rcvd=12352 '
    'cdur=30000 rule="15 (LAN->WAN)" fw_action="NA"'
)


def parse(raw):
    return identify(raw).parse(raw, SP)


# --- adapters ---


def test_fortigate_allowed_with_nat():
    adapter = identify(FORTI)
    e = adapter.parse(FORTI, SP)
    assert adapter.identity(FORTI) == ("FW-MATRIZ", "FGT60F0000000001")
    assert (e.src_ip, e.dst_ip, e.protocol, e.dst_port, e.action) == ("10.1.0.66", "203.0.113.50", 6, 443, "allowed")
    assert (e.nat_src_ip, e.nat_dst_ip, e.rule, e.user, e.app, e.duration) == ("198.51.100.1", None, 'Saida "web" (ID 7)', "maria", "Google.Drive", 600)
    assert e.at.replace(microsecond=0) == datetime(2026, 12, 15, 12, 59, 30)


def test_fortigate_time_without_nanoseconds():
    want = datetime(2026, 12, 15, 12, 59, 30)
    assert parse(FORTI.replace("eventtime=1797339570123456789", "eventtime=1797339570")).at == want
    assert parse(FORTI.replace("eventtime=1797339570123456789 ", "")).at == want
    assert parse(FORTI.replace("eventtime=1797339570123456789 ", "").replace('tz="-0300" ', "")).at == want


def test_fortigate_blocked():
    e = parse(FORTI.replace('action="close" policyid=7 policyname="Saida \\"web\\""', 'action="deny" policyid=0'))
    assert (e.action, e.rule) == ("blocked", "Bloqueio implícito (ID 0)")
    assert parse(FORTI.replace("app=", 'utmaction="block" app=')).action == "blocked"


def test_fortigate_destination_nat():
    e = parse(FORTI.replace("transip=198.51.100.1 transport=40001", "tranip=10.2.0.9 tranport=8443"))
    assert (e.nat_src_ip, e.nat_dst_ip, e.nat_dst_port) == (None, "10.2.0.9", 8443)


def test_sonicwall_allowed_with_nat():
    e = parse(SONIC)
    assert (e.src_ip, e.dst_ip, e.protocol, e.dst_port, e.action) == ("10.1.0.66", "203.0.113.50", 6, 443, "allowed")
    assert (e.nat_src_ip, e.nat_dst_ip, e.rule, e.user, e.duration) == ("198.51.100.9", None, "15 (LAN->WAN)", "CORP\\joao", 30)
    assert e.at == datetime(2026, 12, 15, 12, 59, 30)
    assert parse(SONIC.replace("12:59:30 UTC", "09:59:30")).at == e.at


@pytest.mark.parametrize("change,action", [
    ({"m=537": "m=36", "Connection Closed": "TCP connection dropped"}, "blocked"),
    ({"m=537": "m=1999", "Connection Closed": "Packet dropped - policy"}, "blocked"),
    ({'fw_action="NA"': 'fw_action="drop"'}, "blocked"),
    ({"m=537": "m=98"}, "allowed"),
    ({"m=537": "m=82", "Connection Closed": "Possible port scan detected"}, "detected"),
])
def test_sonicwall_actions(change, action):
    raw = SONIC
    for a, b in change.items():
        raw = raw.replace(a, b)
    assert parse(raw).action == action


def test_sonicwall_unknown_user_and_ipv6():
    assert parse(SONIC.replace("CORP\\joao", "Unknown (SSO failed)")).user is None
    e = parse(SONIC.replace("src=10.1.0.66:51515:X0:pc.local dst=203.0.113.50:443:X1", "src=::51515:X0 srcV6=2001:db8::1 dst=::443:X1 dstV6=2001:db8::2"))
    assert (e.src_ip, e.dst_ip) == ("2001:db8::1", "2001:db8::2")


@pytest.mark.parametrize("raw", [
    FORTI.replace('type="traffic"', 'type="event"'),
    FORTI.replace("srcip=10.1.0.66", "srcip=abc"),
    SONIC.replace("m=537", "m=4").replace("Connection Closed", "Interface up"),
    SONIC.replace("src=10.1.0.66:51515:X0:pc.local", ""),
])
def test_other_messages_are_not_traffic(raw):
    assert parse(raw) is None


@pytest.mark.parametrize("raw", ["<189>45: SW-CORE-01: %LINK-3-UPDOWN: Interface Gi1/0/1, changed state to up", "", "CEF:0|Fortinet|Fortigate|v7.0|13|traffic|3|src=1.1.1.1"])
def test_other_devices_are_not_firewalls(raw):
    assert identify(raw) is None


# --- collection and correlation ---

NOW = datetime(2026, 12, 15, 13, 0)
FW = "10.0.0.1"
HOST, SITE = "10.1.0.66", "203.0.113.50"


class Lab:
    def __init__(self, db):
        from app.firewall.collector import FirewallCollector
        from app.models import Firewall

        self.db, self.collector = db, FirewallCollector()
        self.firewall = Firewall(source_ip=FW, vendor="fortigate", name="FW", authorized=True)
        db.add(self.firewall)
        db.commit()
        self.collector.flush()

    def log(self, raw=FORTI, now=NOW, **changes):
        for a, b in changes.items():
            old = {"src": "srcip=10.1.0.66", "dst": "dstip=203.0.113.50", "port": "dstport=443", "nat": "transip=198.51.100.1", "user": 'user="maria"'}[a]
            assert old in raw
            raw = raw.replace(old, b)
        taken = self.collector.handle(raw, FW, now)
        self.collector.flush()
        return taken

    def flow(self, src=HOST, dst=SITE, port=443, ago=5, to_service=True, **kw):
        from app.models import FlowRecord

        self.db.add(FlowRecord(bucket=NOW - timedelta(minutes=ago), agent_ip="10.99.0.1", src_ip=src, dst_ip=dst, protocol=6, service_port=port, bytes=1,
                               packets=1, samples=1, sampling_rate=1, to_service=to_service, **kw))

    def view(self, subject=HOST, kind="exfiltration", scope=None):
        from app.firewall.correlate import firewall_view
        from app.models import Alert

        alert = Alert(kind=kind, subject=subject, severity="warning", started_at=NOW - timedelta(minutes=30), evidence={"scope": scope or {}})
        self.db.add(alert)
        self.db.commit()
        return firewall_view(self.db, alert, NOW)


@pytest.fixture
def lab(db):
    return Lab(db)


def test_alert_shows_user_rule_and_action(lab):
    lab.flow()
    assert lab.log()
    view = lab.view()
    assert (view["status"], view["confidence"], view["conversations"], view["matched"]) == ("matched", "high", 1, 1)
    row = view["rows"][0]
    assert (row["user"], row["rule"], row["action"], row["app"], row["nat_src_ip"]) == ("maria", 'Saida "web" (ID 7)', "allowed", "Google.Drive", "198.51.100.1")


def test_answers_match_the_same_connection(lab):
    lab.flow(SITE, HOST, to_service=False)
    lab.log()
    assert lab.view(SITE)["confidence"] == "high"
    lab.flow(SITE, HOST, to_service=None)
    view = lab.view(SITE)
    assert view["matched"] == view["conversations"] == 2


def test_address_after_nat(lab):
    """The switch is outside the firewall and sees only the NAT address."""
    lab.flow("198.51.100.1")
    lab.log()
    view = lab.view("198.51.100.1")
    assert (view["confidence"], view["rows"][0]["user"], view["rows"][0]["src_ip"]) == ("high", "maria", HOST)
    lab.log(src="srcip=10.1.0.67", user='user="jose"')
    view = lab.view("198.51.100.1")
    assert {r["confidence"] for r in view["rows"]} == {"medium"} and {r["user"] for r in view["rows"]} == {"maria", "jose"}


def test_destination_nat(lab):
    """A published server: the switch sees its internal address."""
    lab.flow(HOST, "10.2.0.9", 8443)
    lab.log(nat="tranip=10.2.0.9 tranport=8443")
    assert lab.view()["confidence"] == "high"


def test_other_port_is_less_certain(lab):
    lab.flow(port=22)
    lab.log()
    view = lab.view()
    assert view["confidence"] == "medium" and "porta" in view["rows"][0]["doubts"][0]
    lab.log(port="dstport=22", user='user="ana"')
    assert [r["user"] for r in lab.view()["rows"]] == ["ana"]  # the exact one wins


def test_no_match_is_told_apart(lab, db):
    from app.models import AutomationSettings

    lab.flow()
    assert lab.view()["status"] == "no-logs"
    lab.log(dst="dstip=203.0.113.99")
    view = lab.view()
    assert (view["status"], view["rows"], view["confidence"]) == ("no-match", [], None)
    assert view["users"][0]["user"] == "maria"  # seen at the address, not tied to the traffic
    lab.firewall.authorized = False
    assert lab.view()["status"] == "no-firewall"
    lab.firewall.authorized = True
    db.query(AutomationSettings).update({"firewall_retention_days": 30})
    db.query(type(lab.firewall)).update({"clock_offset": None})
    from app.firewall.correlate import firewall_view
    from app.models import Alert

    old = Alert(kind="ddos", subject=HOST, severity="warning", started_at=NOW - timedelta(days=60), ended_at=NOW - timedelta(days=59), evidence={})
    db.add(old)
    db.commit()
    assert firewall_view(db, old, NOW)["status"] == "expired"


def test_time_window(lab):
    lab.flow(ago=5)
    late = NOW + timedelta(hours=3)
    short = FORTI.replace("eventtime=1797339570123456789", f"eventtime={1797339570 + 3 * 3600}")
    lab.log(short, now=late)
    assert lab.view()["status"] == "no-logs"
    # A session logged only when it ends, hours after the alert.
    lab.log(short.replace("duration=600", "duration=14400"), now=late)
    from app.firewall.correlate import firewall_view
    from app.models import Alert

    alert = Alert(kind="exfiltration", subject=HOST, severity="warning", started_at=NOW - timedelta(minutes=30), ended_at=NOW, evidence={})
    lab.db.add(alert)
    lab.db.commit()
    assert firewall_view(lab.db, alert, late)["confidence"] == "high"


def test_only_traffic_of_the_alert(lab):
    lab.flow(port=443)
    lab.flow(dst="203.0.113.60", port=445)
    lab.log()
    assert lab.view(scope={"ports": [445]})["status"] == "no-match"
    assert lab.view(scope={"peers": [SITE]})["conversations"] == 1


def test_link_alert(lab, db):
    from app.firewall.correlate import firewall_view
    from app.models import Alert, AlertLink, SflowInterface

    port = SflowInterface(agent_ip="10.99.0.1", if_index=7, name="Gi1/0/7")
    db.add(port)
    db.flush()
    start = NOW - timedelta(minutes=30)
    link = AlertLink(interface_id=port.id, metric="in_bps", current=1, expected=1, peak=1, started_at=start, last_exceeded_at=NOW, last_data_at=NOW)
    alert = Alert(kind="traffic", severity="warning", started_at=start, evidence={}, links=[link])
    db.add(alert)
    lab.flow(input_if=7)
    lab.flow(dst="203.0.113.60", input_if=8)
    lab.log()
    view = firewall_view(db, alert, NOW)
    assert (view["conversations"], view["confidence"]) == (1, "high")


def test_wrong_clock(lab, db):
    from app.firewall.correlate import clock_status

    lab.flow()
    late = NOW + timedelta(hours=3)
    lab.log(now=late)  # stored by the time it arrived
    db.refresh(lab.firewall)
    assert clock_status(lab.firewall.clock_offset, 60) == "timezone"
    lab.log(now=NOW + timedelta(minutes=5))
    view = lab.view()
    assert view["confidence"] == "medium" and "relógio" in view["rows"][0]["doubts"][0]
    assert [clock_status(v, 60) for v in (None, 3, -59, 400, 900)] == ["unknown", "ok", "ok", "skew", "skew"]


def test_equal_connections_are_added_up(lab, db):
    from app.models import FirewallLog

    for _ in range(5):
        lab.collector.handle(FORTI, FW, NOW)
    lab.collector.flush()
    assert [r.records for r in db.query(FirewallLog)] == [5]


def test_unknown_source_waits_for_authorization(lab, db):
    from app.models import Firewall, FirewallLog

    assert not lab.collector.handle(SONIC, "10.0.0.2", NOW)  # stays in the general syslog
    lab.collector.flush()
    found = db.query(Firewall).filter_by(source_ip="10.0.0.2").one()
    assert (found.vendor, found.serial, found.authorized) == ("sonicwall", "C0EAE4000001", None)
    assert not lab.collector.handle(SONIC, "10.0.0.2", NOW)
    found.authorized = True
    db.commit()
    lab.collector.flush()
    assert lab.collector.handle(SONIC, "10.0.0.2", NOW)
    assert not lab.collector.handle(SONIC.replace("m=537", "m=4").replace("Connection Closed", "Interface up"), "10.0.0.2", NOW)
    lab.collector.flush()
    assert db.query(FirewallLog).count() == 1


def test_untrusted_sizes_fit(lab, db):
    from app.models import FirewallLog

    lab.log(user=f'user="{"x" * 5000}"')
    lab.log(port="dstport=99999999999999999999999")
    assert db.query(FirewallLog).count() == 2
