import random
from datetime import datetime, timedelta

import pytest

from app.detection.baseline import limit_of, slot_of
from app.detection.evidence import fingerprint, hypothesis
from app.models import (
    Alert,
    CalendarException,
    DetectionSettings,
    FlowRecord,
    InterfaceBaseline,
    InterfaceTraffic,
    RollupState,
    SflowInterface,
    Switch,
)

WINDOW = timedelta(minutes=5)
# A Tuesday, 10:00 in São Paulo.
NOW = datetime(2026, 12, 15, 13, 0)
AGENTS = ("10.99.0.1", "10.99.0.2")
MBPS = 300


def settings(**kw):
    values = dict(deviations=5.0, mad_floor_pct=10.0, min_excess_mbps=20.0, min_excess_pps=5000)
    return DetectionSettings(**{**values, **kw})


def test_slot_uses_local_time():
    assert slot_of(NOW, "America/Sao_Paulo") == 1 * 24 + 10
    assert slot_of(datetime(2026, 12, 14, 1, 0), "America/Sao_Paulo") == 6 * 24 + 22  # still Sunday there


def test_limit_has_a_floor_when_the_mad_is_zero():
    def limit(median, mad, metric="in_bps", **kw):
        return limit_of(InterfaceBaseline(metric=metric, median=median, mad=mad), settings(**kw))

    assert limit(300e6, 0) == pytest.approx(450e6)  # 5 x 10% of the median
    assert limit(300e6, 50e6) == pytest.approx(300e6 + 5 * 1.4826 * 50e6)
    assert limit(0, 0) == 20e6  # an idle link still needs a real volume
    assert limit(0, 0, "in_pps") == 5000


def evidence(**kw):
    host = {"ip": "10.0.0.1", "name": None, "pct": 30}
    base = dict(samples=100, source_count=5, avg_packet=900, sources=[host], destinations=[host],
                services=[{"label": "HTTPS (TCP 443)", "pct": 40}], conversations=[{"src": "b", "dst": "a", "service": "x", "pct": 20}])
    return {**base, **kw}


def test_hypotheses():
    big = {"ip": "10.0.0.9", "name": "PACS", "pct": 95}
    assert "Sem amostras" in hypothesis({"samples": 0}, "in_bps")
    assert "sem um responsável" in hypothesis(evidence(), "in_bps")
    assert "PACS (10.0.0.9)" in hypothesis(evidence(sources=[big]), "in_bps")
    assert "DDoS" in hypothesis(evidence(destinations=[big], source_count=300, avg_packet=70), "in_pps")
    assert "DDoS" not in hypothesis(evidence(destinations=[big], source_count=300), "in_bps")
    talk = [{"src": "b", "dst": "a", "service": "SMB", "pct": 90}]
    assert "transferência" in hypothesis(evidence(sources=[big], conversations=talk), "in_bps")
    assert fingerprint(evidence()) is None and fingerprint(evidence(conversations=talk)) == ["a", "b", "SMB"]


# --- with a database ---


