"""Who was behind the traffic of a link, and what it looks like."""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

from app.flows.inventory import NetworkNames
from app.flows.names import AppNames, host_names
from app.models import FlowRecord, SflowInterface

TOP = 5
DOMINANT = 0.6
MANY_SOURCES = 50
SMALL_PACKET = 200
# A conversation this large identifies the traffic across links.
FINGERPRINT_SHARE = 0.3


def _pct(part: float, total: float) -> float:
    return round(100 * part / total, 1) if total else 0.0


def collect(db: Session, interface: SflowInterface, metric: str, since: datetime, until: datetime) -> dict[str, Any]:
    from app.analytics.flows import locate

    side = FlowRecord.input_if if metric.startswith("in") else FlowRecord.output_if
    q = db.query(FlowRecord).filter(
        FlowRecord.agent_ip == interface.agent_ip,
        side == interface.if_index,
        FlowRecord.counted_switch.is_(True),
        FlowRecord.bucket >= since,
        FlowRecord.bucket < until,
    )
    size, packets = func.sum(FlowRecord.bytes), func.sum(FlowRecord.packets)
    weight = size if metric.endswith("bps") else packets
    total_bytes, total_packets, samples, sources = q.with_entities(
        size, packets, func.sum(FlowRecord.samples), func.count(distinct(FlowRecord.src_ip))
    ).one()
    if not samples:
        return {"samples": 0}
    total = float(total_bytes if weight is size else total_packets)
    networks, apps = NetworkNames(db), AppNames(db)
    by_mac, by_ip = locate(db)

    known: dict[str, str] = {}

    def host(ip: str, mac: Optional[str]) -> dict[str, Any]:
        place = by_ip.get(ip) or by_mac.get(mac or "")
        if place and place["uplink"]:
            place = None
        network = networks.find(ip)
        return {
            "ip": ip,
            "name": known.get(ip) or (place or {}).get("device"),
            "place": f"{place['switch_name']} {place['port']}" if place else network["name"] if network and not network["host"] else None,
        }

    def ranked(column, mac):
        rows = q.with_entities(column, func.max(mac), weight).group_by(column).order_by(weight.desc()).limit(TOP)
        rows = rows.all()
        known.update(host_names(db, [ip for ip, _, _ in rows]))
        return [{**host(ip, m), "pct": _pct(float(w), total)} for ip, m, w in rows if ip != "outros"]

    ports = q.with_entities(FlowRecord.protocol, FlowRecord.service_port, weight).group_by(FlowRecord.protocol, FlowRecord.service_port)
    talks = q.with_entities(FlowRecord.src_ip, FlowRecord.dst_ip, FlowRecord.protocol, FlowRecord.service_port, weight).group_by(
        FlowRecord.src_ip, FlowRecord.dst_ip, FlowRecord.protocol, FlowRecord.service_port
    )
    return {
        "samples": int(samples),
        "source_count": int(sources),
        "avg_packet": round(float(total_bytes) / float(total_packets)) if total_packets else None,
        "sources": ranked(FlowRecord.src_ip, FlowRecord.src_mac),
        "destinations": ranked(FlowRecord.dst_ip, FlowRecord.dst_mac),
        "services": [
            {"label": apps.label(p, port), "pct": _pct(float(w), total)} for p, port, w in ports.order_by(weight.desc()).limit(TOP)
        ],
        "conversations": [
            {"src": a, "dst": b, "service": apps.label(p, port), "pct": _pct(float(w), total)}
            for a, b, p, port, w in talks.order_by(weight.desc()).limit(TOP)
            if a != "outros"
        ],
    }


def fingerprint(evidence: dict[str, Any]) -> Optional[list[str]]:
    top = next(iter(evidence.get("conversations", [])), None)
    if not top or top["pct"] < 100 * FINGERPRINT_SHARE:
        return None
    return [*sorted((top["src"], top["dst"])), top["service"]]


def _label(host: dict[str, Any]) -> str:
    return f"{host['name']} ({host['ip']})" if host.get("name") else host["ip"]


def hypothesis(e: dict[str, Any], metric: str) -> str:
    """A likely reading of the evidence, worded as something to verify."""
    if not e.get("samples"):
        return "Sem amostras de sFlow neste link para apontar os responsáveis. Ative a amostragem nele."
    source, target, talk = (next(iter(e[k]), None) for k in ("sources", "destinations", "conversations"))
    service = e["services"][0]
    small = e["avg_packet"] is not None and e["avg_packet"] < SMALL_PACKET
    if small and target and target["pct"] >= 100 * DOMINANT and e["source_count"] >= MANY_SOURCES:
        return f"Possível DDoS contra {_label(target)}: {e['source_count']} origens com pacotes pequenos."
    if talk and talk["pct"] >= 100 * DOMINANT and source and target:
        return f"Provável transferência grande de {_label(source)} para {_label(target)} em {talk['service']}. Pode ser backup ou cópia de arquivos."
    if source and source["pct"] >= 100 * DOMINANT:
        return f"Um host concentra o envio: {_label(source)}, {round(source['pct'])}% do tráfego do link."
    if target and target["pct"] >= 100 * DOMINANT:
        return f"Muitas origens enviando para {_label(target)}, {round(target['pct'])}% do tráfego do link."
    if metric.endswith("pps") and small:
        return "Muitos pacotes pequenos. Verifique loop, varredura ou equipamento com defeito."
    if service["pct"] >= 100 * DOMINANT:
        return f"Aumento espalhado por vários hosts, quase todo em {service['label']}."
    return "Aumento espalhado por vários hosts e serviços, sem um responsável único."
