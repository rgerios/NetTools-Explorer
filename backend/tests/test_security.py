from datetime import datetime, timedelta

import pytest

from app.models import AdminPair, Alert, FlowRecord, FlowRollup, HostName, KnownNetwork, SecurityException, SecurityRule, Site

NOW = datetime(2026, 12, 15, 13, 0)
END = NOW - timedelta(minutes=2)  # end of the evaluated window
EVIL, SERVER = "10.1.0.66", "10.2.0.9"


class Lab:
    def __init__(self, db):
        self.db = db

    def flow(self, src, dst, port, ago=1, protocol=6, packets=1000, size=100, syn=0, to_service=True, counted=True, samples=1):
        """Traffic of one minute, `ago` minutes before the end of the window."""
        self.db.add(FlowRecord(bucket=END - timedelta(minutes=ago), agent_ip="10.99.0.1", src_ip=src, dst_ip=dst, protocol=protocol, service_port=port,
                               bytes=packets * size, packets=packets, samples=samples, sampling_rate=1000, syn_packets=syn, to_service=to_service, counted=counted))

    def tune(self, kind, enabled=True, **params):
        from app.detection.security import security_rules

        row = security_rules(self.db)[kind]
        row.params, row.enabled = {**row.params, **params}, enabled
        self.db.commit()

    def ignore(self, cidr, *rules):
        self.db.add(SecurityException(cidr=cidr, name="autorizado", rules=list(rules)))

    def run(self, kind, now=NOW):
        """Open alerts of the rule. The others must have worked too."""
        from app.detection.security import run_security

        self.db.commit()
        run_security(now)
        self.db.expire_all()
        assert "error" not in {r.state["status"] for r in self.db.query(SecurityRule)}
        return self.db.query(Alert).filter(Alert.kind == kind, Alert.ended_at.is_(None)).order_by(Alert.id).all()

    def status(self, kind):
        return self.db.get(SecurityRule, kind).state["status"]


@pytest.fixture
def lab(db):
    return Lab(db)


def listed(alert, title):
    return next(part["rows"] for part in alert.evidence["lists"] if part["title"] == title)


# --- horizontal scan ---


def sweep(lab, src=EVIL, hosts=40, port=445, net="10.2.0", **kw):
    for n in range(1, hosts + 1):
        lab.flow(src, f"{net}.{n}", port, ago=1 + n % 50, **{"syn": 1000, **kw})


def test_horizontal_scan(lab):
    sweep(lab)
    (a,) = lab.run("horizontal-scan")
    assert (a.subject, a.severity) == (EVIL, "warning") and "SMB (TCP 445) em 40 hosts" in a.hypothesis
    assert listed(a, "Portas procuradas")[0]["text"] == "40 hosts" and len(listed(a, "Alguns destinos")) == 8


def test_horizontal_scan_ignores_ordinary_traffic(lab):
    sweep(lab, hosts=20)  # few hosts
    sweep(lab, src=SERVER, net="10.3.0", syn=0, to_service=False)  # a server answering its clients
    sweep(lab, src="10.1.0.7", net="142.250.1", port=443)  # browsing
    sweep(lab, src="10.1.0.8", net="10.4.0", syn=0)  # connections already open
    assert lab.run("horizontal-scan") == []


def test_horizontal_scan_exception(lab):
    sweep(lab)
    lab.ignore(f"{EVIL}/32", "horizontal-scan")
    assert lab.run("horizontal-scan") == []


# --- vertical scan ---


def probe(lab, ports=30, src=EVIL):
    for n in range(ports):
        lab.flow(src, SERVER, 100 + n, ago=1 + n, syn=1000)


def test_vertical_scan(lab):
    probe(lab)
    (a,) = lab.run("vertical-scan")
    assert a.subject == EVIL and f"30 portas de {SERVER}" in a.hypothesis
    assert listed(a, "Hosts varridos")[0]["ip"] == SERVER


def test_vertical_scan_ignores_a_few_ports(lab):
    probe(lab, ports=10)
    for n in range(40):  # many clients, one port each
        lab.flow(f"10.1.1.{n}", SERVER, 200 + n, syn=1000)
    assert lab.run("vertical-scan") == []


def test_vertical_scan_exception(lab):
    probe(lab)
    lab.ignore("10.1.0.0/24", "vertical-scan")
    assert lab.run("vertical-scan") == []


# --- DDoS ---