class Lab:
    """Two joined switches with weeks of history on the link between them."""

    def __init__(self, db, days=29, noise=0.1):
        self.db, self.rng, self.noise = db, random.Random(7), noise
        db.add_all([Switch(name=f"SW-{n}", ip_address=a, username="x", password="x") for n, a in enumerate(AGENTS)])
        self.links = [SflowInterface(agent_ip=a, if_index=49, name="Te1/0/1", role_auto="internal", speed_bps=10**9, last_counter_at=NOW) for a in AGENTS]
        db.add_all(self.links)
        db.add(DetectionSettings(id=1))
        db.flush()
        rows = []
        for n in range(1, days * 288 + 1):
            rows += self.rows(NOW - WINDOW * n, MBPS)
        db.bulk_insert_mappings(InterfaceTraffic, rows)
        db.add(RollupState(resolution=300, done_until=NOW))
        db.commit()
        self.clock = NOW

    def rows(self, bucket, mbps, seconds=300):
        out = []
        for link in self.links:
            size = int(mbps * 1e6 / 8 * seconds * self.rng.uniform(1 - self.noise, 1 + self.noise))
            out.append(dict(interface_id=link.id, resolution=300, bucket=bucket, counter_seconds=seconds, in_bytes=size, out_bytes=size // 10,
                            in_packets=size // 1000, out_packets=size // 10000))
        return out

    def run(self, windows, mbps, talk=("10.1.0.5", "10.2.0.9")):
        from app.detection.anomaly import run_detection

        for _ in range(windows):
            if mbps is not None:
                self.db.bulk_insert_mappings(InterfaceTraffic, self.rows(self.clock, mbps))
                for link in self.links:
                    self.db.add(FlowRecord(bucket=self.clock, agent_ip=link.agent_ip, src_ip=talk[0], dst_ip=talk[1], protocol=6, service_port=445,
                                           input_if=49, output_if=1, bytes=int(mbps * 1e6 / 8 * 300), packets=1000, samples=100, sampling_rate=10))
            self.clock += WINDOW
            self.db.query(RollupState).update({"done_until": self.clock})
            self.db.commit()
            run_detection(self.clock)
        self.db.expire_all()
        return self.db.query(Alert).order_by(Alert.id).all()


def test_sustained_spike_is_one_alert_that_closes(db):
    lab = Lab(db)
    assert lab.run(6, MBPS) == []
    assert lab.run(2, 900) == []  # not long enough yet
    (alert,) = lab.run(4, 900)
    assert len(alert.links) == 2  # both ends of the link, one incident
    link = alert.links[0]
    assert (alert.severity, alert.ended_at, link.metric) == ("critical", None, "in_bps")
    assert alert.started_at == NOW + 6 * WINDOW
    assert abs(link.expected / 1e6 - MBPS) < 20 and 800e6 < link.current < 1000e6
    assert alert.evidence["sources"][0]["ip"] == "10.1.0.5" and alert.evidence["destinations"][0]["ip"] == "10.2.0.9"
    assert "10.1.0.5" in alert.hypothesis and "SMB" in alert.hypothesis

    from app.detection.anomaly import alert_findings

    (finding,) = alert_findings(db)
    assert finding["severity"] == "critical" and "Te1/0/1 de SW-0" in finding["title"]
    (alert,) = lab.run(2, MBPS)
    assert alert.ended_at is None
    (alert,) = lab.run(4, MBPS)
    assert alert.ended_at == NOW + 12 * WINDOW and all(k.ended_at for k in alert.links)
    assert alert_findings(db) == []


def test_normal_variation_and_short_bursts_do_not_alert(db):
    lab = Lab(db, noise=0.25)
    assert lab.run(12, MBPS) == []
    for _ in range(3):
        assert lab.run(2, 900) == [] and lab.run(1, MBPS) == []


def test_flat_history_does_not_alert_on_small_changes(db):
    lab = Lab(db, noise=0)
    assert lab.run(6, MBPS * 1.4) == []
    assert len(lab.run(3, MBPS * 1.7)) == 1


def test_no_alerts_while_learning(db):
    lab = Lab(db, days=20)
    assert lab.run(6, 900) == []


def test_different_traffic_is_a_different_alert(db):
    lab = Lab(db)
    second = lab.links.pop()
    lab.run(3, 900)
    lab.links = [second]
    assert len(lab.run(3, 900, talk=("10.1.0.6", "10.2.0.7"))) == 2


def test_alert_closes_when_the_interface_goes_silent(db):
    lab = Lab(db)
    lab.run(3, 900)
    (alert,) = lab.run(11, None)
    assert alert.ended_at is None
    (alert,) = lab.run(2, None)
    assert alert.ended_at == NOW + 3 * WINDOW


def test_maintenance_holds_alerts_of_its_switch(db):
    lab = Lab(db)
    switch = db.query(Switch).filter(Switch.ip_address == AGENTS[0]).one()
    db.add(CalendarException(kind="maintenance", name="troca", starts_at=NOW, ends_at=NOW + timedelta(hours=1), switch_id=switch.id))
    db.commit()
    (alert,) = lab.run(4, 900)
    assert [k.interface.agent_ip for k in alert.links] == [AGENTS[1]]


def median(db, link, moment):
    from app.detection.baseline import refresh_baselines

    db.query(DetectionSettings).update({"baseline_at": None})
    db.commit()
    refresh_baselines(db, NOW)
    row = db.get(InterfaceBaseline, (link.id, "in_bps", slot_of(moment, "America/Sao_Paulo")))
    return (round(row.median / 1e6), row.days) if row else None


def test_holidays_and_confirmed_anomalies_are_not_learned(db):
    lab = Lab(db, noise=0)
    link = lab.links[0]
    hour = NOW - timedelta(days=7)
    # Three of the four Tuesdays at 10:00 had triple traffic.
    weeks = [NOW - timedelta(days=7 * n) for n in (1, 2, 3)]
    for start in weeks:
        db.query(InterfaceTraffic).filter(InterfaceTraffic.bucket >= start, InterfaceTraffic.bucket < start + timedelta(hours=1)).update(
            {"in_bytes": InterfaceTraffic.in_bytes * 3}
        )
    assert median(db, link, hour) == (900, 4)
    db.add(CalendarException(kind="holiday", name="feriado", starts_at=weeks[0], ends_at=weeks[0] + timedelta(hours=1)))
    from app.models import AlertLink

    for start in weeks[1:]:
        end = start + timedelta(hours=1)
        db.add(Alert(severity="warning", started_at=start, ended_at=end, verdict="anomaly", links=[
            AlertLink(interface_id=link.id, metric="in_bps", current=1, expected=1, peak=1, started_at=start, last_exceeded_at=end, last_data_at=end, ended_at=end)
        ]))
    assert median(db, link, hour) == (300, 1)
    db.query(Alert).update({"verdict": "expected"})
    assert median(db, link, hour) == (900, 3)


def test_expected_band_only_after_learning(db, monkeypatch):
    from app.detection import baseline

    lab = Lab(db)
    link = lab.links[0]
    median(db, link, NOW)
    db.refresh(link)
    t = int((NOW - datetime(1970, 1, 1)).total_seconds())

    class Clock(datetime):
        @classmethod
        def utcnow(cls):
            return NOW

    monkeypatch.setattr(baseline, "datetime", Clock)
    (band,) = baseline.expected_series(db, link, "in_bps", [t], 4 * 3600)
    assert abs(band["expected"] - MBPS) < 10 and band["limit"] > MBPS * 1.4
    link.data_since = NOW - timedelta(days=5)
    assert baseline.expected_series(db, link, "in_bps", [t], 3600) == [None]
