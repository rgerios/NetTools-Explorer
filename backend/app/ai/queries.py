"""What the AI may look up. Only reads, and only what is listed here.

The texts written by equipment and people come out as Free, or are left out:
port descriptions, serial numbers, versions and configurations never go."""

from datetime import datetime, timedelta
from typing import Any, Callable, NamedTuple, Optional

from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.ai.masking import Free
from app.ai.providers import Tool
from app.analytics.environment import build_environment_overview
from app.analytics.flows import Scope, build_flow_overview
from app.capacity.links import links_usage
from app.detection.anomaly import alert_out
from app.flows.exporters import switches_by_agent
from app.models import Alert, InterfaceTraffic, MacEntry, SflowInterface, StpVlanInstance, Switch, SwitchConfigSnapshot, SwitchPort, SyslogMessage, Vlan, WifiAp, WifiClient, WifiController
from app.wifi.health import get_settings as wifi_settings
from app.wifi.health import is_fresh, problems

MAX_FINDINGS = 30


class QueryError(Exception):
    """Told to the AI, so it can correct what it asked for."""


class _Hours(BaseModel):
    horas: int = Field(default=24, ge=1, le=720, description="Período, em horas até agora")


class _HoursSwitch(_Hours):
    switch: Optional[str] = Field(default=None, max_length=200, description="Nome do switch, como apareceu nos dados ou na pergunta. Vazio = todos")


class _Syslog(_HoursSwitch):
    texto: Optional[str] = Field(default=None, max_length=200, description="Só mensagens com este texto")
    severidade_maxima: int = Field(default=7, ge=0, le=7, description="0 emergência, 3 erro, 4 aviso, 7 tudo. 3 traz de emergência a erro")
    limite: int = Field(default=40, ge=1, le=80, description="Quantas mensagens trazer, das mais novas")


class _Days(BaseModel):
    dias: int = Field(default=7, ge=1, le=90, description="Período, em dias até hoje")


class _Alerts(_Days):
    so_abertos: bool = Field(default=False, description="Só os que ainda não terminaram")


class _Switch(BaseModel):
    switch: str = Field(max_length=200, description="Nome do switch, como apareceu nos dados ou na pergunta")


class _Wifi(BaseModel):
    ap: Optional[str] = Field(default=None, max_length=200, description="Nome do AP, como apareceu nos dados ou na pergunta. Vazio = todos")


def _mbps(value: Optional[float]) -> Optional[float]:
    return round(value / 1e6, 2) if value is not None else None


def _gb(value: float) -> float:
    return round(value / 1e9, 3)


def _find_switch(db: Session, text: Optional[str]) -> Optional[Switch]:
    if not text:
        return None
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    found = db.query(Switch).filter(or_(Switch.name.ilike(like), Switch.hostname.ilike(like), Switch.ip_address == text)).order_by(Switch.name).all()
    exact = [s for s in found if text.lower() in (s.name.lower(), (s.hostname or "").lower(), s.ip_address)]
    if len(exact or found) == 1:
        return (exact or found)[0]
    if not found:
        raise QueryError("Nenhum switch com esse nome. Use resumo_da_rede para ver os nomes.")
    raise QueryError("Mais de um switch com esse nome: " + ", ".join(s.name for s in found[:10]))


def _summary(db: Session, p: _Hours) -> dict:
    o = build_environment_overview(db, hours=p.horas)
    return {
        "nota_da_rede": o["score"], "totais": o["totals"], "medias": o["current"], "medias_do_periodo_anterior": o["previous"],
        "switches": [
            {k: s[k] for k in ("name", "site_name", "status", "score", "availability_pct", "latency_ms", "latency_p95_ms", "packet_loss_pct", "cpu_pct", "ports_up", "ports_total", "critical_events", "is_core", "isolates")}
            | {"syslog_events": sum(s["events"])}
            for s in o["switches"]
        ],
        "problemas": [{"gravidade": f["severity"], "titulo": f["title"], "detalhe": f["detail"], "acao": f["action"], "switch": f["switch_name"]} for f in o["findings"][:MAX_FINDINGS]],
        "problemas_total": len(o["findings"]),
        "switches_sem_syslog": [s["switch_name"] for s in o["silent_switches"]],
    }


