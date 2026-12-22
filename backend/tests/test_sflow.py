import struct

from app.flows.collector import FlowAggregator
from app.flows.sflow import parse_datagram


def xdr(*values):
    return b"".join(struct.pack(">I", v) for v in values)


def opaque(data: bytes) -> bytes:
    return xdr(len(data)) + data + b"\0" * (-len(data) % 4)


def frame(vlan=None, proto=6, sport=51000, dport=443):
    eth = bytes.fromhex("001122334455") + bytes.fromhex("aabbccddeeff")
    if vlan:
        eth += struct.pack(">HH", 0x8100, vlan)
    eth += struct.pack(">H", 0x0800)
    ip = bytes([0x45, 0, 0, 40, 0, 0, 0x40, 0, 64, proto, 0, 0]) + bytes([10, 10, 1, 20]) + bytes([10, 0, 0, 10])
    return eth + ip + struct.pack(">HH", sport, dport) + b"\0" * 16


def record(fmt, body):
    return xdr(fmt) + opaque(body)


def flow_sample(records, rate=1024, expanded=False):
    if expanded:
        head = xdr(7, 0, 3, rate, 100000, 0, 0, 12, 0, 24)
        tag = 3
    else:
        head = xdr(7, 3, rate, 100000, 0, 12, 24)
        tag = 1
    body = head + xdr(len(records)) + b"".join(records)
    return xdr(tag) + opaque(body)


def datagram(*samples, agent=(192, 0, 2, 9)):
    return xdr(5, 1) + bytes(agent) + xdr(0, 1, 1000, len(samples)) + b"".join(samples)


def test_decodes_ethernet_header_with_vlan_and_ports():
    pkt = frame(vlan=30)
    sample = flow_sample([record(1, xdr(1, 1514, 4) + opaque(pkt))])
    (s,) = parse_datagram(datagram(sample))
    assert (s.agent_ip, s.sampling_rate, s.input_if, s.frame_length) == ("192.0.2.9", 1024, 12, 1514)
    assert (s.src_mac, s.dst_mac, s.vlan) == ("aabbccddeeff", "001122334455", 30)
    assert (s.src_ip, s.dst_ip, s.protocol, s.src_port, s.dst_port) == ("10.10.1.20", "10.0.0.10", 6, 51000, 443)


def test_expanded_sample_sampled_ipv4_and_extended_switch_records():
    ipv4 = xdr(800, 17) + bytes([10, 1, 1, 1]) + bytes([10, 2, 2, 2]) + xdr(5353, 53, 0, 0)
    sample = flow_sample([record(3, ipv4), record(1001, xdr(40, 0, 40, 0))], rate=2048, expanded=True)
    (s,) = parse_datagram(datagram(sample))
    assert (s.src_ip, s.dst_ip, s.protocol, s.dst_port, s.vlan, s.frame_length, s.input_if) == ("10.1.1.1", "10.2.2.2", 17, 53, 40, 800, 12)


def test_skips_counter_samples_and_unknown_records():
    counter = xdr(2) + opaque(xdr(1, 2, 3))
    unknown = record(9999, b"\1\2\3\4")
    sample = flow_sample([unknown, record(1, xdr(1, 100, 0) + opaque(frame()))])
    samples = parse_datagram(datagram(counter, sample))
    assert len(samples) == 1 and samples[0].dst_port == 443


def test_rejects_truncated_and_other_versions():
    good = datagram(flow_sample([record(1, xdr(1, 100, 0) + opaque(frame()))]))
    for bad in (good[:-9], xdr(4) + good[4:]):
        try:
            parse_datagram(bad)
            assert False
        except ValueError:
            pass


def test_aggregates_by_minute_and_scales_by_sampling_rate():
    agg = FlowAggregator()
    sample = flow_sample([record(1, xdr(1, 1000, 0) + opaque(frame()))], rate=100)
    data = datagram(sample, sample)
    agg.receive(data, "192.0.2.9")
    (minute,) = agg.minutes.values()
    ((key, totals),) = minute.items()
    assert key[4] == 443  # service port is the lower one
    assert totals == [200_000, 200, 2, 100]
