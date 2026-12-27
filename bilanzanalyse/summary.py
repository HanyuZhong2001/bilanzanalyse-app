"""Regelbasierte, beschreibende Zusammenfassung (kein KI-Aufruf, kein Bonitätsurteil, kein Kreditvotum)."""
from __future__ import annotations

from .calc.engine import AnalysisResult
from .calc.ratios import METRIC_BY_ID
from .fmt import amount, metric_change, metric_value
from .laientexte import tendency_key
from .models import MODE_LABELS, STATUS_AUTO, STATUS_DEMO, STATUS_MANUAL, STATUS_TABLE, STATUS_MISSING, \
    STATUS_UNCLEAR, AnalysisCase


def data_status_line(case: AnalysisCase) -> str:
    c = case.status_counts()
    total = len(case.values)
    if not total:
        return "Es liegen noch keine Rohwerte vor."
    from .workflow import check_counts

    cc = check_counts(case)
    return (f"{total} Rohwerte (Positionen × Jahre): {c.get(STATUS_DEMO, 0)} hinterlegt, {c.get(STATUS_TABLE, 0)} aus Tabelle, {c[STATUS_AUTO]} automatisch "
            f"extrahiert, {c[STATUS_MANUAL]} manuell geändert, {c[STATUS_UNCLEAR]} unklar, {c[STATUS_MISSING]} nicht "
            f"verfügbar. Von {cc.total} vorhandenen Pflichtwerten sind "
            + (f"{cc.single + cc.test} bestätigt" if cc.test else f"{cc.single} einzeln vom Menschen geprüft")
            + (f", {cc.open} noch offen" if cc.open else "") + (f"; {cc.missing} Pflichtwerte fehlen" if cc.missing else "")
            + ".")


def summary_lines(case: AnalysisCase, res: AnalysisResult) -> list[str]:
    m = case.meta
    lines = [
        f"Analysefall: {m['company'].value or 'Unternehmen nicht erkannt'} – {m['standard'].value or 'Standard unklar'}-"
        f"{m['statement_type'].value or 'Abschlussart unklar'}, Geschäftsjahr {m['fiscal_year'].value or 'unklar'}. "
        f"Datenquelle: {MODE_LABELS.get(case.mode, case.mode)}.",
        data_status_line(case),
    ]
    t, t1 = res.t, res.t1
    if t is None:
        return lines
    s, sp = res.structures.get(t), res.splits.get(t)
    unit = case.unit_label()
    if s and s.complete:
        lines.append(f"Strukturbilanz {t}: Summe {amount(s.sbs)} {unit}, bilanzanalytisches Eigenkapital "
                     f"{amount(s.ek)} {unit}, Fremdkapital {amount(s.fk)} {unit}.")
    if sp and sp.a is not None:
        lines.append(f"Erfolgsspaltung {t}: A {amount(sp.pots['A'])}, B {amount(sp.pots['B'])}, "
                     f"C {amount(sp.pots['C'])}, D {amount(sp.pots['D'])} {unit}. {sp.state_label[:1].upper()}{sp.state_label[1:]}.")
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        cur, prev = res.metric(mid, t), res.metric(mid, t1) if t1 else None
        txt = f"{md.name}: {metric_value(cur, short=True)} ({t})"
        if prev is not None:
            txt += (f" gegenüber {metric_value(prev, short=True)} ({t1}); Veränderung {metric_change(cur, prev)}; "
                    f"{tendency_key(cur, prev, md.hypothesis)}")
        if cur and not cur.available:
            txt += f". Grund: {cur.reason}"
        lines.append(txt + ".")
    if res.open_reclass_count():
        lines.append(f"Vorläufig: {res.open_reclass_count()} Umbuchungsvorschlag/-vorschläge sind noch nicht entschieden.")
    for y, groups in res.reserves_open().items():
        lines.append(f"Vorläufig: stille Reserven/Lasten {y} nicht ermittelbar ({', '.join(groups)}); nicht als 0 "
                     "behandelt.")
    lines.append("Diese Zusammenfassung beschreibt rechnerische Ergebnisse. Sie enthält keine Ursachenanalyse, keinen "
                 "Kreditscore und kein Kreditvotum; die fachliche Würdigung erfolgt durch den Menschen.")
    if case.is_test_data:
        lines.insert(0, "ACHTUNG: Simulierter Testdatensatz – keine echten Unternehmenszahlen.")
    return lines