def _syslog(db: Session, p: _Syslog) -> dict:
    m, sw = SyslogMessage, _find_switch(db, p.switch)
    where = [m.received_at >= datetime.utcnow() - timedelta(hours=p.horas), m.severity <= p.severidade_maxima]
    if sw:
        where.append(m.switch_id == sw.id)
    if p.texto:
        where.append(or_(m.message.icontains(p.texto, autoescape=True), m.mnemonic.icontains(p.texto, autoescape=True)))
    names, count = dict(db.query(Switch.id, Switch.name)), func.count(m.id)

    def top(column, limit: int = 15) -> list:
        return db.query(column, count).filter(*where).group_by(column).order_by(count.desc()).limit(limit).all()

    rows = db.query(m.switch_id, m.severity_label, m.mnemonic, m.message, m.received_at).filter(*where).order_by(m.received_at.desc()).limit(p.limite).all()
    return {
        "total": db.query(count).filter(*where).scalar(),
        "por_switch": [{"switch": names.get(sid, "origem não cadastrada"), "mensagens": n} for sid, n in top(m.switch_id)],
        "por_gravidade": [{"gravidade": Free(label), "mensagens": n} for label, n in top(m.severity_label)],
        "por_tipo": [{"tipo": Free(kind) if kind else None, "mensagens": n} for kind, n in top(m.mnemonic)],
        "mais_novas_utc": [{"quando": f"{at:%Y-%m-%d %H:%M:%S}", "switch": names.get(sid, "origem não cadastrada"), "gravidade": Free(label), "tipo": Free(kind or ""), "mensagem": Free(text[:500])} for sid, label, kind, text, at in rows],
    }


def _port_errors(db: Session, p: _HoursSwitch) -> dict:
    t, i, sw = InterfaceTraffic, SflowInterface, _find_switch(db, p.switch)
    now = datetime.utcnow()
    names = {ip: s.name for ip, s in switches_by_agent(db).items()}
    bad = func.sum(t.errors) + func.sum(t.discards)
    # Short periods come from the minutes; the hourly rows only have closed hours.
    q = db.query(i.agent_ip, i.name, i.if_index, func.sum(t.errors), func.sum(t.discards), func.sum(t.in_packets + t.out_packets)).join(i, i.id == t.interface_id)
    period = (t.resolution == (60 if p.horas <= 24 else 3600), t.bucket >= now - timedelta(hours=p.horas))
    q = q.filter(*period)
    if sw:
        q = q.filter(i.agent_ip.in_([ip for ip, s in switches_by_agent(db).items() if s.id == sw.id]))
    rows = q.group_by(i.id).having(bad > 0).order_by(bad.desc()).limit(25).all()
    ports = db.query(Switch.name, SwitchPort.name, SwitchPort.speed, SwitchPort.duplex, SwitchPort.status).join(Switch, Switch.id == SwitchPort.switch_id)
    if sw:
        ports = ports.filter(Switch.id == sw.id)
    off = ports.filter(SwitchPort.status == "err-disabled").order_by(Switch.name).limit(50).all()
    half = ports.filter(SwitchPort.status == "up", SwitchPort.duplex.ilike("%half%")).order_by(Switch.name).limit(50).all()
    measured = db.query(func.count(func.distinct(i.agent_ip))).join(t, t.interface_id == i.id).filter(*period).scalar()
    return {
        "contadores_de_erro": [
            {"switch": names.get(ip, ip), "porta": name or f"Interface {index}", "erros": int(e or 0), "descartes": int(d or 0), "pacotes": int(n or 0)}
            for ip, name, index, e, d, n in rows
        ],
        "switches_com_contadores": measured,
        "observacao": "Contadores só existem para switches que enviam sFlow.",
        "desligadas_por_protecao": [{"switch": s, "porta": name} for s, name, *_ in off],
        "em_half_duplex": [{"switch": s, "porta": name, "velocidade": speed} for s, name, speed, *_ in half],
    }


