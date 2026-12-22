"""Signs of attack in the sampled traffic. Each rule is independent and only
points at something to investigate; nothing is ever blocked."""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.flows.names import AppNames, host_names
from app.models import Alert, KnownNetwork, SecurityException, SecurityRule

logger = logging.getLogger(__name__)

# The collector stores a minute up to one minute after it ends.
SETTLE = timedelta(minutes=2)
SUBJECTS = 50  # alerts opened by a rule in one run, the strongest first
TOP = 8
# Not global, so inside the network. Public ranges join them through a known
# network that has a site.
PRIVATE = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7"]
NOT_HOSTS = ["0.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "224.0.0.0/3", "::/127", "fe80::/10", "ff00::/8"]


@dataclass
class Param:
    key: str
    label: str
    default: Any
    hint: str = ""
    kind: str = "number"  # number | ports | networks
    min: float = 1
    max: float = 1e9


@dataclass
class Rule:
    kind: str
    title: str
    about: str
    severity: str
    window: int  # minutes
    params: list[Param]
    detect: Callable = None


@dataclass
class Hit:
    subject: str
    since: datetime
    hypothesis: str
    facts: list[tuple[str, str]] = field(default_factory=list)
    # (title, rows); a row has ip or label, value for the bar, and its text.
    lists: list[tuple[str, list[dict]]] = field(default_factory=list)
    samples: int = 0
    # Ports and peers of the traffic that matched, used to find its firewall logs.
    scope: dict[str, list] = field(default_factory=dict)


class NotReady(Exception):
    """The rule cannot judge yet."""

    def __init__(self, status: str, ready_at: Optional[datetime] = None):
        self.status, self.ready_at = status, ready_at


RULES: dict[str, Rule] = {}


def rule(kind, title, about, severity, window, params):
    def register(detect):
        RULES[kind] = Rule(kind, title, about, severity, window, params, detect)
        return detect

    return register


# The cast to inet runs only on rows the first step already accepted.
_FLOWS = """
WITH raw AS MATERIALIZED (
    SELECT bucket, src_ip, dst_ip, protocol, service_port AS port, coalesce(to_service, FALSE) AS to_service, counted, bytes, packets,
        syn_packets AS syn, samples
    FROM flow_records WHERE bucket >= :since AND bucket < :until AND protocol IS NOT NULL AND src_ip <> 'outros'
), hosts AS (
    SELECT src_ip::inet AS src, dst_ip::inet AS dst, raw.* FROM raw
), f AS (
    SELECT *, src <<= ANY(CAST(:inside AS inet[])) AS src_in, dst <<= ANY(CAST(:inside AS inet[])) AS dst_in
    FROM hosts
    WHERE NOT src <<= ANY(CAST(:ignored AS inet[])) AND NOT dst <<= ANY(CAST(:ignored AS inet[])) AND NOT dst <<= ANY(CAST(:nohost AS inet[]))
)
"""
# Whoever starts a TCP connection sends the SYN, so answers never look like a scan.
_OPENING = "to_service AND port IS NOT NULL AND (protocol = 17 OR (protocol = 6 AND syn > 0))"


class Context:
    def __init__(self, db: Session, row: SecurityRule, now: datetime, open_since: dict[str, datetime]):
        self.db, self.row, self.now = db, row, now
        self.params = {p.key: row.params.get(p.key, p.default) for p in RULES[row.kind].params}
        self.window = timedelta(minutes=row.window_minutes)
        self.until = now.replace(second=0, microsecond=0) - SETTLE
        self.since = self.until - self.window
        self.open_since = open_since
        self.apps = AppNames(db)
        self.base = {
            "since": self.since,
            "until": self.until,
            "inside": PRIVATE + [n.cidr for n in db.query(KnownNetwork).filter(KnownNetwork.site_id.isnot(None))],
            "ignored": [e.cidr for e in db.query(SecurityException) if not e.rules or row.kind in e.rules],
            "nohost": NOT_HOSTS,
            "limit": SUBJECTS,
            "top": TOP,
        }

    def rows(self, sql: str, **extra):
        return self.db.execute(text(_FLOWS + sql), {**self.base, **self.params, **extra}).all()

    def before(self, subject: str) -> datetime:
        """End of the time that tells what is usual: an attack in progress
        must not become its own reference."""
        return min(self.open_since.get(subject, self.since), self.since)


def _n(value: float, digits: int = 0) -> str:
    return f"{value:,.{digits}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _size(value: float) -> str:
    return f"{_n(value / 1e9, 1)} GB" if value >= 1e9 else f"{_n(value / 1e6)} MB"


def _samples(n) -> str:
    return "1 amostra" if n == 1 else f"{_n(float(n))} amostras"


def _share(rows, key: str = "ip") -> list[dict]:
    """(name, value, total) -> rows with their share of the total."""
    return [{key: name, "value": float(v), "text": f"{_n(100 * float(v) / float(total))}%"} for name, v, total in rows if total]


# --- rules ---


@rule(
    "horizontal-scan", "Varredura de rede", "Uma origem procurando a mesma porta em muitos hosts.", "warning", 60,
    [
        Param("hosts", "Hosts contatados", 30, "Destinos diferentes na mesma porta", min=2),
        Param("outside_ports", "Portas ignoradas para a internet", [53, 80, 123, 443], "Navegação comum alcança muitos hosts nelas", "ports"),
    ],
)
def horizontal_scan(c: Context) -> list[Hit]:
    found = c.rows(
        f"""SELECT host(src), protocol, port, count(DISTINCT dst) AS n, sum(samples), min(bucket) FROM f
        WHERE {_OPENING} AND (dst_in OR NOT port = ANY(:outside_ports))
        GROUP BY src, protocol, port HAVING count(DISTINCT dst) >= :hosts ORDER BY n DESC LIMIT :limit"""
    )
    by_source: dict[str, list] = {}
    for src, protocol, port, n, samples, first in found:
        by_source.setdefault(src, []).append((protocol, port, n, samples, first))
    hits = []
    for src, ports in by_source.items():
        protocol, port, n, _, _ = ports[0]
        label = c.apps.label(protocol, port)
        targets = c.rows(
            f"SELECT host(dst), sum(samples) FROM f WHERE src = CAST(:src AS inet) AND protocol = :protocol AND port = :port AND {_OPENING} "
            "GROUP BY dst ORDER BY dst LIMIT :top",
            src=src, protocol=protocol, port=port,
        )
        hits.append(
            Hit(
                src, min(p[4] for p in ports),
                f"Procurou {label} em {n} hosts. Pode ser um scanner, inventário ou um equipamento infectado buscando alvos.",
                [("Hosts contatados", _n(n)), ("Porta", label)],
                [
                    ("Portas procuradas", [{"label": c.apps.label(p, q), "value": m, "text": f"{m} hosts"} for p, q, m, _, _ in ports[:TOP]]),
                    ("Alguns destinos", [{"ip": ip, "value": int(s), "text": _samples(s)} for ip, s in targets]),
                ],
                int(sum(p[3] for p in ports)),
                {"ports": sorted({p[1] for p in ports})},
            )
        )
    return hits


@rule(
    "vertical-scan", "Varredura de portas", "Uma origem testando muitas portas do mesmo host.", "warning", 60,
    [Param("ports", "Portas testadas", 20, "Portas diferentes no mesmo destino", min=2)],
)
def vertical_scan(c: Context) -> list[Hit]:
    found = c.rows(
        f"""SELECT host(src), host(dst), count(DISTINCT (protocol, port)) AS n, sum(samples), min(bucket) FROM f WHERE {_OPENING}
        GROUP BY src, dst HAVING count(DISTINCT (protocol, port)) >= :ports ORDER BY n DESC LIMIT :limit"""
    )
    by_source: dict[str, list] = {}
    for src, dst, n, samples, first in found:
        by_source.setdefault(src, []).append((dst, n, samples, first))
    hits = []
    for src, targets in by_source.items():
        dst, n, _, _ = targets[0]
        ports = c.rows(
            f"SELECT protocol, port, sum(samples) FROM f WHERE src = CAST(:src AS inet) AND dst = CAST(:dst AS inet) AND {_OPENING} "
            "GROUP BY protocol, port ORDER BY port LIMIT :top",
            src=src, dst=dst,
        )
        hits.append(
            Hit(
                src, min(t[3] for t in targets),
                f"Testou {n} portas de {dst}. Pode ser um scanner autorizado ou alguém procurando serviços abertos.",
                [("Portas testadas", _n(n)), ("Hosts varridos", _n(len(targets)))],
                [
                    ("Hosts varridos", [{"ip": d, "value": m, "text": f"{m} portas"} for d, m, _, _ in targets[:TOP]]),
                    ("Algumas portas", [{"label": c.apps.label(p, q), "value": int(s), "text": _samples(s)} for p, q, s in ports]),
                ],
                int(sum(t[2] for t in targets)),
                {"peers": [t[0] for t in targets]},
            )
        )
    return hits


def _senders(c: Context, dst: str, value: str = "packets", where: str = "TRUE") -> list[dict]:
    return _share(
        c.rows(
            f"SELECT host(src), sum({value}) AS v, sum(sum({value})) OVER () FROM f WHERE counted AND dst = CAST(:dst AS inet) AND {where} "
            "GROUP BY src ORDER BY v DESC LIMIT :top",
            dst=dst,
        )
    )


@rule(
    "ddos", "Possível DDoS", "Alta súbita de pacotes, vindos de muitas origens, para um destino.", "critical", 5,
    [
        Param("pps", "Pacotes por segundo", 20000, "Recebidos pelo destino"),
        Param("sources", "Origens", 100, "Hosts diferentes enviando", min=2),
        Param("growth", "Aumento (vezes)", 5, "Em relação ao período de referência", min=1.1, max=1000),
        Param("reference_minutes", "Referência (minutos)", 60, "Período anterior usado na comparação", min=10, max=1440),
    ],
)
def ddos(c: Context) -> list[Hit]:
    found = c.rows(
        """SELECT host(dst), sum(packets) FILTER (WHERE counted) / :seconds AS pps, count(DISTINCT src), sum(samples),
            sum(bytes) / nullif(sum(packets), 0), min(bucket) FROM f
        GROUP BY dst HAVING sum(packets) FILTER (WHERE counted) / :seconds >= :pps AND count(DISTINCT src) >= :sources ORDER BY pps DESC LIMIT :limit""",
        seconds=c.window.total_seconds(),
    )
    hits = []
    for dst, pps, sources, samples, size, first in found:
        end = c.before(dst)
        start = end - timedelta(minutes=c.params["reference_minutes"])
        packets, collected = c.db.execute(
            text(
                "SELECT coalesce(sum(packets) FILTER (WHERE counted AND dst_ip = :dst), 0), count(*) FROM flow_records "
                "WHERE bucket >= :start AND bucket < :end"
            ),
            {"dst": dst, "start": start, "end": end},
        ).one()
        usual = float(packets) / (end - start).total_seconds()
        # With nothing collected before there is no way to call it sudden.
        if not collected or float(pps) < usual * c.params["growth"]:
            continue
        services = c.rows(
            "SELECT protocol, port, sum(packets) AS v, sum(sum(packets)) OVER () FROM f WHERE counted AND dst = CAST(:dst AS inet) "
            "GROUP BY protocol, port ORDER BY v DESC LIMIT :top",
            dst=dst,
        )
        hits.append(
            Hit(
                dst, first,
                f"Recebe {_n(float(pps))} pacotes/s de {_n(sources)} origens; antes recebia {_n(usual)}. Verifique se o serviço está respondendo.",
                [("Pacotes por segundo", _n(float(pps))), ("Antes", _n(usual)), ("Origens", _n(sources)), ("Tamanho médio", f"{_n(float(size))} bytes")],
                [("Principais origens", _senders(c, dst)), ("Serviços", _share([(c.apps.label(p, q), v, t) for p, q, v, t in services], "label"))],
                int(samples),
            )
        )
    return hits


@rule(
    "syn-flood", "SYN flood", "Muitos pedidos de conexão TCP sem continuação para um serviço.", "critical", 5,
    [
        Param("syn_pps", "SYN por segundo", 500, "Pedidos de conexão recebidos"),
        Param("syn_pct", "Proporção de SYN (%)", 80, "Do total de pacotes TCP para o serviço", min=10, max=100),
    ],
)
def syn_flood(c: Context) -> list[Hit]:
    found = c.rows(
        """SELECT host(dst), port, sum(syn) / :seconds AS rate, 100.0 * sum(syn) / sum(packets) AS pct, count(DISTINCT src), sum(samples), min(bucket)
        FROM f WHERE counted AND protocol = 6 AND to_service GROUP BY dst, port
        HAVING sum(syn) / :seconds >= :syn_pps AND 100.0 * sum(syn) / sum(packets) >= :syn_pct ORDER BY rate DESC LIMIT :limit""",
        seconds=c.window.total_seconds(),
    )
    by_target: dict[str, list] = {}
    for dst, *rest in found:
        by_target.setdefault(dst, []).append(rest)
    hits = []
    for dst, services in by_target.items():
        port, rate, pct, sources, _, _ = services[0]
        label = c.apps.label(6, port)
        hits.append(
            Hit(
                dst, min(s[5] for s in services),
                f"{_n(float(rate))} pedidos de conexão por segundo em {label}, {_n(float(pct))}% sem continuação. Pode esgotar as conexões do servidor.",
                [("SYN por segundo", _n(float(rate))), ("Proporção de SYN", f"{_n(float(pct))}%"), ("Origens", _n(sources))],
                [
                    ("Principais origens", _senders(c, dst, "syn", "protocol = 6 AND syn > 0")),
                    ("Serviços atingidos", [{"label": c.apps.label(6, p), "value": float(r), "text": f"{_n(float(r))} SYN/s"} for p, r, *_ in services[:TOP]]),
                ],
                int(sum(s[4] for s in services)),
                {"ports": [s[0] for s in services]},
            )
        )
    return hits


_USUAL_UPLOAD = """
WITH raw AS MATERIALIZED (
    SELECT bucket, dst_ip, bytes FROM flow_rollups
    WHERE resolution = 3600 AND bucket >= :start AND bucket < :end AND src_ip = :src AND counted AND protocol IS NOT NULL
), hours AS (
    SELECT sum(bytes) AS total FROM raw
    WHERE NOT dst_ip::inet <<= ANY(CAST(:inside AS inet[])) AND NOT dst_ip::inet <<= ANY(CAST(:ignored AS inet[])) AND NOT dst_ip::inet <<= ANY(CAST(:nohost AS inet[]))
    GROUP BY bucket
)
SELECT percentile_cont(0.99) WITHIN GROUP (ORDER BY total) FROM hours
"""


@rule(
    "exfiltration", "Possível exfiltração", "Envio para a internet muito acima do que o host costuma fazer.", "critical", 60,
    [
        Param("min_mb", "Volume mínimo (MB)", 500, "Enviado na janela"),
        Param("factor", "Acima do habitual (vezes)", 3, "Comparado às horas de maior envio do próprio host", min=1.1, max=1000),
        Param("history_days", "Aprendizado (dias)", 14, "Histórico necessário antes de alertar", min=1, max=90),
    ],
)
def exfiltration(c: Context) -> list[Hit]:
    history = timedelta(days=c.params["history_days"])
    oldest = c.db.execute(text("SELECT min(bucket) FROM flow_rollups WHERE resolution = 3600")).scalar()
    if oldest is None or oldest + history > c.until:
        raise NotReady("learning", (oldest or c.until) + history)
    outward = "counted AND src_in AND NOT dst_in"
    found = c.rows(
        f"SELECT host(src), sum(bytes) AS v, count(DISTINCT dst), sum(samples), min(bucket) FROM f WHERE {outward} "
        "GROUP BY src HAVING sum(bytes) >= :min_mb * 1000000 ORDER BY v DESC LIMIT :limit"
    )
    hits = []
    for src, volume, targets, samples, first in found:
        end = c.before(src)
        per_hour = c.db.execute(text(_USUAL_UPLOAD), {**c.base, "src": src, "start": end - history, "end": end}).scalar() or 0
        usual = float(per_hour) * c.window.total_seconds() / 3600
        if float(volume) < usual * c.params["factor"]:
            continue
        mine = f"{outward} AND src = CAST(:src AS inet)"
        to = c.rows(f"SELECT host(dst), sum(bytes) AS v, sum(sum(bytes)) OVER () FROM f WHERE {mine} GROUP BY dst ORDER BY v DESC LIMIT :top", src=src)
        apps = c.rows(
            f"SELECT protocol, port, sum(bytes) AS v, sum(sum(bytes)) OVER () FROM f WHERE {mine} GROUP BY protocol, port ORDER BY v DESC LIMIT :top", src=src
        )
        usually = f"nas horas de maior envio costuma ficar em {_size(usual)}" if usual else "não costuma enviar dados para fora"
        hits.append(
            Hit(
                src, first,
                f"Enviou {_size(float(volume))} para a internet em {c.row.window_minutes} min; {usually}. Pode ser backup em nuvem ou envio de arquivos.",
                [("Enviado", _size(float(volume))), ("Habitual", _size(usual)), ("Destinos", _n(targets))],
                [("Principais destinos", _share(to)), ("Aplicações", _share([(c.apps.label(p, q), v, t) for p, q, v, t in apps], "label"))],
                int(samples),
                {"peers": [ip for ip, _, _ in to]},
            )
        )
    return hits


_REMEMBER = """
INSERT INTO admin_pairs (src_ip, dst_ip, port, first_seen, last_seen)
SELECT host(src), host(dst), port, min(bucket), max(bucket) FROM f
WHERE src_in AND dst_in AND to_service AND protocol = 6 AND port = ANY(:ports) GROUP BY src, dst, port
ON CONFLICT (src_ip, dst_ip, port) DO UPDATE SET
    first_seen = least(admin_pairs.first_seen, excluded.first_seen), last_seen = greatest(admin_pairs.last_seen, excluded.last_seen)
"""


@rule(
    "lateral-movement", "Movimento lateral", "Um host acessando administrativamente máquinas que nunca acessou.", "warning", 60,
    [
        Param("pairs", "Novos acessos", 3, "Conversas inéditas do mesmo host na janela"),
        Param("ports", "Portas observadas", [22, 445, 3389, 5985, 5986], "SSH, SMB, RDP e WinRM", "ports"),
        Param("history_days", "Aprendizado (dias)", 14, "Tempo conhecendo os acessos antes de alertar", min=1, max=90),
        Param("remember_days", "Esquecer após (dias)", 90, "Um acesso parado por esse tempo volta a ser novo", min=7, max=730),
    ],
)
def lateral_movement(c: Context) -> list[Hit]:
    # Exceptions apply to the alert, not to what is known.
    c.db.execute(text(_FLOWS + _REMEMBER), {**c.base, **c.params, "ignored": []})
    c.db.execute(text("DELETE FROM admin_pairs WHERE last_seen < :limit"), {"limit": c.until - timedelta(days=c.params["remember_days"])})
    # A port added later has its own learning time.
    ports = [str(p) for p in c.params["ports"]]
    known = c.row.state.get("ports", {})
    since = {p: known.get(p) or c.since.isoformat() for p in ports}
    c.row.state = {**c.row.state, "ports": since}
    ready = {int(p): datetime.fromisoformat(d) + timedelta(days=c.params["history_days"]) for p, d in since.items()}
    learned = [p for p, moment in ready.items() if moment <= c.until]
    if not learned:
        raise NotReady("learning", min(ready.values(), default=None))
    fresh = "FROM f JOIN admin_pairs a ON a.src_ip = host(f.src) AND a.dst_ip = host(f.dst) AND a.port = f.port WHERE a.first_seen >= :since AND f.to_service AND f.protocol = 6 AND f.port = ANY(:learned)"
    found = c.rows(
        f"SELECT host(src), count(DISTINCT (dst, f.port)) AS n, count(DISTINCT dst), sum(samples), min(bucket) {fresh} "
        "GROUP BY src HAVING count(DISTINCT (dst, f.port)) >= :pairs ORDER BY n DESC LIMIT :limit",
        learned=learned,
    )
    hits = []
    for src, n, hosts, samples, first in found:
        to = c.rows(f"SELECT host(dst), f.port, sum(samples) AS v {fresh} AND f.src = CAST(:src AS inet) GROUP BY dst, f.port ORDER BY v DESC LIMIT :top", learned=learned, src=src)
        hits.append(
            Hit(
                src, first,
                f"Abriu {n} acessos administrativos inéditos a {hosts} hosts internos. Confirme com o responsável pela máquina.",
                [("Novos acessos", _n(n)), ("Hosts acessados", _n(hosts))],
                [("Destinos inéditos", [{"ip": ip, "value": int(v), "text": c.apps.label(6, port)} for ip, port, v in to])],
                int(samples),
                {"ports": learned, "peers": sorted({ip for ip, _, _ in to})},
            )
        )
    return hits


@rule(
    "external-dns", "DNS não autorizado", "Hosts consultando direto um DNS externo fora da sua lista.", "warning", 60,
    [
        Param("servers", "Servidores DNS autorizados", [], "Os internos, que podem consultar fora, e os externos permitidos", "networks"),
        Param("ports", "Portas de DNS", [53, 853], "853 é o DNS sobre TLS", "ports"),
        Param("min_samples", "Amostras mínimas", 3, "Evita alertar por um pacote isolado"),
    ],
)
def external_dns(c: Context) -> list[Hit]:
    if not c.params["servers"]:
        raise NotReady("needs-config")
    outside = (
        "src_in AND NOT dst_in AND to_service AND port = ANY(:ports) "
        "AND NOT dst <<= ANY(CAST(:servers AS inet[])) AND NOT src <<= ANY(CAST(:servers AS inet[]))"
    )
    found = c.rows(
        f"SELECT host(dst), count(DISTINCT src), sum(samples) AS v, min(bucket) FROM f WHERE {outside} "
        "GROUP BY dst HAVING sum(samples) >= :min_samples ORDER BY v DESC LIMIT :limit"
    )
    hits = []
    for dst, hosts, samples, first in found:
        who = c.rows(f"SELECT host(src), sum(samples) AS v FROM f WHERE {outside} AND dst = CAST(:dst AS inet) GROUP BY src ORDER BY v DESC LIMIT :top", dst=dst)
        hits.append(
            Hit(
                dst, first,
                f"{hosts} {'host consulta' if hosts == 1 else 'hosts consultam'} este DNS externo sem passar pelos servidores autorizados. Pode ser configuração manual ou um programa contornando o filtro.",
                [("Hosts consultando", _n(hosts))],
                [("Quem consulta", [{"ip": ip, "value": int(v), "text": _samples(v)} for ip, v in who])],
                int(samples),
                {"ports": c.params["ports"]},
            )
        )
    return hits


# --- engine ---


def security_rules(db: Session) -> dict[str, SecurityRule]:
    rows = {r.kind: r for r in db.query(SecurityRule)}
    for kind, r in RULES.items():
        if kind not in rows:
            rows[kind] = SecurityRule(
                kind=kind, enabled=True, severity=r.severity, window_minutes=r.window, params={p.key: p.default for p in r.params}, state={}
            )
            db.add(rows[kind])
    db.commit()
    return {kind: rows[kind] for kind in RULES}


def _evidence(db: Session, hit: Hit) -> dict[str, Any]:
    names = host_names(db, {hit.subject} | {r["ip"] for _, rows in hit.lists for r in rows if "ip" in r})
    return {
        "samples": hit.samples,
        "scope": hit.scope,
        "subject_name": names.get(hit.subject),
        "facts": [{"label": k, "text": v} for k, v in hit.facts],
        "lists": [{"title": t, "rows": [{**r, "name": names.get(r["ip"])} if "ip" in r else r for r in rows]} for t, rows in hit.lists],
    }


def _apply(db: Session, row: SecurityRule, c: Context, hits: list[Hit]) -> None:
    mine = db.query(Alert).filter(Alert.kind == row.kind)
    active = {a.subject: a for a in mine.filter(Alert.ended_at.is_(None))}
    for hit in hits:
        alert = active.pop(hit.subject, None)
        if alert is None:
            # Coming back within the window is the same incident.
            alert = mine.filter(Alert.subject == hit.subject, Alert.ended_at >= c.since).order_by(Alert.ended_at.desc()).first()
        if alert is None:
            alert = Alert(kind=row.kind, subject=hit.subject, started_at=hit.since)
            db.add(alert)
        alert.ended_at = None
        alert.last_seen_at = c.until
        alert.severity = row.severity
        alert.hypothesis = hit.hypothesis
        alert.evidence = _evidence(db, hit)
    for alert in active.values():
        alert.ended_at = max(alert.last_seen_at or alert.started_at, alert.started_at)


def run_security(now: Optional[datetime] = None) -> None:
    now = now or datetime.utcnow()
    db = SessionLocal()
    try:
        for kind, row in security_rules(db).items():
            status: dict[str, Any] = {"status": "active"}
            hits: list[Hit] = []
            try:
                since = dict(db.query(Alert.subject, Alert.started_at).filter(Alert.kind == kind, Alert.ended_at.is_(None)).all())
                c = Context(db, row, now, since)
                if row.enabled:
                    try:
                        hits = RULES[kind].detect(c)
                    except NotReady as reason:
                        status = {"status": reason.status, "ready_at": reason.ready_at and reason.ready_at.isoformat()}
                else:
                    status = {"status": "disabled"}
                _apply(db, row, c, hits)
                row.state = {**row.state, **{"ready_at": None}, **status}
                db.commit()
            except Exception:  # one rule failing must not stop the others
                logger.exception("Security rule %s failed", kind)
                db.rollback()
                row.state = {**row.state, "status": "error"}
                db.commit()
    finally:
        db.close()
