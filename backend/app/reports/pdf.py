"""The monthly report: two pages anyone can read, then a technical annex."""

import io
from datetime import datetime, timezone
from html import escape
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.detection.baseline import get_settings as detection_settings
from app.models import NotificationSettings
from app.reports.summary import build, month_range

MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
INK, SOFT, LINE, ACCENT = colors.HexColor("#0f172a"), colors.HexColor("#64748b"), colors.HexColor("#e2e8f0"), colors.HexColor("#0f766e")
SEVERITY = {"critical": "Crítico", "warning": "Atenção"}
STATES = {"saturated": "No limite", "peaks": "Picos", "ok": "Normal", "idle": "Ocioso", "few-data": "Poucos dados", "no-speed": "Velocidade desconhecida"}
PRIORITY = {"high": "Alta", "medium": "Média", "low": "Baixa"}
ROWS = 100
UNIT = (174 * mm - 12) / 174  # tables line up with the text, which has 6 pt of padding on each side

_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=15, textColor=INK)
_SMALL = ParagraphStyle("small", parent=_BODY, fontSize=8, leading=11)
_NOTE = ParagraphStyle("note", parent=_SMALL, textColor=SOFT)
_TITLE = ParagraphStyle("title", parent=_BODY, fontName="Helvetica-Bold", fontSize=20, leading=25)
_HEAD = ParagraphStyle("head", parent=_BODY, fontName="Helvetica-Bold", fontSize=13, leading=18, spaceBefore=14, spaceAfter=6)
_BIG = ParagraphStyle("big", parent=_BODY, fontName="Helvetica-Bold", fontSize=18, leading=22)


def _clean(value: Any) -> str:
    """Text from the network as plain text the fonts of the PDF can draw."""
    return escape(str(value).encode("cp1252", "replace").decode("cp1252"))


def _pct(value: Any, digits: int = 0) -> str:
    return "sem dados" if value is None else f"{value:.{digits}f}%".replace(".", ",")


