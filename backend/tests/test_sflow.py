
from app.flows.collector import Directory, FlowAggregator
from app.flows.replay import counter_sample, datagram, flow_sample, header_record, read_pcap, record, synthetic, tcp_frame, xdr
from app.flows.sflow import CounterSample, parse_datagram
from app.flows.tracking import SequenceTracker, counter_delta

NOW = 1_800_000_000.0
AGENT = "192.0.2.9"


def aggregator(*agents, internal=()):
    agg = FlowAggregator()
    agg.directory = Directory(switch_by_ip={a: n for n, a in enumerate(agents or (AGENT,), 1)}, internal=set(internal))
    return agg


def frame(**kw):
    return tcp_frame("10.10.1.20", "10.0.0.10", 51000, 443, **kw)


# --- decoder ---


def test_decodes_ethernet_header_with_vlan_ports_and_flags():
    (s,) = parse_datagram(datagram(flow_sample([header_record(frame(vlan=30, flags=0x02), 1514)]))).flows
    assert (s.agent_ip, s.sampling_rate, s.source_if, s.input_if, s.output_if, s.frame_length) == (AGENT, 1024, 12, 12, 24, 1514)
    assert (s.src_mac, s.dst_mac, s.vlan) == ("aabbccddeeff", "001122334455", 30)
    assert (s.src_ip, s.dst_ip, s.protocol, s.src_port, s.dst_port, s.tcp_flags) == ("10.10.1.20", "10.0.0.10", 6, 51000, 443, 2)


def test_expanded_sample_sampled_ipv4_and_extended_switch_records():
    ipv4 = xdr(800, 17) + bytes([10, 1, 1, 1]) + bytes([10, 2, 2, 2]) + xdr(5353, 53, 0, 0)
    (s,) = parse_datagram(datagram(flow_sample([record(3, ipv4), record(1001, xdr(40, 0, 40, 0))], rate=2048, expanded=True))).flows
    assert (s.src_ip, s.dst_ip, s.protocol, s.dst_port, s.vlan, s.frame_length) == ("10.1.1.1", "10.2.2.2", 17, 53, 40, 800)
    assert (s.source_if, s.input_if, s.output_if) == (12, 12, 24)


def test_decodes_plain_and_expanded_counters_with_port_name():
    big = 5 * 2**32
    for expanded in (False, True):
        (c,) = parse_datagram(datagram(counter_sample(7, big, 20, 3, 4, name="Gi1/0/7", expanded=expanded))).counters
        assert (c.if_index, c.name, c.speed_bps, c.oper_up) == (7, "Gi1/0/7", 10**9, True)
        assert (c.in_octets, c.out_octets, c.in_packets, c.out_packets) == (big, 20, (3, 0, 0), (4, 0, 0))


def test_unknown_records_are_skipped():
    d = parse_datagram(datagram(flow_sample([record(9999, b"\1\2\3\4"), header_record(frame(), 100)])))
    assert len(d.flows) == 1 and d.flows[0].dst_port == 443


def test_rejects_truncated_and_other_versions():
    good = datagram(flow_sample([header_record(frame(), 100)]))
    for bad in (good[:-9], xdr(4) + good[4:]):
        try:
            parse_datagram(bad)
            assert False
        except ValueError:
            pass


# --- counters and sequence ---


def reading(octets, packets=1000, speed=10**9):
    return CounterSample(1, speed_bps=speed, in_octets=octets, out_octets=octets, in_packets=(packets, None, 0), out_packets=(packets, 0, 0))


def test_counter_delta():
    d = counter_delta(reading(1000, 10), reading(4000, 30), 30)
    assert (d.in_bytes, d.out_bytes, d.in_packets) == (3000, 3000, 20)


def test_counter_wrap_is_followed_but_cleared_counters_are_not():
    top = 2**32 - 1000
    assert counter_delta(reading(top, 10), reading(2000, 20), 30).in_bytes == 3000
    assert counter_delta(reading(top, 5000), reading(2000, 20), 30) is None
    assert counter_delta(reading(2**40, 10), reading(2000, 20), 30) is None


def test_impossible_rate_is_discarded():
    assert counter_delta(reading(0), reading(10**11, 2000), 30) is None


def test_sequence_loss_reorder_and_restart():
    t = SequenceTracker()
    assert [t.update(n) for n in (10, 11, 15, 13, 16, 16)] == [0, 0, 3, -1, 0, 0]
    assert t.update(5_000_000) == 0 and t.update(1) == 0 and t.update(2) == 0
    w = SequenceTracker()
    w.update(2**32 - 1)
    assert w.update(1) == 1


# --- aggregation ---


def test_aggregates_by_minute_and_scales_by_sampling_rate():
    agg = aggregator()
    s = flow_sample([header_record(frame(flags=0x02), 1000)], rate=100)
    agg.receive(datagram(s, s), AGENT, NOW)
    (minute,) = agg.minutes.values()
    ((key, totals),) = minute.flows.items()
    assert key[4] == 443  # service port is the lower one
    assert totals == [200_000, 200, 2, 100, 2, 200, 1]
    assert minute.interfaces[(AGENT, 12)].traffic["est_in_bytes"] == 200_000


def test_unauthorized_exporter_is_listed_but_its_data_ignored():
    agg = aggregator()
    agg.receive(datagram(flow_sample([header_record(frame(), 100)]), agent="203.0.113.5"), "203.0.113.5", NOW)
    (minute,) = agg.minutes.values()
    assert not minute.flows and minute.exporters["203.0.113.5"].datagrams == 1
    agg.directory.authorized["203.0.113.5"] = True
    agg.receive(datagram(flow_sample([header_record(frame(), 100)]), agent="203.0.113.5"), "203.0.113.5", NOW)
    assert len(minute.flows) == 1


