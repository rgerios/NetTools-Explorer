"""What the plan of addresses has to say in the dashboard."""

from typing import Any

from sqlalchemy.orm import Session

from app.ipam.view import Plan

SHOWN = 4


def _some(lines: list[str]) -> str:
    return "; ".join(lines[:SHOWN]) + (f" e mais {len(lines) - SHOWN}" if len(lines) > SHOWN else "") + "."


def ipam_findings(db: Session, now) -> list[dict[str, Any]]:
    p, out = Plan(db, now), []

    def add(severity: str, category: str, title: str, detail: str, action: str) -> None:
        out.append({"severity": severity, "category": category, "title": title, "detail": detail, "action": action, "tab": "ipam"})

    for level in ("critical", "warning"):
        lines = []
        for n in (x for x in p.summaries() if x["status"] == "active"):
            if n["level"] == level:
                lines.append(f"{n['name']} ({n['cidr']}) com {n['used_pct']:.0f}% usados")
            if n["dhcp_level"] == level:
                lines.append(f"DHCP de {n['name']} com {n['dhcp']['pct']:.0f}% usados")
        if lines:
            title = "Endereços quase esgotados" if level == "critical" else "Redes com poucos endereços livres"
            add(level, f"ipam-full-{level}", title, _some(lines), "Libere endereços sem uso, reduza o tempo de concessão do DHCP ou amplie a rede.")
    ips = {*p.conflicts, *p.own, *p.documented}
    wrong = {ip: {x["kind"]: x["text"] for x in p.problems(ip)} for ip in sorted(ips)}
    both = [f"{ip}: {t}" for ip, kinds in wrong.items() for kind, t in kinds.items() if kind in ("conflict", "duplicate")]
    if both:
        add("warning", "ipam-conflict", "Possível conflito de IP em 1 endereço" if len(both) == 1 else f"Possível conflito de IP em {len(both)} endereços", _some(both), "Localize os equipamentos pelo MAC e troque o IP de um deles.")
    differs = [f"{ip}: {t}" for ip, kinds in wrong.items() for kind, t in kinds.items() if kind in ("other-mac", "retired-used")]
    if differs:
        add("info", "ipam-differs", "Cadastro de IPs diferente do que a rede mostra", _some(differs), "Corrija o cadastro em Endereços IP ou o equipamento.")
    return out
