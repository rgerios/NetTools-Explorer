"""Checks for what usually brings a network down, before it does.

Every check says what it covered: "nothing found" and "nothing to look at" are
different answers. The application only observes; nothing here touches a switch."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import any_, func, or_
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.orm import Session

from app.collectors.parsers import normalize_port_name
from app.diagnostics import config_audit
from app.diagnostics.ping import ping_findings
from app.flows.exporters import switches_by_agent
from app.models import (DiagnosticSettings, InterfaceTraffic, PingTarget, SflowInterface, StpRootChange, StpVlanInstance, Switch, SwitchConfigSnapshot, SwitchHardware, SwitchMetric,
                        SwitchPort, SyslogMessage, Vlan)

DEFAULT_STP_PRIORITY = 32768

# id: (group, title, why it matters, what it needs)
CHECKS = {
    "stp-off": ("Spanning-tree", "Spanning-tree ligado", "Sem ele, um cabo ligado errado cria um loop que derruba a rede inteira.", "config"),
    "stp-split": ("Spanning-tree", "Um único root bridge", "Switches ligados entre si devem concordar sobre quem é o root. Se discordam, algo bloqueia as mensagens do protocolo.", "stp"),
    "stp-foreign": ("Spanning-tree", "Root bridge conhecido", "Um root que não está cadastrado pode ser um switch ligado por engano, que atrai o tráfego para si.", "stp"),
    "stp-default": ("Spanning-tree", "Root escolhido por projeto", "Com prioridade padrão, o switch de menor endereço MAC vira root, em geral o mais antigo.", "stp"),
    "stp-backup": ("Spanning-tree", "Root reserva definido", "Se o root cair, o substituto deve ser um switch escolhido, e não um qualquer.", "stp"),
    "stp-mode": ("Spanning-tree", "Mesmo modo entre vizinhos", "Uma árvore por VLAN de um lado e uma só do outro pode bloquear a porta errada.", "stp"),
    "stp-blocked": ("Spanning-tree", "Portas sem inconsistência", "Porta inconsistente ou que recebe o próprio tráfego de volta indica loop ou VLAN nativa errada.", "stp"),
    "stp-changes": ("Spanning-tree", "Topologia estável", "Cada mudança apaga a tabela de MACs e espalha o tráfego por todas as portas.", "changes"),
    "stp-root-change": ("Spanning-tree", "Root sem trocas", "Trocar de root interrompe a rede por alguns segundos.", "stp"),
    "stp-edge": ("Spanning-tree", "Portas de acesso protegidas", "O BPDU Guard desliga a porta onde alguém liga um switch. O PortFast evita mudança de topologia a cada computador ligado.", "config"),
    "stp-filter": ("Spanning-tree", "Sem BPDU Filter", "O filtro esconde os loops do spanning-tree. Prefira BPDU Guard.", "config"),
    "mac-flap": ("Loops e tempestades", "MACs sem oscilar entre portas", "O mesmo MAC visto em duas portas é o sinal mais comum de loop.", "syslog"),
    "storm": ("Loops e tempestades", "Sem tempestade de broadcast", "Broadcast em excesso ocupa os links e a CPU de todos os switches.", "syslog"),
    "storm-config": ("Loops e tempestades", "Limite de broadcast configurado", "O storm control contém um loop na porta onde ele nasce.", "config"),
    "rogue": ("Loops e tempestades", "Sem switch escondido em porta de acesso", "Um hub ou switch não gerenciado pode fechar um loop sem ser visto.", "ports"),
    "mac-dup": ("Loops e tempestades", "Cada MAC em um só lugar", "Um MAC em portas de acesso de dois switches pode ser loop ou clonagem.", "ports"),
    "link-mismatch": ("Portas e links", "As duas pontas de cada link combinam", "Velocidade, duplex ou VLANs diferentes nas pontas causam perda e VLANs que não passam.", "links"),
    "port-errors": ("Portas e links", "Portas sem erros e descartes", "Erros apontam cabo ou transceiver ruim. Descartes apontam link cheio.", "counters"),
    "slow-port": ("Portas e links", "Portas na velocidade certa", "Half-duplex ou 100 Mbit/s costuma ser cabo ruim.", "ports"),
    "flapping": ("Portas e links", "Portas sem oscilar", "Porta que cai e volta causa interrupções curtas, difíceis de achar.", "syslog"),
    "err-disabled": ("Portas e links", "Sem portas desligadas por proteção", "O switch desligou a porta para se proteger. A causa ainda existe.", "ports"),
    "spof": ("Portas e links", "Sem ponto único de falha", "Se este switch cair, outros param junto.", "ports"),
    "hw-health": ("Equipamento", "Fontes, ventoinhas e temperatura", "Uma fonte ou ventoinha parada costuma avisar antes de o switch desligar.", "snmp"),
    "hw-optics": ("Equipamento", "Sinal óptico dentro do limite", "Sinal fraco indica conector sujo, fibra dobrada ou módulo no fim da vida.", "snmp"),
    "hw-poe": ("Equipamento", "Energia PoE com folga", "Sem folga, o próximo telefone ou AP ligado fica sem energia.", "snmp"),
    "hw-lag": ("Portas e links", "Agregações com todas as portas", "Um membro parado reduz a banda e a redundância sem derrubar o link.", "snmp"),
    "dup-ip": ("Endereçamento", "Sem IP duplicado", "Dois equipamentos com o mesmo IP perdem conexão de forma alternada.", "syslog"),
    "dhcp-config": ("Endereçamento", "Proteção contra DHCP falso", "Sem DHCP snooping, um roteador doméstico ligado na rede distribui endereços errados.", "config"),
    "offline": ("Disponibilidade", "Switches respondendo", "Switch fora do ar deixa seus usuários sem rede.", "metrics"),
    "loss": ("Disponibilidade", "Sem perda de pacotes até os switches", "Perda na gerência costuma ser perda também para os usuários.", "metrics"),
    "latency": ("Disponibilidade", "Latência normal até os switches", "Latência fora do padrão indica link cheio ou CPU alta.", "metrics"),
    "cpu": ("Disponibilidade", "CPU dos switches normal", "CPU alta atrasa a gerência e o próprio spanning-tree.", "cpu"),
    "ping-target": ("Disponibilidade", "Destinos respondendo bem", "Mostra se o problema está dentro da rede, no link ou fora dela.", "targets"),
}
_NEEDS = {
    "config": ("switch com configuração lida", "switches com configuração lida", "Depende da configuração salva todo dia, em switches Cisco IOS, Dell OS6 e Dell OS10."),
    "stp": ("switch com spanning-tree lido", "switches com spanning-tree lido", "Nenhum spanning-tree foi lido ainda. Faça uma coleta em Switches."),
    "changes": ("árvore com contador lido", "árvores com contador lido", "Compara o contador de mudanças de duas coletas seguidas."),
    "ports": ("switch coletado", "switches coletados", "Faça uma coleta em Switches."),
    "links": ("link com as duas pontas conhecidas", "links com as duas pontas conhecidas", "Precisa que os vizinhos (CDP ou LLDP) sejam switches cadastrados e coletados."),
    "syslog": ("switch enviando syslog", "switches enviando syslog", "Nenhum switch enviou syslog no período."),
    "counters": ("porta com contadores", "portas com contadores", "Usa os contadores do sFlow ou do SNMP."),
    "snmp": ("switch lido por SNMP", "switches lidos por SNMP", "Informe SNMP no cadastro do switch."),
    "metrics": ("switch medido", "switches medidos", "Ainda não há medições."),
    "cpu": ("switch com CPU lida", "switches com CPU lida", "A leitura de CPU depende do fabricante."),
    "targets": ("destino medido", "destinos medidos", "Cadastre destinos em Ping: gateway, internet, servidores, filiais."),
}
_FLAP = r"macflap|mac[_ -]?move|is flapping between|station (move|movement)|mac address .* moved"
_STORM = r"storm[_ -]?control|broadcast storm"
_DUP_IP = r"dupaddr|duplicate (ip )?address|(ip )?address conflict"
_WORDS = ("flap", "move", "storm", "dup", "conflict")  # every match of the three has one of these
STP_EVENTS = r"spantree|spanning.?tree|topochange|topology change|bpdu|\mstp\M"
_PORT = re.compile(r"\b(?:gigabitethernet|tengigabitethernet|ethernet|port-channel|gi|te|tw|fo|hu|po)\s?\d[\d/:.]*", re.IGNORECASE)


def _list(items: list[str], limit: int = 4) -> str:
    extra = len(items) - limit
    return ", ".join(items[:limit]) + (f" e mais {extra}" if extra > 0 else "")


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def tree_name(vlan: int) -> str:
    return f"VLAN {vlan}" if vlan else "todas as VLANs"


def _trees(vlans: list[int]) -> str:
    if len(vlans) == 1:
        return f"VLAN {vlans[0]}" if vlans[0] else "Vale para todas as VLANs"
    return "VLANs " + _list(["comum" if v == 0 else str(v) for v in sorted(vlans)], 6)


def is_default_priority(priority: Optional[int], vlan: int) -> bool:
    # PVST adds the VLAN id to the configured priority.
    return priority in (DEFAULT_STP_PRIORITY, DEFAULT_STP_PRIORITY + vlan)


def latest_configs(db: Session) -> dict[int, SwitchConfigSnapshot]:
    s = SwitchConfigSnapshot
    newest = db.query(s.switch_id, func.max(s.snapshot_date).label("d")).group_by(s.switch_id).subquery()
    return {r.switch_id: r for r in db.query(s).join(newest, (s.switch_id == newest.c.switch_id) & (s.snapshot_date == newest.c.d))}


def audits(db: Session, switches: list[Switch], ports: dict[int, list[SwitchPort]]) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, list[str]]]]:
    """(result of the audit, interface blocks) of the last config of each switch."""
    results, blocks = {}, {}
    configs = latest_configs(db)
    for sw in switches:
        if sw.vendor not in config_audit.VENDORS or sw.id not in configs:
            continue
        text = configs[sw.id].raw_config
        found = config_audit.audit(text, [p.name for p in ports[sw.id] if p.port_type == "access" and not p.is_uplink])
        if found["readable"]:
            results[sw.id] = {**found, "date": configs[sw.id].snapshot_date}
            blocks[sw.id] = config_audit.split_config(text)[1]
    return results, blocks


def _speed(text: Optional[str]) -> Optional[int]:
    m = re.fullmatch(r"(?:a-)?(\d+)\s*(g|m)?\w*", (text or "").strip().lower())
    return int(m.group(1)) * (1000 if m.group(2) == "g" else 1) if m else None


def _duplex(text: Optional[str]) -> Optional[str]:
    return next((d for d in ("half", "full") if d in (text or "").lower()), None)


def linked_ports(switches: list[Switch], ports: dict[int, list[SwitchPort]]) -> list[tuple[SwitchPort, SwitchPort]]:
    from app.analytics.environment import short_name, switch_ids_by_name

    names = switch_ids_by_name(switches)
    by_name = {(sid, normalize_port_name(p.name)): p for sid, items in ports.items() for p in items}
    pairs = {}
    for items in ports.values():
        for p in items:
            if p.uplink_remote_device and p.uplink_remote_port:
                other = by_name.get((names.get(short_name(p.uplink_remote_device)), normalize_port_name(p.uplink_remote_port)))
                if other and other.switch_id != p.switch_id:
                    pairs[frozenset((p.id, other.id))] = tuple(sorted((p, other), key=lambda x: x.id))
    return list(pairs.values())


def compare_link(a: SwitchPort, b: SwitchPort, blocks: dict[int, dict[str, list[str]]], known_vlans: set[int]) -> list[str]:
    """What differs between the two ends, leaving out what one end did not tell."""
    out = []
    speeds, duplexes = (_speed(a.speed), _speed(b.speed)), (_duplex(a.duplex), _duplex(b.duplex))
    if a.status == b.status == "up":
        if all(speeds) and speeds[0] != speeds[1]:
            out.append(f"velocidade {speeds[0]} e {speeds[1]} Mbit/s")
        if all(duplexes) and duplexes[0] != duplexes[1]:
            out.append(f"duplex {duplexes[0]} e {duplexes[1]}")
    if {a.port_type, b.port_type} == {"access", "trunk"}:
        out.append(f"{a.port_type} de um lado e {b.port_type} do outro")
    if a.port_type == b.port_type == "trunk":
        ends = []
        for p in (a, b):
            native, allowed = config_audit.trunk_vlans(blocks.get(p.switch_id, {}).get(normalize_port_name(p.name), []))
            ends.append((p.native_vlan or native, config_audit.parse_vlan_list(p.allowed_vlans) or allowed))
        (native_a, allowed_a), (native_b, allowed_b) = ends
        if native_a and native_b and native_a != native_b:
            out.append(f"VLAN nativa {native_a} e {native_b}")
        if allowed_a is not None and allowed_b is not None and (missing := sorted((allowed_a ^ allowed_b) & known_vlans)):
            out.append(f"VLANs liberadas só de um lado: {_list([str(v) for v in missing], 6)}")
    return out


def run_checks(db: Session, now: datetime, since: datetime, limits: DiagnosticSettings) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """(findings, how many things each kind of data covered)."""
    switches = db.query(Switch).order_by(Switch.name).all()
    by_id = {s.id: s for s in switches}
    ports: dict[int, list[SwitchPort]] = defaultdict(list)
    for p in db.query(SwitchPort):
        ports[p.switch_id].append(p)
    findings: list[dict[str, Any]] = []

    def add(severity: str, category: str, title: str, detail: str, action: str, switch_id: Optional[int] = None, tab: str = "diagnostics") -> None:
        findings.append({"severity": severity, "category": category, "title": title, "detail": detail, "action": action, "switch_id": switch_id, "tab": tab})

    # --- spanning-tree as collected ---
    trees: dict[int, list[StpVlanInstance]] = defaultdict(list)
    for i in db.query(StpVlanInstance):
        trees[i.vlan_id].append(i)
    instances = [i for items in trees.values() for i in items]
    bridges = {i.bridge_address: i.switch_id for i in instances if i.bridge_address}
    pairs = linked_ports(switches, ports)
    # Only switches known to be linked must agree: sites joined by a router have a root each.
    group = {s.id: s.id for s in switches}
    from app.analytics.environment import short_name, switch_ids_by_name

    names = switch_ids_by_name(switches)
    links = {(p.switch_id, other) for items in ports.values() for p in items if p.uplink_remote_device and (other := names.get(short_name(p.uplink_remote_device)))}
    for a, b in links:
        old, new = group[a], group[b]
        group = {k: new if v == old else v for k, v in group.items()}
    split = []
    foreign: dict[str, list[int]] = defaultdict(list)
    chosen: dict[int, list[int]] = defaultdict(list)
    no_backup = []
    for vlan, items in trees.items():
        roots: dict[int, set[str]] = defaultdict(set)
        for i in items:
            if i.root_address:
                roots[group[i.switch_id]].add(i.root_address)
        if any(len(r) > 1 for r in roots.values()):
            split.append(vlan)
        for address in set().union(*roots.values()) - set(bridges):
            foreign[address].append(vlan)
        for i in items:
            if i.is_root_bridge and is_default_priority(i.bridge_priority, vlan):
                chosen[i.switch_id].append(vlan)
        others = [i for i in items if not i.is_root_bridge and i.bridge_priority is not None]
        if len(others) > 1 and all(is_default_priority(i.bridge_priority, vlan) for i in others):
            no_backup.append(vlan)
    if split:
        add("critical", "stp-split", f"Root bridge divergente em {_n(len(split), 'árvore', 'árvores')}", _trees(split) + ". Os switches estão ligados entre si e apontam roots diferentes.",
            "Verifique as VLANs liberadas nos trunks e se algum lado filtra BPDU.")
    for address, vlans in foreign.items():
        add("warning", "stp-foreign", f"Root bridge não cadastrado: {address}", _trees(vlans) + ".", "Localize o equipamento por esse MAC. Se ele for seu, cadastre e colete. Se não for, defina prioridade menor no root correto.")
    for sid, vlans in chosen.items():
        add("warning", "stp-default", f"{by_id[sid].name} é root bridge com prioridade padrão", _trees(vlans) + ". A eleição foi decidida pelo MAC, não por projeto.",
            "Defina a prioridade do STP no switch que deve ser o root.", sid)
    if no_backup:
        add("info", "stp-backup", f"Sem root reserva em {_n(len(no_backup), 'árvore', 'árvores')}", _trees(no_backup) + ". Todos os outros switches têm a prioridade padrão.", "Escolha um segundo switch e dê a ele a segunda menor prioridade.")

    style = defaultdict(set)
    for i in instances:
        style[i.switch_id].add("uma só árvore" if i.vlan_id == 0 else "uma árvore por VLAN")
    for a, b in sorted({tuple(sorted(x)) for x in links if x[0] != x[1]}):
        if style[a] and style[b] and not style[a] & style[b]:
            add("warning", "stp-mode", f"Modos de spanning-tree diferentes entre {by_id[a].name} e {by_id[b].name}", f"{by_id[a].name} usa {min(style[a])} e {by_id[b].name} usa {min(style[b])}.",
                "Use o mesmo modo nos dois. Se não for possível, mantenha a VLAN 1 liberada no trunk entre eles.")

    odd: dict[int, set[str]] = defaultdict(set)
    looped: dict[int, set[str]] = defaultdict(set)
    for i in instances:
        for p in i.ports:
            if p.state in ("broken", "inconsistent"):
                odd[i.switch_id].add(p.interface)
            elif p.role == "backup":
                looped[i.switch_id].add(p.interface)
    for sid, items in odd.items():
        add("critical", "stp-blocked", f"{_n(len(items), 'porta inconsistente', 'portas inconsistentes')} em {by_id[sid].name}", _list(sorted(items)), "Compare VLAN nativa e modo do trunk nas duas pontas, e veja se há Root Guard ou Loop Guard atuando.", sid)
    for sid, items in looped.items():
        add("warning", "stp-blocked", f"Loop contido em {by_id[sid].name}", f"O switch recebe as próprias mensagens em {_list(sorted(items))} e bloqueou a porta.", "Procure um cabo ligando duas tomadas ou um hub entre duas portas.", sid)

    busy = defaultdict(list)
    for i in instances:
        if i.changes_per_hour is not None and i.changes_per_hour > limits.stp_changes_per_hour:
            busy[i.switch_id].append(i)
    for sid, items in busy.items():
        worst = max(items, key=lambda i: i.changes_per_hour)
        add("warning", "stp-changes", f"Topologia instável em {by_id[sid].name}", f"{worst.changes_per_hour:.0f} mudanças por hora em {tree_name(worst.vlan_id)}, acima do limite de {limits.stp_changes_per_hour:.0f}.",
            "Procure a porta que cai e volta e ligue PortFast nas portas de computadores.", sid)
    changed: dict[int, list[StpRootChange]] = defaultdict(list)
    for c in db.query(StpRootChange).filter(StpRootChange.seen_at >= since).order_by(StpRootChange.seen_at.desc()):
        changed[c.vlan_id].append(c)
    if changed:
        last = max((c for items in changed.values() for c in items), key=lambda c: c.seen_at)
        name = lambda mac: by_id[bridges[mac]].name if mac in bridges else mac  # noqa: E731
        add("warning", "stp-root-change", f"O root bridge mudou em {_n(len(changed), 'árvore', 'árvores')}", f"{_trees(list(changed))}. Última troca: de {name(last.old_root)} para {name(last.new_root)}.",
            "Confirme se foi manutenção. Se não foi, veja o que caiu nesse horário.")

    # --- saved configuration ---
    audit, blocks = audits(db, switches, ports)
    for sid, a in audit.items():
        if a["stp_off"]:
            add("critical", "stp-off", f"Spanning-tree desligado em {by_id[sid].name}", "A configuração salva desliga o protocolo no switch inteiro.", "Ligue o spanning-tree fora do horário de uso: a rede pode parar por alguns segundos.", sid)
        elif a["vlans_off"] or a["port_stp_off"]:
            where = [f"VLAN {v}" for v in a["vlans_off"]] + a["port_stp_off"]
            add("warning", "stp-off", f"Spanning-tree desligado em parte de {by_id[sid].name}", _list(where), "Confirme se é proposital. Sem ele, um loop nesses pontos não é contido.", sid)
        if a["filter"]:
            add("warning", "stp-filter", f"BPDU Filter em {by_id[sid].name}", f"{_n(len(a['filter']), 'porta', 'portas')}: {_list(a['filter'])}.", "Troque por BPDU Guard, que desliga a porta em vez de esconder o loop.", sid)
    for category, title, wanted, action in (
        ("stp-edge", "Portas de acesso sem BPDU Guard", lambda a: a["no_guard"], "Ligue BPDU Guard e PortFast nas portas de usuários. A lista de portas está em Spanning-tree."),
        ("storm-config", "Sem limite de broadcast", lambda a: not a["storm_control"], "Configure storm control nas portas de acesso."),
        ("dhcp-config", "Sem DHCP snooping", lambda a: not a["dhcp_snooping"], "Avalie ligar o DHCP snooping, confiando apenas nos uplinks."),
    ):
        bad = [sid for sid, a in audit.items() if wanted(a)]
        if bad:
            add("info", category, f"{title} em {_n(len(bad), 'switch', 'switches')}", _list([by_id[s].name for s in bad]), action)

    # --- both ends of each link ---
    known = {v for (v,) in db.query(Vlan.vlan_id).distinct()}
    for a, b in pairs:
        if diffs := compare_link(a, b, blocks, known):
            add("warning", "link-mismatch", f"Pontas diferentes entre {by_id[a.switch_id].name} e {by_id[b.switch_id].name}", f"{a.name} e {b.name}: {'; '.join(diffs)}.", "Iguale a configuração das duas pontas.", a.switch_id)

    # --- syslog ---
    m = SyslogMessage
    text = func.concat(func.coalesce(m.mnemonic, ""), " ", m.message)

    # One pass over the messages for the three patterns; the plain words come
    # first because they rule most messages out much faster than the patterns.
    everything = "|".join((_FLAP, _STORM, _DUP_IP))
    suspects = [
        (sid, message, f"{mnemonic or ''} {message}")
        for sid, mnemonic, message in db.query(m.switch_id, m.mnemonic, m.message)
        .filter(m.received_at >= since, m.switch_id.isnot(None), func.lower(text).like(any_(array([f"%{w}%" for w in _WORDS]))), text.op("~*")(everything))
        .order_by(m.received_at.desc())
        .limit(15000)
    ]

    def messages(pattern: str) -> dict[int, list[str]]:
        out = defaultdict(list)
        for sid, message, full in suspects:
            if re.search(pattern, full, re.IGNORECASE):
                out[sid].append(message)
        return out

    for sid, items in messages(_FLAP).items():
        where = sorted({normalize_port_name(x).replace("gigabitethernet", "Gi").replace("tengi", "Te") for msg in items for x in _PORT.findall(msg)})
        add("warning", "mac-flap", f"MAC oscilando entre portas em {by_id[sid].name}", f"{_n(len(items), 'aviso', 'avisos')} no período" + (f", nas portas {_list(where)}." if where else "."),
            "Procure um loop entre essas portas. Em rede sem fio, pode ser só um aparelho trocando de antena.", sid, "syslogs")
    for sid, items in messages(_STORM).items():
        add("critical", "storm", f"Tempestade de broadcast em {by_id[sid].name}", f"{_n(len(items), 'aviso', 'avisos')} no período. Último: {items[0][:160]}", "Procure um loop ou uma placa de rede com defeito na porta indicada.", sid, "syslogs")
    for sid, items in messages(_DUP_IP).items():
        add("warning", "dup-ip", f"IP duplicado visto por {by_id[sid].name}", f"{_n(len(items), 'aviso', 'avisos')} no período. Último: {items[0][:160]}", "Localize os dois equipamentos em Busca de MAC e corrija um deles.", sid, "syslogs")

    # --- counters of the ports, last 24 hours at most ---
    t, i = InterfaceTraffic, SflowInterface
    by_ip = {ip: s.id for ip, s in switches_by_agent(db).items()}
    counters = (
        db.query(i.agent_ip, i.name, i.if_index, func.sum(t.in_packets + t.out_packets), func.sum(t.errors), func.sum(t.discards))
        .join(i, i.id == t.interface_id)
        .filter(t.resolution == 60, t.counter_seconds > 0, t.bucket >= max(since, now - timedelta(hours=24)))
        .group_by(i.id)
        .all()
    )
    bad_ports: dict[tuple[Optional[int], str], list[str]] = defaultdict(list)
    for ip, name, index, packets, errors, discards in counters:
        for amount, limit, kind in ((errors, limits.port_errors_pct, "erros"), (discards, limits.port_discards_pct, "descartes")):
            pct = 100 * float(amount) / (float(packets) + float(amount)) if amount else 0
            if amount >= limits.port_min_events and pct >= limit:
                shown = f"{pct:.2f}".replace(".", ",")
                bad_ports[(by_ip.get(ip), ip)].append(f"{name or f'interface {index}'}: {shown}% de {kind}")

    # --- read over SNMP ---
    readings = [(by_id[r.switch_id], r) for r in db.query(SwitchHardware).filter(SwitchHardware.data.isnot(None)) if r.data]
    measured = {sid for (sid, _) in bad_ports} | {by_ip.get(c[0]) for c in counters}
    counted = len(counters)
    for sw, reading in readings:
        d, up = reading.data, {normalize_port_name(p.name): p for p in ports[sw.id] if p.status == "up"}
        for what, items in (("Fonte", d["power_supplies"]), ("Ventoinha", d["fans"]), ("Temperatura", d["temperatures"])):
            for severity, state in (("critical", "fault"), ("warning", "warn")):
                if names := [x["name"] + (f" ({x['celsius']:g} °C)" if "celsius" in x else "") for x in items if x["status"] == state]:
                    add(severity, "hw-health", f"{what} em {'falha' if state == 'fault' and what != 'Temperatura' else 'alerta'} em {sw.name}", f"O próprio switch avisa: {_list(names)}.",
                        "Verifique ar-condicionado e ventilação." if what == "Temperatura" else "Confira cabo de energia e peça a troca do módulo.", sw.id)
        if wrong := [m for m in d["stack"] if not m["ok"]]:
            add("critical", "hw-health", f"Stack com problema em {sw.name}", _list([f"unidade {m['number']}: {m['status'].lower()}" for m in wrong]) + ".", "Confira os cabos de stack e a versão de cada unidade.", sw.id)
        weak = []
        for p in d["ports"]:
            port = next((up[n] for n in p["names"] if n in up), None)
            if port is not None and p.get("sfp", {}).get("status") == "warn":
                rx = p["sfp"]["rx_dbm"]
                weak.append(port.name + (f" (recebe {rx:g} dBm)".replace(".", ",") if rx is not None else ""))
        if weak:
            add("warning", "hw-optics", f"Sinal óptico fora do limite em {sw.name}", f"Passou do limite do próprio módulo: {_list(weak)}.", "Limpe os conectores, confira a fibra e teste outro módulo.", sw.id)
        poe = d["poe"]
        if poe["fault"]:
            add("critical", "hw-poe", f"Fonte de PoE em falha em {sw.name}", "O próprio switch informa a falha.", "Verifique a fonte do switch.", sw.id)
        elif poe["budget_watts"] and 100 * poe["used_watts"] / poe["budget_watts"] >= limits.poe_used_pct:
            add("warning", "hw-poe", f"PoE perto do limite em {sw.name}", f"{poe['used_watts']} W de {poe['budget_watts']} W em uso.", "Distribua os aparelhos em outro switch ou aumente a fonte.", sw.id)
        for lag in d["lags"]:
            if lag["status"] == "degraded":
                out_of = [f"{m['port']}: {m['lacp_state'].lower()}" for m in lag["members"] if m["status"] == "suspended"]
                add("warning", "hw-lag", f"{lag['name']} sem todas as portas em {sw.name}", _list(out_of) + ".", "Confira cabo, velocidade e LACP nas duas pontas.", sw.id)
        if sw.id in measured:
            continue  # sFlow already measures these ports, minute by minute
        for p in d["ports"]:
            grown = p.get("growth")
            if not grown:
                continue
            counted += 1
            for key, limit, kind in (("errors", limits.port_errors_pct, "erros"), ("discards", limits.port_discards_pct, "descartes")):
                pct = 100 * grown[key] / (grown["packets"] + grown[key]) if grown[key] else 0
                if grown[key] >= limits.port_min_events and pct >= limit:
                    name = next((x.name for x in ports[sw.id] if normalize_port_name(x.name) in p["names"]), p["names"][0])
                    bad_ports[(sw.id, sw.ip_address)].append(f"{name}: {f'{pct:.2f}'.replace('.', ',')}% de {kind}")
    for (sid, ip), items in bad_ports.items():
        add("warning", "port-errors", f"Erros ou descartes em {_n(len(items), 'porta', 'portas')} de {by_id[sid].name if sid else ip}", _list(items) + ".", "Erros: troque cabo ou transceiver. Descartes: veja se o link enche em Capacidade.", sid)

    pings, targets = ping_findings(db, now, limits)
    findings += pings
    covered = {
        "config": len(audit),
        "stp": len({x.switch_id for x in instances}),
        "changes": sum(x.changes_per_hour is not None for x in instances),
        "ports": sum(bool(p) for p in ports.values()),
        "links": len(pairs),
        "syslog": db.query(func.count(m.switch_id.distinct())).filter(m.received_at >= since).scalar(),
        "counters": counted,
        "snmp": len(readings),
        "metrics": db.query(func.count(SwitchMetric.switch_id.distinct())).filter(SwitchMetric.recorded_at >= since).scalar(),
        "cpu": db.query(func.count(SwitchMetric.switch_id.distinct())).filter(SwitchMetric.recorded_at >= since, SwitchMetric.cpu_pct.isnot(None)).scalar(),
        "targets": targets,
    }
    return findings, covered


def checklist(findings: list[dict[str, Any]], covered: dict[str, int]) -> list[dict[str, Any]]:
    out = []
    for key, (group, title, why, need) in CHECKS.items():
        own = [f for f in findings if f["category"] == key]
        one, many, hint = _NEEDS[need]
        out.append(
            {
                "id": key, "group": group, "title": title, "why": why,
                "status": min((f["severity"] for f in own), key=["critical", "warning", "info"].index) if own else "ok" if covered[need] else "no_data",
                "coverage": _n(covered[need], one, many) if covered[need] else hint,
                "findings": own,
            }
        )
    return out


def stp_overview(db: Session, days: int) -> dict[str, Any]:
    """Everything about spanning-tree on one page: trees, protection and history."""
    since = datetime.utcnow() - timedelta(days=days)
    switches = db.query(Switch).order_by(Switch.name).all()
    by_id = {s.id: s for s in switches}
    ports: dict[int, list[SwitchPort]] = defaultdict(list)
    for p in db.query(SwitchPort).order_by(SwitchPort.id):
        ports[p.switch_id].append(p)
    trees: dict[int, list[StpVlanInstance]] = defaultdict(list)
    for i in db.query(StpVlanInstance):
        trees[i.vlan_id].append(i)
    bridges = {i.bridge_address: i.switch_id for items in trees.values() for i in items if i.bridge_address}
    seen = {i.switch_id for items in trees.values() for i in items}

    def label(mac: Optional[str]) -> Optional[str]:
        return by_id[bridges[mac]].name if mac in bridges else mac

    m = SyslogMessage
    text = func.concat(func.coalesce(m.mnemonic, ""), " ", m.message)
    events = (
        db.query(m)
        .filter(m.received_at >= since, or_(text.op("~*")(STP_EVENTS), text.op("~*")(_FLAP)))
        .order_by(m.received_at.desc())
        .limit(50)
    )
    results, _ = audits(db, switches, ports)
    return {
        "trees": [
            {
                "vlan_id": vlan,
                "roots": sorted({label(i.root_address) for i in items if i.root_address}),
                "switches": [
                    {
                        "id": i.switch_id, "name": by_id[i.switch_id].name, "is_root": i.is_root_bridge, "mode": i.mode, "priority": i.bridge_priority,
                        "default_priority": is_default_priority(i.bridge_priority, vlan), "address": i.bridge_address, "root": label(i.root_address), "root_port": i.root_port,
                        "ports": len(i.ports), "blocked": [{"name": p.interface, "role": p.role, "state": p.state} for p in i.ports if p.state not in ("forwarding", "disabled", "unknown")],
                        "topology_changes": i.topology_changes, "changes_per_hour": round(i.changes_per_hour, 1) if i.changes_per_hour is not None else None,
                        "last_change_at": i.last_change_at, "collected_at": i.collected_at,
                    }
                    for i in sorted(items, key=lambda i: (not i.is_root_bridge, i.bridge_priority or 0, by_id[i.switch_id].name))
                ],
            }
            for vlan, items in sorted(trees.items())
        ],
        "unread": [s.name for s in switches if s.id not in seen],
        "root_changes": [
            {"switch_name": by_id[c.switch_id].name, "vlan_id": c.vlan_id, "old_root": label(c.old_root), "new_root": label(c.new_root), "seen_at": c.seen_at}
            for c in db.query(StpRootChange).filter(StpRootChange.seen_at >= since).order_by(StpRootChange.seen_at.desc()).limit(50)
        ],
        "events": [{"id": e.id, "switch_name": by_id[e.switch_id].name if e.switch_id in by_id else e.source_ip, "message": e.message, "received_at": e.received_at} for e in events],
        "protection": [{"id": sid, "name": by_id[sid].name, **{k: v for k, v in a.items() if k != "readable"}} for sid, a in results.items()],
    }