def _links(db: Session, p: _Days) -> dict:
    usage = links_usage(db, p.dias)
    out = []
    for k in usage["links"]:
        side, capacity = k["sides"][k["worst"]], k["capacity_bps"] or k["speed_bps"]
        out.append({
            "switch": k["switch_name"], "porta": k["name"], "papel": k["role"], "capacidade_mbps": _mbps(capacity), "lado": k["worst"],
            "media_mbps": _mbps(side["avg_bps"]), "p95_mbps": _mbps(side["p95_bps"]), "pico_mbps": _mbps(side["peak_bps"]),
            "p95_pct_da_capacidade": round(100 * side["p95_bps"] / capacity, 1) if capacity else None,
            "tempo_acima_do_limite_pct": round(side["above_pct"], 2), "situacao": k["state"],
            "projecao": {"situacao": k["projection"]["status"], "data": str(k["projection"].get("date") or "")},
        })
    out.sort(key=lambda r: -(r["p95_pct_da_capacidade"] or 0))
    return {"limite_pct": usage["limit_pct"], "links": out[:25], "links_total": len(out)}


def _traffic(db: Session, p: _HoursSwitch) -> dict:
    sw = _find_switch(db, p.switch)
    f = build_flow_overview(db, hours=p.horas, scope=Scope(switch_id=sw.id if sw else None))

    def host(h: dict) -> dict:
        place = h["location"] or {}
        return {"ip": h["ip"], "nome": h["name"], "gb": _gb(h["bytes"]), "gb_no_periodo_anterior": _gb(h["previous"]), "switch": place.get("switch_name"), "porta": place.get("port")}

    return {
        "observacao": "Volumes estimados por amostragem sFlow.",
        "total_gb": _gb(f["totals"]["bytes"]), "total_gb_no_periodo_anterior": _gb(f["totals"]["previous_bytes"]),
        "aplicacoes": [{"aplicacao": s["label"], "gb": _gb(s["bytes"]), "gb_no_periodo_anterior": _gb(s["previous"])} for s in f["services"]],
        "quem_mais_envia": [host(h) for h in f["top_sources"]],
        "quem_mais_recebe": [host(h) for h in f["top_destinations"]],
        "conversas": [{"a": c["a"], "nome_a": c["a_name"], "b": c["b"], "nome_b": c["b_name"], "aplicacao": c["service"], "gb": _gb(c["bytes"])} for c in f["conversations"]],
        "vlans": [{"vlan": v["vlan"], "gb": _gb(v["bytes"])} for v in f["vlans"]],
    }


def _alerts(db: Session, p: _Alerts) -> dict:
    q = db.query(Alert).filter(or_(Alert.ended_at.is_(None), Alert.started_at >= datetime.utcnow() - timedelta(days=p.dias)))
    if p.so_abertos:
        q = q.filter(Alert.ended_at.is_(None))
    switches = switches_by_agent(db)
    out = []
    for a in (alert_out(row, switches) for row in q.order_by(Alert.started_at.desc()).limit(30)):
        out.append({
            "tipo": a["title"] or "Tráfego acima do normal", "gravidade": a["severity"], "inicio_utc": f"{a['started_at']:%Y-%m-%d %H:%M}",
            "fim_utc": f"{a['ended_at']:%Y-%m-%d %H:%M}" if a["ended_at"] else None, "ip": a["subject"], "nome": a["subject_name"], "hipotese": a["hypothesis"],
            "marcado_como": a["verdict"],
            "links": [{"switch": k["switch_name"], "porta": k["name"], "medida": k["metric_label"], "pico": k["peak"], "esperado": k["expected"]} for k in a["links"][:5]],
        })
    return {"total": q.count(), "alertas": out}