def flood(lab, sources=200, pps=40000, before=0, dst=SERVER):
    lab.flow("10.9.0.1", "10.9.0.2", 443, ago=30)  # collection was working
    if before:
        for ago in range(6, 66):
            lab.flow("10.1.0.1", dst, 443, ago=ago, packets=before * 60)
    for n in range(sources):
        lab.flow(f"203.0.{n // 250}.{n % 250 + 1}", dst, 443, ago=1 + n % 5, packets=pps * 300 // sources, size=64)


def test_ddos(lab):
    flood(lab, before=1000)
    (a,) = lab.run("ddos")
    assert (a.subject, a.severity) == (SERVER, "critical") and "40.000 pacotes/s de 200 origens; antes recebia 1.000" in a.hypothesis
    # Still an alert after the attack fills the reference hour.
    for minute in range(1, 90):
        for n in range(120):
            lab.flow(f"203.0.0.{n + 1}", SERVER, 443, ago=-minute, packets=20000)
    assert [x.id for x in lab.run("ddos", NOW + timedelta(minutes=88))] == [a.id]


@pytest.mark.parametrize("case", [dict(sources=20), dict(pps=5000), dict(before=20000)])
def test_ddos_needs_volume_sources_and_growth(lab, case):
    flood(lab, **case)
    assert lab.run("ddos") == []


def test_ddos_exception(lab):
    flood(lab)
    lab.ignore(f"{SERVER}/32", "ddos")
    assert lab.run("ddos") == []


# --- SYN flood ---


def syns(lab, syn=1000, other=0):
    """`syn` requests per second and `other` ordinary packets per second."""
    for ago in range(1, 6):
        lab.flow("203.0.113.5", SERVER, 443, ago=ago, packets=syn * 60, syn=syn * 60, size=64)
        if other:
            lab.flow("10.1.0.5", SERVER, 443, ago=ago, packets=other * 60)


def test_syn_flood(lab):
    syns(lab)
    (a,) = lab.run("syn-flood")
    assert a.subject == SERVER and "1.000 pedidos de conexão por segundo em HTTPS (TCP 443), 100%" in a.hypothesis
    assert listed(a, "Principais origens")[0]["ip"] == "203.0.113.5"


@pytest.mark.parametrize("case", [dict(syn=100), dict(syn=1000, other=5000)])
def test_syn_flood_ignores_normal_connections(lab, case):
    syns(lab, **case)
    assert lab.run("syn-flood") == []


def test_syn_flood_exception(lab):
    syns(lab)
    lab.ignore("203.0.113.0/24", "syn-flood")
    assert lab.run("syn-flood") == []


# --- exfiltration ---


def uploads(lab, megabytes, usual=0, dst="198.51.100.7", days=15):
    """Upload in the window, after `days` with `usual` megabytes per hour."""
    for hour in range(1, days * 24 + 1):
        bucket = END.replace(minute=0) - timedelta(hours=hour + 1)
        lab.db.add(FlowRollup(resolution=3600, bucket=bucket, agent_ip="10.99.0.1", src_ip=EVIL, dst_ip="198.51.100.7", protocol=6, service_port=443,
                              bytes=usual * 10**6, packets=1, samples=1, sampling_rate=1, counted=True, counted_switch=True))
    for ago in range(1, 51):
        lab.flow(EVIL, dst, 443, ago=ago, packets=megabytes * 10**6 // 50 // 1000, size=1000)


def test_exfiltration(lab):
    uploads(lab, 2000, usual=100)
    (a,) = lab.run("exfiltration")
    assert a.subject == EVIL and "Enviou 2,0 GB" in a.hypothesis and "100 MB" in a.hypothesis
    assert listed(a, "Principais destinos")[0]["ip"] == "198.51.100.7"


@pytest.mark.parametrize("case", [dict(megabytes=2000, usual=1500), dict(megabytes=100), dict(megabytes=2000, dst=SERVER)])
def test_exfiltration_ignores_usual_small_or_internal(lab, case):
    uploads(lab, **case)
    assert lab.run("exfiltration") == [] and lab.status("exfiltration") == "active"


def test_exfiltration_exception(lab):
    uploads(lab, 2000)
    lab.ignore("198.51.100.0/24", "exfiltration")  # cloud backup
    assert lab.run("exfiltration") == []


def test_exfiltration_waits_for_history(lab):
    uploads(lab, 2000, days=5)
    assert lab.run("exfiltration") == [] and lab.status("exfiltration") == "learning"


def test_public_range_of_a_site_is_internal(lab):
    site = Site(name="Filial")
    lab.db.add(site)
    lab.db.flush()
    lab.db.add(KnownNetwork(cidr="198.51.100.0/24", name="Filial", site_id=site.id))
    uploads(lab, 2000)
    assert lab.run("exfiltration") == []


# --- lateral movement ---


def access(lab, hosts=5, src=EVIL, ago=1, port=3389):
    for n in range(hosts):
        lab.flow(src, f"10.2.0.{n + 1}", port, ago=ago)


def learned(lab):
    """The rule has been watching for three weeks."""
    lab.run("lateral-movement", NOW - timedelta(days=21))
    assert lab.status("lateral-movement") == "learning"


def test_lateral_movement(lab):
    learned(lab)
    access(lab)
    (a,) = lab.run("lateral-movement")
    assert a.subject == EVIL and "5 acessos administrativos inéditos a 5 hosts" in a.hypothesis
    assert listed(a, "Destinos inéditos")[0]["text"] == "RDP (TCP 3389)"


def test_lateral_movement_ignores_known_and_few(lab):
    learned(lab)
    access(lab, ago=3 * 24 * 60 + 1)
    lab.run("lateral-movement", NOW - timedelta(days=3))
    lab.db.query(Alert).delete()
    access(lab)  # the same hosts again
    access(lab, hosts=2, src="10.1.0.8")
    access(lab, src="10.1.0.9", port=443)
    assert lab.run("lateral-movement") == []


def test_lateral_movement_exception(lab):
    learned(lab)
    access(lab)
    lab.ignore(f"{EVIL}/32", "lateral-movement")
    assert lab.run("lateral-movement") == []
    assert lab.db.query(AdminPair).count() == 5  # known anyway


def test_a_port_added_later_learns_first(lab):
    learned(lab)
    lab.tune("lateral-movement", ports=[3389, 5900])
    access(lab, port=5900)
    assert lab.run("lateral-movement") == []


# --- external DNS ---


def test_external_dns(lab):
    lab.tune("external-dns", servers=["10.0.0.10/32", "1.1.1.1/32"])
    lab.flow(EVIL, "8.8.8.8", 53, protocol=17, samples=5)
    lab.db.add(HostName(ip=EVIL, name="pc-ana", status="found", next_check_at=NOW))
    (a,) = lab.run("external-dns")
    assert a.subject == "8.8.8.8" and listed(a, "Quem consulta")[0]["name"] == "pc-ana"


def test_external_dns_ignores_authorized_servers(lab):
    lab.tune("external-dns", servers=["10.0.0.10/32", "1.1.1.1/32"])
    lab.flow("10.0.0.10", "8.8.8.8", 53, protocol=17, samples=50)  # the internal server
    lab.flow(EVIL, "1.1.1.1", 53, protocol=17, samples=50)
    lab.flow(EVIL, "10.0.0.11", 53, protocol=17, samples=50)
    lab.flow(EVIL, "9.9.9.9", 53, protocol=17, samples=1)  # a single packet
    lab.flow("8.8.4.4", EVIL, 53, protocol=17, samples=50, to_service=False)
    assert lab.run("external-dns") == []


def test_external_dns_exception(lab):
    lab.tune("external-dns", servers=["10.0.0.10/32"])
    lab.flow(EVIL, "8.8.8.8", 53, protocol=17, samples=5)
    lab.ignore(f"{EVIL}/32")  # every rule
    assert lab.run("external-dns") == []


def test_external_dns_waits_for_the_list(lab):
    lab.flow(EVIL, "8.8.8.8", 53, protocol=17, samples=5)
    assert lab.run("external-dns") == [] and lab.status("external-dns") == "needs-config"


# --- life of an alert ---


def test_alert_closes_and_reopens_without_duplicating(lab):
    probe(lab)
    (a,) = lab.run("vertical-scan")
    assert len(lab.run("vertical-scan", NOW + timedelta(minutes=5))) == 1
    seen = a.last_seen_at
    assert lab.run("vertical-scan", NOW + timedelta(minutes=50)) == []
    assert lab.db.get(Alert, a.id).ended_at == seen
    for n in range(30):
        lab.flow(EVIL, SERVER, 300 + n, ago=-50, syn=1000)
    assert [x.id for x in lab.run("vertical-scan", NOW + timedelta(minutes=55))] == [a.id]
    lab.tune("vertical-scan", enabled=False)
    assert lab.run("vertical-scan", NOW + timedelta(minutes=56)) == []


def test_security_alerts_reach_the_dashboard_and_ignore_the_link_detector(lab):
    from app.detection.anomaly import alert_findings, run_detection

    probe(lab)
    (a,) = lab.run("vertical-scan")
    run_detection(NOW)
    lab.db.expire_all()
    assert lab.db.get(Alert, a.id).ended_at is None
    (finding,) = alert_findings(lab.db)
    assert finding["title"] == f"Varredura de portas: {EVIL}" and finding["tab"] == "alerts"


def test_a_failing_rule_does_not_stop_the_others(lab, monkeypatch):
    from app.detection import security

    probe(lab)
    monkeypatch.setattr(security.RULES["horizontal-scan"], "detect", lambda c: 1 / 0)
    lab.db.commit()
    security.run_security(NOW)
    lab.db.expire_all()
    assert lab.status("horizontal-scan") == "error" and lab.db.query(Alert).count() == 1


def test_collector_tells_client_from_server(db):
    from app.flows.collector import FlowAggregator
    from app.flows.sflow import FlowSample

    agg = FlowAggregator()
    for src, dst in ((51000, 445), (445, 51000)):
        agg.add(FlowSample(agent_ip="a", sampling_rate=10, input_if=1, frame_length=100, src_ip=f"10.0.0.{src % 7}", dst_ip="10.0.0.9", protocol=6,
                           src_port=src, dst_port=dst), 60.0)
    rows = agg._flow_rows(NOW, agg.minutes[60].flows)
    assert [(r["service_port"], r["to_service"]) for r in rows] == [(445, True), (445, False)]
