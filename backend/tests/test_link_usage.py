import socket
import threading
from datetime import datetime, timedelta

import pytest

from app.models import (
    AppRule,
    AutomationSettings,
    DnsSettings,
    FlowRecord,
    HostName,
    InterfaceTraffic,
    KnownNetwork,
    SflowInterface,
    Site,
    Switch,
)

AGENT = "10.99.0.1"
UPLINK = 49


@pytest.fixture
def lab(db):
    """A switch with an uplink. Host .5 floods it in the last half hour."""
    hq, branch = Site(name="Matriz"), Site(name="Filial")
    db.add_all([hq, branch])
    db.flush()
    db.add(Switch(name="SW-A", ip_address=AGENT, username="x", password="x", site_id=hq.id))
    db.add_all([KnownNetwork(cidr="10.1.0.0/24", name="Usuários", site_id=hq.id), KnownNetwork(cidr="10.2.0.0/24", name="Filial", site_id=branch.id)])
    db.add(KnownNetwork(cidr="10.2.0.9/32", name="Arquivos"))
    link = SflowInterface(agent_ip=AGENT, if_index=UPLINK, name="Te1/0/1", role_auto="edge", speed_bps=10**9)
    db.add_all([link, AutomationSettings(id=1)])
    db.commit()
    now = datetime.utcnow().replace(second=0, microsecond=0)
    lab = Lab(db, now, link, hq, branch)
    for day in (0, 1, 7):
        for minute in range(5, 60, 5):
            stamp = now - timedelta(days=day, minutes=minute)
            lab.flow(stamp, "10.1.0.7", "10.2.0.9", 443, 1000, output_if=UPLINK, vlan=10)
            lab.flow(stamp, "8.8.8.8", "10.1.0.7", 53, 100, input_if=UPLINK)
            lab.flow(stamp, "10.1.0.7", "10.1.0.8", 445, 50000, input_if=1, output_if=2)  # not on the uplink
            if minute <= 30 and day == 0:
                lab.flow(stamp, "10.1.0.5", "10.2.0.9", 11112, 90000, output_if=UPLINK, vlan=20)
    db.commit()
    return lab


