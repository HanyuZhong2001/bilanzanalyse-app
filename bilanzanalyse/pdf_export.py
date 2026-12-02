"""PDF-Analysebericht (Export der Anwendung) mit ReportLab.

Enthält Berichtsrahmen, Rohdaten mit Quellen und Status, manuelle Änderungen,
Kennzahlen-Platzhalter, Datenlücken und eine regelbasierte Zusammenfassung.
"""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import metrics as mx
from .models import (
    FIELD_CATALOG,
    MODE_LABELS,
    MODE_TEST,
    STATUS_COLORS,
    STATUS_MISSING,
    STATUS_SHORT,
    AnalysisCase,
)
from .numbers import format_value
from .summary import summary_lines

BLUE = colors.HexColor("#1f3fbf")
LIGHT = colors.HexColor("#eef2fb")


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], textColor=BLUE, alignment=TA_LEFT, fontSize=20),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], textColor=BLUE, spaceBefore=10),
        "body": ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=12.5),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontSize=7.5, leading=9.5),
        "warn": ParagraphStyle("w", parent=ss["BodyText"], fontSize=10, textColor=colors.HexColor("#b00020"),
                               leading=13),
    }


def _p(text, style):
    return Paragraph(escape(str(text)) if text is not None else "", style)


def _table(data, col_widths, header_rows=1, zebra=True):
    t = Table(data, colWidths=col_widths, repeatRows=header_rows)
    style = [
        ("BACKGROUND", (0, 0), (-1, header_rows - 1), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, header_rows - 1), colors.white),
        ("FONTNAME", (0, 0), (-1, header_rows - 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d1e6")),
    ]
    if zebra:
        for r in range(header_rows, len(data)):
            if (r - header_rows) % 2 == 1:
                style.append(("BACKGROUND", (0, r), (-1, r), LIGHT))
    t.setStyle(TableStyle(style))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#555555"))
    canvas.drawString(2 * cm, 1.2 * cm, "Bilanzanalyse – Export der Anwendung (Iteration 1). Automatisch übernommene "
                                        "Werte sind nicht manuell geprüft.")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Seite {doc.page}")
    canvas.restoreState()


def build_pdf(case: AnalysisCase) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.8 * cm,
                            bottomMargin=1.8 * cm, title="Bilanzanalyse – Analysebericht",
                            author="Bilanzanalyse-App", subject=case.meta["company"].value or "Analysefall")
    width = A4[0] - 3.6 * cm
    story = []

    story.append(_p("Bilanzanalyse – Analysebericht", st["title"]))
    story.append(_p(f"Erstellt am {datetime.now().strftime('%d.%m.%Y %H:%M')} · Analysefall {case.case_id}", st["small"]))
    story.append(Spacer(1, 6))
    if case.mode == MODE_TEST:
        story.append(_p("ACHTUNG: Dieser Bericht beruht auf einem SIMULIERTEN TESTDATENSATZ eines fiktiven "
                        "Unternehmens. Die Zahlen stammen nicht aus einem Geschäftsbericht.", st["warn"]))
    story.append(_p("Hinweis: Automatisch extrahierte Werte wurden ohne manuelle Einzelprüfung übernommen. "
                    "Die technische Fundstellenprüfung (Abgleich mit dem PDF-Text) ersetzt keine fachliche Prüfung. "
                    "Kennzahlen sind noch nicht definiert und werden nicht berechnet.", st["body"]))

    # Berichtsrahmen
    story.append(_p("1. Analysefall und Berichtsrahmen", st["h2"]))
    rows = [["Angabe", "Wert", "Herkunft", "Sicherheit"]]
    rows.append([_p("Dokument", st["small"]), _p(case.filename, st["small"]), _p("Upload", st["small"]),
                 _p(f"{case.page_count} PDF-Seiten" if case.page_count else "–", st["small"])])
    rows.append([_p("Datenquelle", st["small"]), _p(MODE_LABELS.get(case.mode, case.mode), st["small"]),
                 _p(case.model_used or "–", st["small"]), _p("", st["small"])])
    for mf in case.meta.values():
        rows.append([_p(mf.label, st["small"]), _p(mf.value or "nicht erkannt", st["small"]),
                     _p(mf.source, st["small"]),
                     _p(("unsicher – bitte prüfen" if mf.uncertain else "erkannt") + (f". {mf.note}" if mf.note else ""),
                        st["small"])])
    story.append(_table(rows, [3.3 * cm, 4.6 * cm, 3.8 * cm, width - 11.7 * cm]))
    if case.selected_pages:
        story.append(Spacer(1, 4))
        story.append(_p("Für die Extraktion ausgewählte PDF-Seiten (nach Textsuche über alle Seiten): "
                        + ", ".join(str(p) for p in case.selected_pages), st["small"]))

    # Zusammenfassung
    story.append(_p("2. Beschreibende Zusammenfassung (regelbasiert)", st["h2"]))
    for line in summary_lines(case):
        story.append(_p("– " + line, st["body"]))

    # Rohdaten
    story.append(_p(f"3. Rohdaten ({case.unit_label()})", st["h2"]))
    years = sorted(case.years(), reverse=True)
    if not case.values:
        story.append(_p("Keine Rohdaten vorhanden.", st["body"]))
    else:
        rows = [["Position", "Jahr", "Wert", "Original", "Status", "Quelle"]]
        status_rows = []
        for f in FIELD_CATALOG:
            for y in years:
                v = case.get(f.field_id, y)
                if v is None:
                    continue
                src = []
                if v.pdf_page:
                    src.append(f"PDF-S. {v.pdf_page}" + (f" (gedr. {v.printed_page})" if v.printed_page else ""))
                if v.label_original:
                    src.append(f"„{v.label_original}“")
                if v.evidence_check and v.pdf_page:
                    src.append(v.evidence_check)
                if not src:
                    src.append(v.source)
                rows.append([
                    _p(f.name, st["small"]), str(y), _p(format_value(v.effective_value), st["small"]),
                    _p(format_value(v.value_original) if v.corrected_value is not None else "", st["small"]),
                    _p(STATUS_SHORT.get(v.status, v.status), st["small"]),
                    _p("; ".join(src), st["small"]),
                ])
                status_rows.append((len(rows) - 1, v.status))
        t = _table(rows, [3.6 * cm, 1.2 * cm, 2.2 * cm, 2.0 * cm, 2.4 * cm, width - 11.4 * cm])
        t.setStyle(TableStyle([("TEXTCOLOR", (4, r), (4, r), colors.HexColor(STATUS_COLORS[s])) for r, s in status_rows]))
        story.append(t)
        story.append(Spacer(1, 3))
        story.append(_p("Status: „automatisch“ = automatisch extrahiert, nicht manuell geprüft; „manuell geändert“ = "
                        "durch Nutzer korrigiert (Spalte Original zeigt den extrahierten Wert); „unklar“ = Zuordnung oder "
                        "Fundstelle unsicher; „nicht verfügbar“ = kein Wert, nicht als 0 behandelt.", st["small"]))

    # Belege
    with_evidence = [v for v in case.values if v.evidence]
    if with_evidence:
        story.append(_p("4. Belegtexte", st["h2"]))
        rows = [["Position / Jahr", "Seite", "Belegtext (aus dem PDF-Text)"]]
        for v in with_evidence:
            rows.append([_p(f"{v.field_name} {v.fiscal_year}", st["small"]), str(v.pdf_page or "–"),
                         _p(v.evidence, st["small"])])
        story.append(_table(rows, [4.2 * cm, 1.4 * cm, width - 5.6 * cm]))

    # Manuelle Änderungen
    story.append(_p("5. Manuelle Änderungen", st["h2"]))
    changed = [v for v in case.values if v.corrected_value is not None]
    if not changed:
        story.append(_p("Keine manuellen Änderungen vorgenommen.", st["body"]))
    else:
        rows = [["Position / Jahr", "Original", "Korrektur", "Grund", "Zeitpunkt"]]
        for v in changed:
            rows.append([_p(f"{v.field_name} {v.fiscal_year}", st["small"]), _p(format_value(v.value_original), st["small"]),
                         _p(format_value(v.corrected_value), st["small"]), _p(v.correction_reason or "–", st["small"]),
                         _p(v.corrected_at or "", st["small"])])
        story.append(_table(rows, [4.2 * cm, 2.4 * cm, 2.4 * cm, width - 12.2 * cm, 3.2 * cm]))

    # Datenlücken
    story.append(_p("6. Datenlücken und unklare Werte", st["h2"]))
    gaps = [v for v in case.values if v.status in (STATUS_MISSING, "unklar")]
    if not gaps:
        story.append(_p("Keine Datenlücken unter den vorgesehenen Rohpositionen.", st["body"]))
    else:
        rows = [["Position / Jahr", "Status", "Hinweis"]]
        for v in gaps:
            rows.append([_p(f"{v.field_name} {v.fiscal_year}", st["small"]), _p(STATUS_SHORT[v.status], st["small"]),
                         _p(v.note or "–", st["small"])])
        story.append(_table(rows, [4.6 * cm, 2.6 * cm, width - 7.2 * cm]))

    # Kennzahlen
    story.append(_p("7. Kennzahlen (Platzhalter)", st["h2"]))
    story.append(_p("Die Kennzahlennamen sind vorläufige Beispiele und kein verbindlicher Katalog. Es werden keine "
                    "Werte berechnet, solange keine Berechnungsregel beschlossen ist.", st["body"]))
    rows = [["Bereich", "Kennzahl", "Ergebnis", "Erklärung"]]
    latest = case.latest_year()
    for m in mx.METRICS:
        res = mx.evaluate(m, case, latest)
        result_txt = format_value(res.value, 2) if res.value is not None else res.status
        rows.append([_p(m.area, st["small"]), _p(m.name + (" (Beispielname)" if m.is_example_name else ""), st["small"]),
                     _p(result_txt, st["small"]), _p(m.explanation, st["small"])])
    story.append(_table(rows, [3.0 * cm, 4.0 * cm, 4.6 * cm, width - 11.6 * cm]))

    # Datenaufbereitung
    if case.prep_notes or case.planned_adjustments:
        story.append(_p("8. Notizen zur Datenaufbereitung (keine automatische Anpassung)", st["h2"]))
        if case.prep_notes:
            story.append(_p(case.prep_notes, st["body"]))
        if case.planned_adjustments:
            rows = [["Position", "Vorgesehene Anpassung", "Begründung"]]
            for a in case.planned_adjustments:
                rows.append([_p(a.get("Position", ""), st["small"]), _p(a.get("Vorgesehene Anpassung", ""), st["small"]),
                             _p(a.get("Begründung", ""), st["small"])])
            story.append(_table(rows, [4.5 * cm, 6 * cm, width - 10.5 * cm]))

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
