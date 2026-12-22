"""CSV files as Excel in Portuguese opens them: semicolons, decimal comma and
a byte order mark."""

import csv
import io
from datetime import datetime, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from app.dependencies.view import Conversations, row_out
from app.flows.names import PROTOCOLS

VERDICT = {"allow": "Permitido", "deny": "Proibido", "uncovered": "Sem regra", None: ""}


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}".replace(".", ",")
    # A name taken from DNS must not become a formula.
    return f"'{value}" if isinstance(value, str) and value[:1] in tuple("=+-@\t\r") else value


def to_csv(rows: Iterable[Iterable[Any]]) -> bytes:
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator="\r\n").writerows([_cell(v) for v in row] for row in rows)
    return out.getvalue().encode("utf-8-sig")


def warning(info: dict) -> list[list[str]]:
    lines = [f"Período: {info['since']:%d/%m/%Y} a {info['until']:%d/%m/%Y}. Volumes estimados por amostragem (sFlow)."]
    if info["sampling_rate"] > 1:
        lines.append(
            f"ATENÇÃO, fluxos raros: com amostragem de até 1 em {info['sampling_rate']}, uma conversa com menos de {info['sure_packets']} pacotes no período "
            "pode não aparecer aqui. Antes de bloquear ou migrar algo, confirme com o responsável pelo sistema e com os logs do firewall."
        )
    return [[line] for line in lines] + [[]]


def conversations_csv(c: Conversations, rows: list[dict], zone: ZoneInfo) -> bytes:
    def when(moment: datetime) -> str:
        return f"{moment.replace(tzinfo=timezone.utc).astimezone(zone):%d/%m/%Y %H:%M}"

    header = [
        "Origem IP", "Origem nome", "Origem localidade", "Origem rede", "Origem VLAN", "Destino IP", "Destino nome", "Destino localidade", "Destino rede", "Destino VLAN",
        "Protocolo", "Porta", "Aplicação", "Volume estimado (MB)", "Pacotes estimados", "Amostras", "Dias com tráfego", "Primeira vez no período", "Última vez",
        "Nova no período", "Política", "Regra", "Observação",
    ]
    out = [*warning(c.info()), header]
    for r in rows:
        o = row_out(r, bool(c.ip))
        a, b = o["client"], o["server"]
        notes = [
            text for on, text in (
                (o["attempt"], "Só tentativas, sem resposta do destino"),
                (o["rare"], f"Fluxo raro: só {o['samples']} amostra(s)"),
                (o["port"] is None, "Sentido não identificado"),
            ) if on
        ]
        out.append([
            a["ip"], a["name"], a["site"], a["network"], a["vlan"], b["ip"], b["name"], b["site"], b["network"], b["vlan"],
            PROTOCOLS.get(o["protocol"], o["protocol"]), o["port"], o["app"], o["bytes"] / 1e6, o["packets"], o["samples"], o["days"],
            when(o["first_seen"]), when(o["last_seen"]), ("Sim" if o["new"] else "Não") if c.comparable else "Sem histórico para comparar",
            VERDICT[o["verdict"]], o["rule"], "; ".join(notes),
        ])
    return to_csv(out)


def matrix_csv(info: dict, matrix: dict) -> bytes:
    names = [(v["key"], v["label"]) for v in matrix["vlans"]]
    size = {(c["client"], c["server"]): c["bytes"] / 1e6 for c in matrix["cells"]}
    header = ["Quem inicia (linha) / quem atende (coluna), volume estimado em MB", *(label for _, label in names)]
    return to_csv([*warning(info), header, *([label, *(size.get((a, b)) for b, _ in names)] for a, label in names)])
