"""Vollständiger PDF-Analysebericht (ReportLab).

Verwendet dieselben Ergebnisobjekte (`AnalysisResult`) wie die Oberfläche. Enthält alle Abschnitte:
Rahmen, Zusammenfassung, Strukturbilanz mit Überleitung, Erfolgsspaltung mit Register, Kennzahlen mit
Formeln und Eingängen, ROI-Baum, Branchenvergleich, Würdigung, Rohdaten mit Belegen, Änderungen,
Datenlücken und Methodik. Kein API-Aufruf.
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
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .calc.engine import AnalysisResult, analyze
from .calc.ratios import METRIC_BY_ID, PLANNED
from .fields import extraction_fields
from .fmt import amount, metric_change, metric_value, node_value
from .industry import compare, distance_text, load_datasets, year_note
from .laientexte import TEXT_STATUS, lay_view
from .methods import POT_LABELS, POT_NOTE
from .models import (
    AVAILABILITY_LABELS,
    MODE_DEMO,
    MODE_LABELS,
    MODE_TABLE,
    MODE_TEST,
    QUAL_SECTIONS,
    STATUS_COLORS,
    STATUS_MISSING,
    STATUS_SHORT,
    STATUS_UNCLEAR,
    AnalysisCase,
)
from .definitions import METHODOLOGY, OPEN_POINTS
from .workflow import checklist_items, provisional_reasons, unconfirmed, values_to_confirm
from .summary import summary_lines
from .trace import build_trace

BLUE = colors.HexColor("#1f3fbf")
LIGHT = colors.HexColor("#eef2fb")
REST = colors.HexColor("#fff4e5")

# Helvetica (WinAnsi) kennt Umlaute, ß, €, –, ×, Ø, aber keine Pfeile/Sonderzeichen -> ersetzen
_REPL = {"−": "-", "↑": "steigend", "↓": "fallend", "○": "neutral", "⚠": "(!)", "≥": ">=", "≤": "<=", "→": "->",
         "✎": "", "≈": "ca.", "Σ": "Summe", " ": " ", " ": " "}


def _t(text) -> str:
    s = "" if text is None else str(text)
    for a, b in _REPL.items():
        s = s.replace(a, b)
    return s


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], textColor=BLUE, alignment=TA_LEFT, fontSize=20),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], textColor=BLUE, spaceBefore=10),
        "h3": ParagraphStyle("h3", parent=ss["Heading3"], textColor=BLUE, spaceBefore=6, fontSize=10.5),
        "body": ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.2, leading=12),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontSize=7.4, leading=9.2),
        "smallb": ParagraphStyle("sb", parent=ss["BodyText"], fontSize=7.4, leading=9.2, fontName="Helvetica-Bold"),
        "warn": ParagraphStyle("w", parent=ss["BodyText"], fontSize=9.6, textColor=colors.HexColor("#b00020"),
                               leading=12.5),
    }


S = _styles()


def _p(text, style="small"):
    return Paragraph(escape(_t(text)), S[style] if isinstance(style, str) else style)


def _table(data, col_widths, header_rows=1, extra=None):
    data = [[_p(c, "smallb") if r < header_rows and isinstance(c, str) else (_p(c) if isinstance(c, str) else c)
             for c in row] for r, row in enumerate(data)]
    t = Table(data, colWidths=col_widths, repeatRows=header_rows)
    style = [
        ("BACKGROUND", (0, 0), (-1, header_rows - 1), LIGHT),
        ("LINEBELOW", (0, header_rows - 1), (-1, header_rows - 1), 0.8, BLUE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, header_rows), (-1, -1), 0.25, colors.HexColor("#c9d1e6")),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    style += extra or []
    t.setStyle(TableStyle(style))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#555555"))
    canvas.drawString(1.8 * cm, 1.1 * cm, _t(getattr(doc, "_ba_footer", "Bilanzanalyse")))
    canvas.drawRightString(A4[0] - 1.8 * cm, 1.1 * cm, f"Seite {doc.page}")
    canvas.restoreState()


def _lines_rows(by_year: dict, years: list[int]):
    order, meta = [], {}
    for y in years:
        for ln in by_year[y]:
            if ln.label not in meta:
                order.append(ln.label)
                meta[ln.label] = ln
    rows, rest = [], []
    for label in order:
        ln = meta[label]
        notes, vals = [], []
        for y in years:
            m = next((x for x in by_year[y] if x.label == label), None)
            vals.append(amount(m.amount) if m and m.amount is not None else ("" if ln.kind == "hinweis" else "–"))
            if m and m.note and m.note not in notes:
                notes.append(m.note)
        if ln.counter:
            notes.append(ln.counter)
        style = "smallb" if ln.kind == "summe" else "small"
        rows.append([_p(("   " if ln.kind == "korrektur" else "") + label, style), *[_p(v, style) for v in vals],
                     _p(" · ".join(notes))])
        if ln.kind == "rest":
            rest.append(len(rows))
    return rows, rest


def _controls(controls, W):
    rows = [["Kontrolle", "Differenz", "Toleranz", "Ergebnis"]]
    extra = []
    for c in controls:
        diff = "–" if c.diff is None else (f"{c.diff:+.6f}" if c.tolerance < 1e-6 else f"{c.diff:+.1f}").replace(".", ",")
        rows.append([c.name + (f" ({c.note})" if c.note else ""), diff, f"±{c.tolerance:g}".replace(".", ","), c.state])
        col = {"erfüllt": "#1b7f3b", "nicht erfüllt": "#b00020"}.get(c.state, "#555555")
        extra.append(("TEXTCOLOR", (3, len(rows) - 1), (3, len(rows) - 1), colors.HexColor(col)))
    if len(rows) == 1:
        rows.append(["Keine Kontrollen durchführbar.", "", "", ""])
    return _table(rows, [W - 6.4 * cm, 2 * cm, 1.8 * cm, 2.6 * cm], extra=extra)


def build_pdf(case: AnalysisCase, res: AnalysisResult | None = None) -> bytes:
    res = res or analyze(case)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.7 * cm, title="Bilanzanalyse – Analysebericht", author="Bilanzanalyse-App",
                            subject=case.meta["company"].value or "Analysefall")
    reasons = provisional_reasons(case, res)
    provisional = bool(reasons)
    wf = case.workflow
    doc._ba_footer = ("Bilanzanalyse – Analysevorschlag zur fachlichen Prüfung" + (" – VORLÄUFIG" if provisional else "")
                      + f" – Status: {wf.status}"
                      + (" – DEMOFALL (hinterlegte Beispieldaten)" if case.mode == MODE_DEMO else "")
                      + " – kein Kreditvotum")
    W = A4[0] - 3.6 * cm
    unit = case.unit_label()
    years = res.years
    story = []
    ap = story.append

    # ---------------- Deckblatt ----------------
    ap(_p("Bilanzanalyse – Analysebericht", "title"))
    ap(_p(f"{case.meta['company'].value or 'Unternehmen unklar'} · Geschäftsjahr {res.t or '?'} · erstellt am "
          f"{datetime.now().strftime('%d.%m.%Y %H:%M')} · Analysefall {case.case_id}", "body"))
    ap(Spacer(1, 6))
    if case.mode == MODE_DEMO:
        ap(_p("Demofall adidas 2024 – hinterlegte Beispieldaten. Die Werte wurden nicht aus einem PDF extrahiert; "
              "Umbuchungen und Branchenwahl sind dokumentierte Beispielzuordnungen.", "warn"))
    if case.mode == MODE_TABLE:
        ap(_p("Rohwerte aus einer Excel-/CSV-Vorlage importiert (keine PDF-Extraktion, keine Originalbelege aus dem "
              "Bericht).", "warn"))
    if case.mode == MODE_TEST:
        ap(_p("ACHTUNG: SIMULIERTER TESTDATENSATZ eines fiktiven Unternehmens – keine echten Zahlen.", "warn"))
    if provisional:
        ap(_p("VORLÄUFIG: " + "; ".join(reasons) + ".", "warn"))
    ap(_p(f"Freigabe (Vier-Augen-Prinzip): Status {wf.status} · bearbeitende Person {wf.editor or '–'} · prüfende "
          f"Person {wf.reviewer or '–'}" + (f" · freigegeben am {wf.released_at[:16].replace('T', ' ')}"
                                            if wf.released_at else "") + ".", "body"))
    ap(_p("Dieser Bericht ist ein Analysevorschlag zur fachlichen Prüfung aus Kreditgebersicht. Er enthält keinen "
          "Kreditscore und kein Kreditvotum. Die technische Fundstellenprüfung ersetzt keine fachliche Prüfung. Alle "
          "Bilanzgrößen sind Jahresendwerte (keine Durchschnittswerte).", "body"))
    ap(_p(f"Methodenprofil: {res.profile.name} (Formelversion {res.profile.formula_version}). {res.profile.status_note}"))

    # ---------------- 1 Rahmen ----------------
    ap(_p("1. Analysefall und Berichtsrahmen", "h2"))
    rows = [["Angabe", "Wert", "Herkunft", "Sicherheit"],
            ["Datenquelle", MODE_LABELS.get(case.mode, case.mode), case.model_used or "–", ""]]
    for d in case.documents:
        rows.append([f"Dokument ({d.role})", d.filename, f"SHA-256 {(d.doc_hash or '')[:16]}…",
                     f"{d.page_count} Seiten" if d.page_count else ""])
    for mf in case.meta.values():
        rows.append([mf.label, mf.value or "nicht erkannt", mf.source,
                     ("unsicher – bitte prüfen" if mf.uncertain else "erkannt") + (f". {mf.note}" if mf.note else "")])
    ap(_table(rows, [3.4 * cm, 5 * cm, 4 * cm, W - 12.4 * cm]))
    if case.selected_pages or case.note_pages:
        ap(_p(f"Geprüfte Abschnitte: Haupttabellen PDF-Seiten {', '.join(map(str, case.selected_pages)) or '–'}; "
              f"Anhang PDF-Seiten {', '.join(map(str, case.note_pages)) or '–'} (Auswahl per Textsuche über alle Seiten)."))
    if case.extraction_log:
        info0 = case.extraction_log[0].get("info") or {}
        ap(_p(f"Extraktion: {len(case.extraction_log)} Stufenläufe, Provider {info0.get('provider', '–')}"
              f" ({info0.get('base_url', '–')}), Modell {case.model_used or '–'}, Prompt "
              f"{info0.get('prompt_version', '–')}" + (f", Format {info0['format_version']}" if info0.get(
                  "format_version") else "") + "."))
    todo = values_to_confirm(case)
    ap(_p(f"Prüfstatus: {len(todo) - len(unconfirmed(case))} von {len(todo)} Pflichtwerten wurden vom Menschen anhand der "
          "Fundstelle geprüft und übernommen."))

    # ---------------- 2 Zusammenfassung ----------------
    ap(_p("2. Beschreibende Zusammenfassung (regelbasiert)", "h2"))
    for line in summary_lines(case, res):
        ap(_p("– " + line, "body"))

    if res.t is None or not case.values:
        ap(_p("Keine Rohwerte – weitere Abschnitte entfallen.", "body"))
        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        return buf.getvalue()
    ycols = [str(y) for y in years]
    wy = 2.0 * cm

    # ---------------- 3 Strukturbilanz ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p(f"3. Strukturbilanz ({unit})", "h2"))
    for title, attr in (("Aktiva", "aktiva_lines"), ("Passiva", "passiva_lines"),
                        ("Überleitung Eigenkapital (berichtet -> bilanzanalytisch)", "bridge_lines")):
        ap(_p(title, "h3"))
        body, rest = _lines_rows({y: getattr(res.structures[y], attr) for y in years}, years)
        ap(_table([["Position", *ycols, "Hinweis / Gegenbuchung"]] + body,
                  [6.2 * cm] + [wy] * len(years) + [W - 6.2 * cm - wy * len(years)],
                  extra=[("BACKGROUND", (0, r), (-1, r), REST) for r in rest]))
    for y in years:
        s = res.structures[y]
        for a in s.assumptions:
            ap(_p(f"Annahme: {a}"))
        for n in s.notes:
            ap(_p(f"Hinweis: {n}"))
        for k, why in s.missing.items():
            ap(_p(f"{k} {y} nicht berechenbar: {why}"))
    ap(_p("Stille Reserven und Lasten bei Finanzinstrumenten (Pflichtschritt)", "h3"))
    rows = [["Jahr", "Gruppe", "Buchwert", "Zeitwert", "Reserve/Last", "Status / Hinweis"]]
    for y in years:
        for it in res.structures[y].reserve_items:
            rows.append([str(y), it.label, amount(it.book), amount(it.fair),
                         amount(it.amount) if it.amount is not None else "–", f"{it.state}. {it.note}"])
    ap(_table(rows, [1.1 * cm, 5 * cm, 1.8 * cm, 1.8 * cm, 2 * cm, W - 11.7 * cm]))
    ap(_p("Kontrollen", "h3"))
    ap(_controls([c for y in years for c in res.structures[y].controls], W))

    # ---------------- 4 Erfolgsspaltung ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p(f"4. Erfolgsspaltung A/B/C/D ({unit})", "h2"))
    ap(_p(POT_NOTE + " Kein „adjusted EBIT“ als Topf A."))
    rows = [["Topf", *ycols]]
    for pot in "ABCD":
        rows.append([POT_LABELS[pot], *[amount(res.splits[y].pots.get(pot)) for y in years]])
    rows.append(["Ergebnis vor Steuern laut GuV", *[amount(res.splits[y].ebt) for y in years]])
    ap(_table(rows, [W - wy * len(years)] + [wy] * len(years)))
    for y in years:
        sp = res.splits[y]
        ap(_p(f"{y}: A-Ausgangswert Betriebsergebnis {amount(sp.a_reported)}; B = {sp.b_source or 'nicht ermittelbar'}; "
              f"Betriebsleistung (bereinigt) {amount(sp.betriebsleistung)}; Betriebsaufwand (Restgröße) "
              f"{amount(sp.betriebsaufwand)}. {sp.state_label}."))
        for d in sp.deviations:
            ap(_p(d))
    ap(_p("Umbuchungsregister", "h3"))
    rows = [["ID", "Jahr", "Sachverhalt", "Von", "Nach", "Betrag", "Status", "Begründung / Beleg", "wirksam"]]
    for y in years:
        for e in res.splits[y].entries:
            rc = e.rc
            rows.append([rc.rid, str(rc.year), rc.issue + (" (mehrdeutig)" if rc.ambiguous else ""), rc.from_pot,
                         e.to_pot, amount(e.amount, 1) if e.amount is not None else "–", rc.status,
                         " · ".join(x for x in (rc.reason, rc.evidence,
                                                f"Gruppe {rc.overlap_group}" if rc.overlap_group else "") if x),
                         ("ja" if e.applied else "nein") + (f" – {e.note}" if e.note else "")])
    if len(rows) == 1:
        rows.append(["–", "", "Keine Umbuchungen erfasst.", "", "", "", "", "", ""])
    ap(_table(rows, [1.6 * cm, 1 * cm, 3.6 * cm, .8 * cm, .8 * cm, 1.3 * cm, 1.8 * cm, W - 13.5 * cm, 2.6 * cm]))
    ap(_p("Kontrollen", "h3"))
    ap(_controls([c for y in years for c in res.splits[y].controls], W))

    # ---------------- 5 Kennzahlen ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p("5. Kennzahlen und Zeitvergleich", "h2"))
    ap(_p("Quoten in %, Veränderungen in Prozentpunkten (PP), E1 als Faktor. „(!)“ = nicht wie üblich interpretierbar. "
          "Zeitvergleich und Branchenvergleich nach der Arbeitshypothese (grün = verbessert bzw. besser als die Branche, "
          "rot = das Gegenteil). Alle Bilanzgrößen als Jahresendwerte, keine Durchschnittswerte."))
    comps = {c.metric_id: c for c in compare(res, case.industry_dataset) if c.year == res.t}
    rows = [["Kennung", "Kennzahl", *ycols, "Veränderung", "Zeitvergleich", "Branche"]]
    extra = []
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        cur, prev = res.metric(mid, res.t), res.metric(mid, res.t1) if res.t1 else None
        lv = lay_view(mid, res, case.meta["company"].value or "", comps.get(mid))
        rows.append([md.code, md.name, *[metric_value(res.metric(mid, y), short=True) for y in years],
                     metric_change(cur, prev), lv.tendency, lv.branch_judgement or "–"])
        r = len(rows) - 1
        extra += [("TEXTCOLOR", (3 + len(years), r), (3 + len(years), r), colors.HexColor(lv.color)),
                  ("TEXTCOLOR", (4 + len(years), r), (4 + len(years), r), colors.HexColor(lv.branch_color))]
    fixed = 1.4 * cm + 2.4 * cm + 2.6 * cm + 3.4 * cm + 2.2 * cm * len(years)
    ap(_table(rows, [1.4 * cm, W - fixed] + [2.2 * cm] * len(years) + [2.4 * cm, 2.6 * cm, 3.4 * cm], extra=extra))
    ap(_p("In Alltagssprache", "h3"))
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        ap(_p(f"{md.code} {md.name}: " + lay_view(mid, res, case.meta["company"].value or "", comps.get(mid)).sentence,
              "body"))
    ap(_p(f"Textbausteine: {TEXT_STATUS}; ohne KI aus den Werten des Berichts gebildet."))
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        ap(CondPageBreak(3.5 * cm))
        ap(_p(f"{md.code} {md.name}", "h3"))
        ap(_p(f"Formel: {md.formula} · Basis: {md.basis} · Hypothese: {md.hypothesis} · Quelle: {md.source}. "
              f"{md.explanation}"))
        rows = [["Jahr", "Ergebnis", "Eingänge", "Einschränkungen / Grund"]]
        for y in years:
            r = res.metric(mid, y)
            ops = "; ".join(f"{o.label} = " + ("fehlt" if o.value is None else
                                                amount(o.value, 0 if abs(o.value) >= 100 else 3)) for o in r.operands)
            lim = " ".join(x for x in ([r.reason] if not r.available else []) + [r.variant, r.interpretation_note]
                           + r.warnings if x)
            rows.append([str(y), metric_value(r), ops, lim or "–"])
        ap(_table(rows, [1.2 * cm, 3 * cm, W - 10.2 * cm, 6 * cm]))
        tv = build_trace(case, res, mid)
        ap(_p(f"Definitionsquelle: {tv.header['Definitionsquelle']}. Status: {tv.header['Bestätigungsstatus']}."))
        if tv.terms:
            trows = [["Abgeleitete Größe", "Definition (Formelblatt bzw. Arbeitsregel)", *ycols, "Status"]]
            for tt in tv.terms:
                trows.append([tt.term.name, tt.term.formula, *[tt.values.get(y, "") for y in years], tt.term.status])
            ap(_table(trows, [3.6 * cm, W - 3.6 * cm - 2.2 * cm * len(years) - 3.6 * cm] + [2.2 * cm] * len(years)
                      + [3.6 * cm]))
        if tv.open_points:
            ap(_p("Hinweise für Prüfer: " + "; ".join(o.title for o in tv.open_points) + " (siehe Abschnitt 12)."))
    ap(_p(f"Formelversion {res.profile.formula_version}, Profil {res.profile.profile_id}. Rohwerte mit Quelle und Beleg "
          "stehen in Abschnitt 9."))

    # ---------------- 6 ROI ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p("6. ROI-Kennzahlensystem", "h2"))
    ap(_p("ROI = (A / Umsatz) × (Umsatz / SBS) = (A / EK) × (EK / SBS) = A / SBS mit Jahresendwerten. A/EK ist eine "
          "Baumgröße und nicht E8. Restgrößen sind gekennzeichnet; keine Ampel für absolute Größen."))
    rows = [["Ebene / Größe", *ycols, "Art", "Formel / Hinweis"]]
    extra = []
    parents = {n.node_id: n.parent for n in res.roi[res.t].nodes}

    def depth(nid):
        d = 0
        while parents.get(nid):
            nid = parents[nid]
            d += 1
        return d

    for n in res.roi[res.t].nodes:
        vals = [node_value(m.value, m.unit) if (m := res.roi[y].get(n.node_id)) else "–" for y in years]
        rows.append(["   " * depth(n.node_id) + n.label, *vals, n.kind,
                     " · ".join(x for x in (n.formula, n.note) if x)])
        if n.kind == "rest":
            extra.append(("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), REST))
    ap(_table(rows, [6 * cm] + [wy] * len(years) + [1.6 * cm, W - 7.6 * cm - wy * len(years)], extra=extra))
    for x in res.roi[res.t].notes:
        ap(_p(x))
    ap(_controls([c for y in years for c in res.roi[y].controls], W))

    # ---------------- 7 Branche ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p("7. Branchenvergleich", "h2"))
    ds = load_datasets().get(case.industry_dataset or "")
    if ds is None:
        ap(_p("Kein Branchendatensatz gewählt – Branchenvergleich nicht verfügbar.", "body"))
    else:
        m = ds.meta
        ap(_p(f"Datensatz: {ds.label}. {m['publikation']}, Ausgabe {m['ausgabe']}, {m['seite_tabelle']}; Branche "
              f"{m['branche']} ({m['wz_code']}), {m['groessenklasse']}, {m['rechtsform']}, {m['statistik']}, Datenbasis "
              f"{m['datenbasis']}. Prüfstatus: {m['pruefstatus']}. {m['pruefnotiz']} Quelle: {m['quelle_url']}"))
        note = year_note(res, case.industry_dataset)
        if note:
            ap(_p(note, "warn"))
        if not case.industry_confirmed:
            ap(_p("Die Vergleichsbranche ist noch nicht vom Menschen bestätigt.", "warn"))
        rows = [["Kurskennzahl", "Unternehmen", "Branche", "Branchenjahr", "Abstand", "Vergleich", "Wichtigste Einschränkung"]]
        for c in compare(res, case.industry_dataset):
            if c.year != res.t:
                continue
            md = METRIC_BY_ID[c.metric_id]
            rows.append([f"{md.code} {md.name}", metric_value(c.company, short=True),
                         (c.ref.printed + (" %" if c.ref.unit == "%" else "")) if c.ref else "nicht verfügbar",
                         str(c.ref.year) if c.ref else "–", distance_text(c), c.judgement or "–",
                         c.limits[0] if c.limits else ""])
        ap(_table(rows, [3.8 * cm, 2 * cm, 1.6 * cm, 1.5 * cm, 1.7 * cm, 2.4 * cm, W - 13 * cm]))
        ap(_p("Abstand = Unternehmen − Branche; „besser/schlechter“ nach der Arbeitshypothese der Kennzahl, ohne Schwellen. "
              "Bundesbank-Werte beruhen auf HGB-Einzelabschlüssen deutscher Unternehmen (gewogene Durchschnitte); das "
              "Unternehmen berichtet einen IFRS-Konzernabschluss."))

    # ---------------- 8 Qualitativ ----------------
    ap(CondPageBreak(5 * cm))
    ap(_p("8. Bewertung der Ergebnisse und Würdigung (menschliche Eingaben)", "h2"))
    for sec, title in QUAL_SECTIONS:
        ap(_p(title, "h3"))
        entries = case.qualitative.get(sec, [])
        if not entries:
            ap(_p("Keine Eingaben – Abschnitt offen."))
            continue
        rows = [["Aussage", "Beleg", "Seite", "Status"]]
        for e in entries:
            rows.append([e.get("Aussage") or "", e.get("Beleg (optional)") or "", str(e.get("Seite (optional)") or ""),
                         e.get("Status") or ""])
        ap(_table(rows, [W - 9 * cm, 5 * cm, 1.4 * cm, 2.6 * cm]))

    # ---------------- 9 Rohdaten ----------------
    ap(CondPageBreak(6 * cm))
    ap(_p(f"9. Rohdaten mit Quellen ({unit}; Beträge je Aktie und Stückzahlen in eigener Einheit)", "h2"))
    rows = [["Position", "Jahr", "Wert", "Original", "Verfügbarkeit", "Status / geprüft", "Quelle / Beleg"]]
    extra = []
    order = {f.field_id: i for i, f in enumerate(extraction_fields())}
    for v in sorted(case.values, key=lambda v: (order.get(v.field_id, 999), -(v.fiscal_year or 0))):
        src = []
        if v.pdf_page:
            src.append(f"PDF-S. {v.pdf_page}" + (f" (gedr. {v.printed_page})" if v.printed_page else ""))
        elif v.printed_page:
            src.append(f"gedr. S. {v.printed_page}")
        if v.label_original:
            src.append(f"„{v.label_original}“")
        if v.evidence_check and v.pdf_page:
            src.append(v.evidence_check)
        if v.note:
            src.append(v.note)
        if v.correction_reason:
            src.append(f"Korrekturgrund: {v.correction_reason}")
        is_amount = not v.fdef or v.fdef.is_amount
        rows.append([v.field_name, str(v.fiscal_year),
                     "–" if v.effective_value is None else amount(v.effective_value, 0 if is_amount else 3),
                     (v.value_as_printed or "") if v.corrected_value is not None else "",
                     AVAILABILITY_LABELS.get(v.availability, v.availability)
                     + (f" ({v.contained_in})" if v.contained_in else ""),
                     STATUS_SHORT.get(v.status, v.status) + (f" · geprüft ({v.confirmed_by or '–'})" if v.confirmed
                                                             else ""), "; ".join(src) or v.source])
        extra.append(("TEXTCOLOR", (5, len(rows) - 1), (5, len(rows) - 1), colors.HexColor(STATUS_COLORS[v.status])))
    ap(_table(rows, [4 * cm, 1 * cm, 1.7 * cm, 1.5 * cm, 2.4 * cm, 1.9 * cm, W - 12.5 * cm], extra=extra))
    ap(_p("„automatisch“ = von der KI extrahiert; „hinterlegt“ = Demofall-Beispieldaten; „manuell geändert“ = Korrektur "
          "(Spalte Original = gedruckter Wert); „geprüft“ = vom Menschen anhand der Fundstelle bestätigt; „nicht "
          "verfügbar“ = kein Wert, nicht 0."))

    # ---------------- 10/11 Änderungen und Lücken ----------------
    ap(CondPageBreak(4 * cm))
    ap(_p("10. Manuelle Änderungen und Entscheidungen", "h2"))
    if not case.change_log:
        ap(_p("Keine manuellen Änderungen protokolliert.", "body"))
    else:
        rows = [["Zeit", "Gegenstand", "Jahr", "Original", "alt", "neu", "Grund"]]
        for c in case.change_log:
            rows.append([str(c.get(k) if c.get(k) is not None else "") for k in
                         ("zeit", "feld", "jahr", "original", "alt", "neu", "grund")])
        ap(_table(rows, [3 * cm, 4 * cm, 1 * cm, 1.6 * cm, 1.6 * cm, 2.2 * cm, W - 13.4 * cm]))
    ap(_p("11. Datenlücken und unklare Werte (Analysejahre)", "h2"))
    gaps = [v for v in case.values if v.status in (STATUS_MISSING, STATUS_UNCLEAR) and v.fiscal_year in years]
    if not gaps:
        ap(_p("Keine Lücken in den Analysejahren.", "body"))
    else:
        rows = [["Position / Jahr", "Status", "Hinweis"]]
        for v in gaps:
            rows.append([f"{v.field_name} {v.fiscal_year}", STATUS_SHORT[v.status], v.note or "–"])
        ap(_table(rows, [5 * cm, 2.4 * cm, W - 7.4 * cm]))

    # ---------------- 12 Methodik ----------------
    ap(CondPageBreak(5 * cm))
    ap(_p("12. Methodik und bewusste Entscheidungen", "h2"))
    rows = [["Thema", "Festlegung", "Begründung", "Status"]]
    for m in METHODOLOGY:
        rows.append([m.topic, m.rule, m.reason, m.status])
    ap(_table(rows, [3 * cm, W - 10.4 * cm, 4.6 * cm, 2.8 * cm]))
    ap(_p("Hinweise für Prüfer (Quellenlage und Arbeitsregeln)", "h3"))
    rows = [["Thema", "Vorgehen der App", "Fundstellen", "Status"]]
    for op in OPEN_POINTS.values():
        rows.append([op.title, op.summary, op.sources, op.status])
    ap(_table(rows, [3.4 * cm, W - 11 * cm, 4.6 * cm, 3 * cm]))
    ap(_p("Nicht umgesetzt (nur Katalog): " + ", ".join(f"{c} {n}" for c, n, _ in PLANNED) + "."))
    ap(_p("Nicht Bestandteil: Kreditscore, Kreditvotum, HGB-Analyse, Währungsumrechnung."))

    # ---------------- 13 Prüfung und Freigabe ----------------
    ap(CondPageBreak(4 * cm))
    ap(_p("13. Prüfung und Freigabe (Vier-Augen-Prinzip)", "h2"))
    ap(_p(f"Status {wf.status}; bearbeitende Person {wf.editor or '–'}; prüfende Person {wf.reviewer or '–'}"
          + (f"; freigegeben am {wf.released_at[:16].replace('T', ' ')}" if wf.released_at else "") + ".", "body"))
    rows = [["Prüfpunkt", "erledigt"]]
    for key, label in checklist_items(case, res):
        rows.append([label, "ja" if wf.checklist.get(key) else "nein"])
    ap(_table(rows, [W - 2.2 * cm, 2.2 * cm]))
    if wf.history:
        rows = [["Zeit", "Aktion", "Person", "Notiz"]]
        for h in wf.history:
            rows.append([h.get("zeit", ""), h.get("aktion", ""), h.get("person", ""), h.get("notiz", "")])
        ap(_table(rows, [3 * cm, 3.4 * cm, 3 * cm, W - 9.4 * cm]))

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