def _switch_detail(db: Session, p: _Switch) -> dict:
    sw = _find_switch(db, p.switch)
    if sw is None:
        raise QueryError("Informe o switch.")
    ports = db.query(SwitchPort).filter(SwitchPort.switch_id == sw.id).order_by(SwitchPort.id).all()
    trees = db.query(StpVlanInstance).filter(StpVlanInstance.switch_id == sw.id).order_by(StpVlanInstance.vlan_id).limit(50).all()
    changes = db.query(SwitchConfigSnapshot.snapshot_date, SwitchConfigSnapshot.lines_added, SwitchConfigSnapshot.lines_removed).filter(SwitchConfigSnapshot.switch_id == sw.id, SwitchConfigSnapshot.changed_from_previous.is_(True))
    return {
        "nome": sw.name, "fabricante": sw.vendor, "modelo": sw.model, "situacao": sw.status, "local": sw.site.name if sw.site else None,
        "ultima_coleta_utc": f"{sw.last_collected_at:%Y-%m-%d %H:%M}" if sw.last_collected_at else None,
        "portas": {"total": len(ports), "ativas": sum(x.status == "up" for x in ports), "desligadas_por_protecao": [x.name for x in ports if x.status == "err-disabled"]},
        "uplinks": [{"porta": x.name, "situacao": x.status, "velocidade": x.speed, "duplex": x.duplex, "vizinho": x.uplink_remote_device, "porta_do_vizinho": x.uplink_remote_port} for x in ports if x.is_uplink],
        "vlans": [v for (v,) in db.query(Vlan.vlan_id).filter(Vlan.switch_id == sw.id).order_by(Vlan.vlan_id).limit(200)],
        "macs": db.query(func.count(MacEntry.id)).filter(MacEntry.switch_id == sw.id).scalar(),
        "spanning_tree": [{"vlan": x.vlan_id, "modo": x.mode, "e_raiz": x.is_root_bridge, "endereco_da_raiz": x.root_address, "porta_raiz": x.root_port, "mudancas_por_hora": x.changes_per_hour} for x in trees],
        "mudancas_de_configuracao": [{"dia": str(d), "linhas_novas": a, "linhas_removidas": r} for d, a, r in changes.order_by(SwitchConfigSnapshot.snapshot_date.desc()).limit(10)],
    }


def _find_ap(db: Session, text: Optional[str]) -> Optional[WifiAp]:
    if not text:
        return None
    found = db.query(WifiAp).filter(or_(WifiAp.name.icontains(text, autoescape=True), WifiAp.ip == text)).order_by(WifiAp.name).all()
    exact = [a for a in found if text.lower() in (a.name.lower(), a.ip)]
    if len(exact or found) == 1:
        return (exact or found)[0]
    if not found:
        raise QueryError("Nenhum AP com esse nome. Use wifi sem o campo ap para ver os nomes.")
    raise QueryError("Mais de um AP com esse nome: " + ", ".join(a.name for a in found[:10]))