def _span(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 1440 else f"{minutes // 1440} d {minutes % 1440 // 60} h"


def _table(header: list[str], rows: list[list[Any]], widths: list[float]) -> Table:
    data = [[Paragraph(f"<b>{_clean(h)}</b>", _SMALL) for h in header]] + [[Paragraph(_clean(c), _SMALL) for c in row] for row in rows]
    table = Table(data, colWidths=[w * UNIT for w in widths], repeatRows=1)
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, SOFT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def render(r: dict[str, Any], label: str, client: str, zone: ZoneInfo, details: bool) -> bytes:
    def when(moment: datetime | None) -> str:
        return f"{moment.replace(tzinfo=timezone.utc).astimezone(zone):%d/%m %H:%M}" if moment else "em aberto"

    def period(x: dict) -> str:
        return f"de {when(x['started_at'])} a {when(x['ended_at'])}" if x["ended_at"] else f"em aberto desde {when(x['started_at'])}"

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(SOFT)
        canvas.drawString(18 * mm, 11 * mm, f"Relatório da rede, {label}"[:100])
        canvas.drawRightString(192 * mm, 11 * mm, f"Página {doc.page}")
        canvas.restoreState()

    i = r["incidents"]
    tiles = [
        ("Disponibilidade", _pct(r["availability_pct"], 2), f"meta {_pct(r['availability_goal'], 1)}"),
        ("Incidentes", str(i["total"]), f"{i['critical']} {'crítico' if i['critical'] == 1 else 'críticos'}"),
        ("Links que pedem atenção", str(len(r["critical_links"])) if r["links_measured"] else "sem dados", f"de {len(r['links'])} medidos"),
    ]
    cells = [[[Paragraph(_clean(name), _NOTE), Paragraph(_clean(value), _BIG), Paragraph(_clean(note), _NOTE)] for name, value, note in tiles]]
    panel = Table(cells, colWidths=[58 * UNIT] * 3)
    panel.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.6, LINE), ("LINEABOVE", (0, 0), (-1, 0), 2, ACCENT),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    out = [Paragraph("Relatório da rede", _TITLE), Paragraph(_clean(", ".join(filter(None, [client, label]))), _BODY), Spacer(1, 6 * mm), panel]
    out += [Paragraph("Resumo", _HEAD), *(Paragraph(_clean(text), _BODY) for text in r["story"])]
    if r["measured_since"] and (r["measured_since"] - r["start"]).days >= 1:
        out.append(Paragraph(f"As medições deste período começam em {when(r['measured_since'])}.", _NOTE))
    out.append(Paragraph("Recomendações", _HEAD))
    if r["recommendations"]:
        out.append(_table(["Prioridade", "O que fazer", "Por quê"], [[PRIORITY[x["priority"]], x["title"], x["why"]] for x in r["recommendations"]], [22, 70, 82]))
    else:
        out.append(Paragraph("Nenhuma ação recomendada neste período.", _BODY))
    main = r["incident_list"][:5]
    if main:
        block = [Paragraph("Principais incidentes", _HEAD)]
        for x in main:
            block.append(Paragraph(f"<b>{_clean(x['title'])}</b>", _BODY))
            block.append(Paragraph(_clean(f"{SEVERITY[x['severity']]}, {period(x)}. {x['summary']}"), _SMALL))
            block.append(Spacer(1, 2 * mm))
        out += [KeepTogether(block[:4]), *block[4:]]

    out += [PageBreak(), Paragraph("Anexo técnico", _TITLE)]
    out.append(Paragraph("Disponibilidade por switch", _HEAD))
    rows = [[s["name"] if details else f"Switch {n}", _pct(s["availability_pct"], 2), s["readings"]] for n, s in enumerate(r["switches"], 1)]
    out.append(_table(["Switch", "Disponibilidade", "Verificações"], rows, [94, 40, 40]) if rows else Paragraph("Sem medições.", _BODY))
    out.append(Paragraph("Uso dos links", _HEAD))
    rows = [
        [f"{l['name']} de {l['switch_name']}" if details else f"Link {n}", "entrada" if l["side"] == "in" else "saída", _pct(l["p95_pct"]), _pct(l["peak_pct"]), _pct(l["above_pct"], 1), STATES[l["state"]]]
        for n, l in enumerate(r["links"][:ROWS], 1)
    ]
    out.append(_table(["Link", "Sentido", "p95", "Pico", "Tempo no limite", "Situação"], rows, [66, 20, 18, 18, 26, 26]) if rows else Paragraph("Sem medições.", _BODY))
    out.append(Paragraph("Incidentes", _HEAD))
    rows = [[SEVERITY[x["severity"]], x["title"], when(x["started_at"]), when(x["ended_at"]), _span(x["minutes"])] for x in r["incident_list"][:ROWS]]
    out.append(_table(["Gravidade", "Incidente", "Início", "Fim", "Duração"], rows, [20, 80, 26, 26, 22]) if rows else Paragraph("Nenhum.", _BODY))
    if len(r["incident_list"]) > ROWS:
        out.append(Paragraph(f"Mais {len(r['incident_list']) - ROWS} incidentes não listados.", _NOTE))
    out += [
        Paragraph("Como ler", _HEAD),
        Paragraph(
            "O uso dos links vem dos contadores dos switches. p95 é o valor que não foi passado em 95% do tempo. A origem do tráfego e os indícios de ataque são estimados por "
            "amostragem (sFlow): conversas pequenas podem não aparecer. Um indício de ataque precisa de investigação e não é, sozinho, uma confirmação. Alertas marcados como "
            "esperados ficam fora deste relatório.", _NOTE,
        ),
    ]
    if not details:
        out.append(Paragraph("Endereços e nomes foram omitidos nesta versão.", _NOTE))
    buffer = io.BytesIO()
    title = f"Relatório da rede, {label}"
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=20 * mm, title=title, author=client or "DCTools - Overview").build(
        out, onFirstPage=footer, onLaterPages=footer
    )
    return buffer.getvalue()


def month_pdf(db: Session, month: str, details: bool = True, now: datetime | None = None) -> bytes:
    zone = ZoneInfo(detection_settings(db).timezone)
    start, end = month_range(month, zone)
    s = db.get(NotificationSettings, 1) or NotificationSettings(client_name="", availability_goal=99.0)
    report = build(db, start, end, now or datetime.utcnow(), s.availability_goal, details)
    return render(report, f"{MONTHS[int(month[5:]) - 1]} de {month[:4]}", s.client_name, zone, details)