class Lab:
    def __init__(self, db, now, link, hq, branch):
        self.db, self.now, self.link, self.hq, self.branch = db, now, link, hq, branch

    def flow(self, bucket, src, dst, port, size, **kw):
        self.db.add(FlowRecord(bucket=bucket, agent_ip=AGENT, switch_id=1, src_ip=src, dst_ip=dst, protocol=6, service_port=port, bytes=size,
                               packets=size // 100, samples=1, sampling_rate=100, **kw))

    def view(self, hours=1, start=None, end=None, compare="previous", **scope):
        from app.analytics.flows import Scope, build_flow_overview

        return build_flow_overview(self.db, hours, Scope(**scope), start, end, compare)


def test_from_a_peak_to_the_conversation(lab):
    link = dict(interface=lab.link, direction="out")
    everything = lab.view(**link)
    assert everything["totals"]["bytes"] == 11 * 1000 + 6 * 90000  # nothing local, nothing inbound
    # Select the peak in the chart, then keep narrowing with the period kept.
    peak = dict(start=lab.now - timedelta(minutes=31), end=lab.now - timedelta(minutes=4))
    data = lab.view(**peak, **link)
    assert data["top_sources"][0]["ip"] == "10.1.0.5" and data["top_destinations"][0]["name"] == "Arquivos"
    (talk, *_) = data["conversations"]
    one = lab.view(**peak, **link, ip=talk["a"], peer=talk["b"], service=talk["service_key"])
    assert one["totals"]["bytes"] == 6 * 90000 and len(one["conversations"]) == 1
    assert (one["since"], one["until"]) == (data["since"], data["until"])
    assert lab.view(interface=lab.link, direction="in")["totals"]["bytes"] == 1100


def test_filters_by_vlan_and_site(lab):
    assert lab.view(vlan=20)["totals"]["bytes"] == 6 * 90000
    assert lab.view(vlan=0)["totals"]["bytes"] == 11 * 50100
    branch = lab.view(site_id=lab.branch.id)
    assert branch["totals"]["bytes"] == 11 * 1000 + 6 * 90000
    rows = {s["name"]: (s["sent"], s["received"]) for s in lab.view(interface=lab.link)["sites"]}
    volume = 11 * 1000 + 6 * 90000
    assert rows == {"Matriz": (volume, 1100), "Filial": (0, volume), "Internet": (1100, 0)}


def test_comparison_with_other_days(lab):
    for mode, days in (("day", 1), ("week", 7)):
        data = lab.view(compare=mode, interface=lab.link, direction="out")
        assert data["compare"]["mode"] == mode and data["since"] - data["compare"]["since"] == timedelta(days=days)
        assert data["totals"]["previous_bytes"] == 11 * 1000
        past = {s["ip"]: s["previous"] for s in data["top_sources"]}
        assert past == {"10.1.0.5": 0, "10.1.0.7": 11 * 1000}
        assert sum(t["reference"] for t in data["timeline"]) * 60 * 1e6 / 8 == pytest.approx(11 * 1000)
        assert {c["previous"] for c in data["conversations"]} == {0, 11 * 1000}
    assert lab.view(hours=48, compare="day")["compare"]["mode"] == "previous"  # would overlap
    assert lab.view(hours=24, compare="week")["compare"]["complete"] is False  # older than the collection
    assert lab.view(hours=24, compare="day")["compare"]["complete"] is True


def test_old_periods_read_the_aggregates(lab):
    from app.flows import rollup

    lab.db.query(AutomationSettings).update({"flow_retention_days": 3})
    lab.db.commit()
    rollup.run_rollups(lab.now + timedelta(hours=2))
    old = dict(start=lab.now - timedelta(days=7, hours=1), end=lab.now - timedelta(days=7))
    data = lab.view(**old, interface=lab.link, direction="out")
    assert data["aggregated"] and data["bucket_seconds"] == 300 and data["totals"]["bytes"] == 11 * 1000


def test_volume_measured_by_the_counters(lab):
    for minute in (5, 10):
        lab.db.add(InterfaceTraffic(interface_id=lab.link.id, resolution=60, bucket=lab.now - timedelta(minutes=minute), counter_seconds=60,
                                    in_bytes=7, out_bytes=1000, in_packets=1, out_packets=1))
    lab.db.commit()
    assert lab.view(interface=lab.link, direction="out")["link"]["measured_bytes"] == 2000
    assert lab.view(interface=lab.link)["link"]["measured_bytes"] == 2014


def test_application_rules(lab):
    lab.db.add_all([AppRule(name="PACS", port_from=11000, port_to=12000), AppRule(name="Web", protocol=6, port_from=443, port_to=445),
                    AppRule(name="Arquivos", protocol=6, port_from=445, port_to=445), AppRule(name="Só UDP", protocol=17, port_from=53, port_to=53)])
    lab.db.commit()
    rows = {s["label"]: s for s in lab.view()["services"]}
    assert rows["PACS"]["bytes"] == 6 * 90000 and "DNS (TCP 53)" in rows and "Só UDP" not in rows
    # The narrowest rule wins, both in the ranking and in the filter.
    assert rows["Arquivos"]["bytes"] == 11 * 50000 and rows["Web"]["bytes"] == 11 * 1000
    for row in rows.values():
        assert lab.view(service=row["key"])["totals"]["bytes"] == row["bytes"], row
    with pytest.raises(ValueError):
        lab.view(service="app-999")


def dns_server(names):
    """Answers PTR queries from `names`; None means the server fails."""
    import dns.message
    import dns.rcode
    import dns.reversename
    import dns.rrset

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    asked = []

    def serve():
        while True:
            try:
                wire, client = sock.recvfrom(2048)
            except OSError:
                return
            query = dns.message.from_wire(wire)
            question = query.question[0].name
            ip = dns.reversename.to_address(question)
            asked.append(ip)
            answer = dns.message.make_response(query)
            if ip not in names:
                answer.set_rcode(dns.rcode.NXDOMAIN)
            elif names[ip] is None:
                answer.set_rcode(dns.rcode.SERVFAIL)
            else:
                answer.answer.append(dns.rrset.from_text(question, 60, "IN", "PTR", names[ip] + "."))
            sock.sendto(answer.to_wire(), client)

    threading.Thread(target=serve, daemon=True).start()
    return sock, asked


def test_reverse_dns_with_cache(lab, monkeypatch):
    import dns.resolver

    from app.flows.names import host_names, resolve_hosts

    db = lab.db
    names = {"10.1.0.5": "pc-ana.empresa.local", "10.1.0.8": None, "10.2.0.9": "srv.empresa.local"}
    sock, asked = dns_server(names)
    monkeypatch.setattr(dns.resolver.Resolver, "port", property(lambda s: sock.getsockname()[1], lambda s, v: None), raising=False)
    db.add(DnsSettings(id=1, enabled=True, servers="127.0.0.1", resolve_public=False, cache_hours=24))
    db.commit()
    assert resolve_hosts(lab.now) == 4
    assert "8.8.8.8" not in asked  # public addresses stay inside unless asked for
    db.rollback()
    assert {h.ip: h.status for h in db.query(HostName)} == {"10.1.0.5": "found", "10.1.0.7": "missing", "10.1.0.8": "failed", "10.2.0.9": "found"}
    # The registered name wins over DNS.
    assert host_names(db, ["10.1.0.5", "10.2.0.9", "10.1.0.7", "outros", None]) == {"10.1.0.5": "pc-ana.empresa.local", "10.2.0.9": "Arquivos"}
    assert resolve_hosts(lab.now) == 0  # cached
    names["10.1.0.8"] = "pc-rui.empresa.local"
    assert resolve_hosts(lab.now + timedelta(minutes=30)) == 0
    names["10.1.0.5"] = None
    db.query(HostName).update({"next_check_at": lab.now})
    db.commit()
    resolve_hosts(lab.now)
    db.rollback()
    db.expire_all()
    assert db.get(HostName, "10.1.0.8").name == "pc-rui.empresa.local"
    assert db.get(HostName, "10.1.0.5").name == "pc-ana.empresa.local"  # kept while the server fails
    db.query(DnsSettings).update({"resolve_public": True})
    db.commit()
    resolve_hosts(lab.now)
    assert "8.8.8.8" in asked
    sock.close()