def _wifi(db: Session, p: _Wifi) -> dict:
    s, now, one = wifi_settings(db), datetime.utcnow(), _find_ap(db, p.ap)
    fresh = {c.id: is_fresh(c, s, now) for c in db.query(WifiController)}
    switches, wrong = dict(db.query(Switch.id, Switch.name)), problems(db, now)
    aps = [one] if one else db.query(WifiAp).order_by(WifiAp.name).all()
    states = {a.id: a.state if fresh[a.controller_id] else "desconhecido" for a in aps}
    worst = sorted(aps, key=lambda a: (states[a.id] == "online", -len(wrong.get(a.id, [])), -(a.clients or 0), a.name))
    ids, c = [a.id for a in aps if fresh[a.controller_id]], WifiClient
    people = db.query(c.name, c.mac, c.ssid, c.band, c.signal, WifiAp.name).join(WifiAp).filter(c.ap_id.in_(ids))
    networks = db.query(c.ssid, func.count(c.id)).filter(c.ap_id.in_(ids)).group_by(c.ssid).order_by(func.count(c.id).desc()).limit(20)
    return {
        "observacao": "Situação de agora, como o controlador UniFi informa. Problemas usam a média da última hora.",
        "controladores_sem_resposta": sum(not ok for ok in fresh.values()), "aps_total": len(aps), "aps_por_estado": {k: list(states.values()).count(k) for k in sorted(set(states.values()))},
        "limites": {"canal_ocupado_pct": s.busy_pct, "retransmissoes_pct": s.retries_pct, "clientes_por_ap": s.max_clients, "sinal_fraco_dbm": s.weak_signal_dbm},
        "aps": [
            {
                "ap": a.name, "estado": states[a.id], "fora_desde_utc": f"{a.offline_since:%Y-%m-%d %H:%M}" if a.offline_since else None, "local": a.site, "modelo": a.model,
                "clientes": a.clients, "ligado_a": switches.get(a.switch_id), "porta": a.switch_port, "sem_cabo": a.mesh,
                "radios": [{"ghz": r["band"], "canal": r["channel"], "largura_mhz": r["width"], "clientes": r["clients"], "canal_ocupado_pct": r["busy_pct"], "retransmissoes_pct": r["retries_pct"]} for r in a.radios],
                "problemas": [x.text for x in wrong.get(a.id, [])],
            }
            for a in worst[:30]
        ],
        "clientes_com_pior_sinal": [{"cliente": name or ":".join(mac[i: i + 2] for i in range(0, 12, 2)), "rede": ssid, "ghz": band, "sinal_dbm": signal, "ap": ap} for name, mac, ssid, band, signal, ap in people.filter(c.signal.isnot(None)).order_by(c.signal).limit(20)],
        "clientes_por_rede": [{"rede": ssid, "clientes": n} for ssid, n in networks],
    }


class Query(NamedTuple):
    title: str  # shown to the person
    description: str
    params: type[BaseModel]
    run: Callable[[Session, Any], dict]


QUERIES: dict[str, Query] = {
    "resumo_da_rede": Query("Resumo da rede", "Situação geral: nota, disponibilidade, latência, perda, CPU e eventos de cada switch, e a lista de problemas encontrados pela aplicação. Comece por aqui em perguntas gerais ou sobre qual switch está pior.", _Hours, _summary),
    "consultar_syslog": Query("Syslog", "Mensagens de log dos equipamentos: contagem por switch, gravidade e tipo, e as mensagens mais novas. Filtra por switch, texto e gravidade.", _Syslog, _syslog),
    "erros_nas_portas": Query("Erros nas portas", "Portas com erros e descartes nos contadores, portas desligadas por proteção (err-disabled) e portas em half-duplex.", _HoursSwitch, _port_errors),
    "uso_dos_links": Query("Uso dos links", "Uso de cada link em relação à capacidade: média, percentil 95, pico, tempo acima do limite e projeção de quando enche.", _Days, _links),
    "trafego": Query("Tráfego", "Quem mais envia e recebe dados, quais aplicações e quais conversas consomem a rede ou um switch.", _HoursSwitch, _traffic),
    "alertas": Query("Alertas", "Alertas de tráfego fora do normal e indícios de ataque, com a hipótese da aplicação.", _Alerts, _alerts),
    "detalhes_do_switch": Query("Detalhes do switch", "Um switch: modelo, portas, uplinks e vizinhos, VLANs, spanning-tree e dias em que a configuração mudou.", _Switch, _switch_detail),
    "wifi": Query("Wi-Fi", "APs UniFi: quais estão fora do ar, em que switch e porta, canais, ocupação, retransmissões, clientes por rede e clientes com sinal fraco.", _Wifi, _wifi),
}


def _schema(params: type[BaseModel]) -> dict:
    """Plain JSON Schema: every service understands this much of it."""
    fields = {}
    for name, f in params.model_json_schema()["properties"].items():
        kind = f.get("type") or next(o["type"] for o in f["anyOf"] if o["type"] != "null")
        fields[name] = {"type": kind, "description": f["description"]} | {k: f[k] for k in ("minimum", "maximum") if k in f}
    return {"type": "object", "properties": fields, "required": [n for n, f in params.model_fields.items() if f.is_required()]}


TOOLS = [Tool(name, q.description, _schema(q.params)) for name, q in QUERIES.items()]