def test_counters_become_rates_and_survive_restart_and_late_datagrams():
    agg = aggregator()

    def send(seq, uptime, octets, packets):
        agg.receive(datagram(counter_sample(1, octets, octets, packets, packets), sequence=seq, uptime_ms=uptime), AGENT, NOW)

    send(1, 1_000_000, 1_000_000, 100)
    send(2, 1_020_000, 3_000_000, 200)
    send(4, 1_060_000, 9_000_000, 400)
    send(3, 1_040_000, 6_000_000, 300)  # late: already covered
    t = agg.minutes[int(NOW)].interfaces[(AGENT, 1)].traffic
    assert (t["in_bytes"], t["counter_seconds"]) == (8_000_000, 60)
    stats = agg.minutes[int(NOW)].exporters[AGENT]
    assert (stats.lost, stats.restarts) == (0, 0)
    send(1, 5_000, 500, 1)  # rebooted
    send(2, 25_000, 1_500, 5)
    assert (t["in_bytes"], stats.restarts, stats.lost) == (8_001_000, 1, 0)


def counted(agg):
    return [(k[0], k[8], k[10], k[11]) for m in agg.minutes.values() for k in m.flows]


def test_packet_crossing_two_switches_is_counted_once():
    agg = aggregator("10.0.0.1", "10.0.0.2", internal=[("10.0.0.2", 49)])
    rec = [header_record(frame(), 100)]
    agg.receive(datagram(flow_sample(rec, source=1, in_if=1, out_if=49), agent="10.0.0.1"), "", NOW)
    agg.receive(datagram(flow_sample(rec, source=49, in_if=49, out_if=1), agent="10.0.0.2"), "", NOW)
    assert counted(agg) == [("10.0.0.1", 1, True, True), ("10.0.0.2", 49, False, True)]


def test_egress_sample_counts_only_when_the_way_in_is_not_sampled():
    rec = [header_record(frame(), 100)]
    egress = datagram(flow_sample(rec, source=2, in_if=1, out_if=2))
    alone = aggregator()
    alone.receive(egress, AGENT, NOW)
    assert counted(alone) == [(AGENT, 1, True, True)]
    both = aggregator()
    both.receive(datagram(flow_sample(rec, source=1, in_if=1, out_if=2)), AGENT, NOW)
    both.receive(egress, AGENT, NOW)
    assert counted(both) == [(AGENT, 1, True, True), (AGENT, 1, False, False)]


def test_synthetic_estimate_matches_counters():
    agg = aggregator("10.99.0.1", "10.99.0.2", internal=[("10.99.0.1", 49), ("10.99.0.2", 49)])
    for second, datagrams in synthetic("10.99.0.1", 121, 256, 50):
        for d in datagrams:
            agg.receive(d, "", NOW + second)
    est = sum(m.interfaces[("10.99.0.1", 49)].traffic["est_in_bytes"] for m in agg.minutes.values())
    real = sum(m.interfaces[("10.99.0.1", 49)].traffic["in_bytes"] for m in agg.minutes.values())
    assert real == 120 * 6250 * 1000 * 2 and abs(est - real) / real < 0.05
    network = sum(t[0] for m in agg.minutes.values() for k, t in m.flows.items() if k[10])
    assert abs(network - real * 1.5) / real < 0.08  # both directions, once each


def test_reads_pcap():
    import struct

    payload = datagram(flow_sample([header_record(frame(), 100)]))
    udp = struct.pack(">HHHH", 1000, 6343, 8 + len(payload), 0) + payload
    ip = bytes([0x45, 0]) + struct.pack(">H", 20 + len(udp)) + bytes([0, 0, 0, 0, 64, 17, 0, 0, 10, 0, 0, 1, 10, 0, 0, 2])
    packet = b"\0" * 12 + b"\x08\x00" + ip + udp
    pcap = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1) + struct.pack("<IIII", 5, 500000, len(packet), len(packet)) + packet
    assert list(read_pcap(pcap)) == [(5.5, payload)]


def test_estimate_is_compared_with_the_sampling_margin():
    from app.flows.monitoring import compare

    assert compare(1000, 1040, 1_000_000)["result"] == "ok"
    assert compare(1000, 500, 10_000)["result"] == "off"
    assert compare(1000, 500, 10)["result"] == "few-samples"
    assert compare(0, 500, 1000)["result"] == "no-counters"


def test_comparison_covers_only_the_time_between_two_readings():
    agg = aggregator()
    flow = flow_sample([header_record(frame(), 1000)], rate=100, source=1, in_if=1)

    def send(seq, uptime, *samples):
        agg.receive(datagram(*samples, sequence=seq, uptime_ms=uptime), AGENT, NOW)

    send(1, 1_000_000, flow, flow, flow)  # before the first reading
    send(2, 1_010_000, counter_sample(1, 0, 0))
    send(3, 1_050_000, flow)
    send(4, 1_100_000, counter_sample(1, 100_000, 0, 100))
    send(5, 1_110_000, flow)  # its reading has not come yet
    t = agg.minutes[int(NOW)].interfaces[(AGENT, 1)].traffic
    assert (t["in_bytes"], t["check_bytes"], t["check_samples"], t["counter_seconds"]) == (100_000, 100_000, 1, 90)
    assert t["est_in_bytes"] == 500_000
