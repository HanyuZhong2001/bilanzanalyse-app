"""Regelbasierte, beschreibende Zusammenfassung (kein KI-Aufruf, keine Bewertung)."""
from __future__ import annotations

from .models import FIELD_CATALOG, MODE_LABELS, MODE_TEST, STATUS_AUTO, STATUS_MANUAL, STATUS_MISSING, STATUS_UNCLEAR, AnalysisCase
from .numbers import format_value


def change_text(cur: float, prev: float) -> str:
    diff = cur - prev
    sign = "+" if diff > 0 else ""
    pct = f" ({sign}{format_value(diff / abs(prev) * 100, 1)} %)" if prev else ""
    return f"{sign}{format_value(diff)}{pct}"


def summary_lines(case: AnalysisCase) -> list[str]:
    m = case.meta
    unit = case.unit_label()
    lines: list[str] = []
    lines.append(
        f"Analysefall: {m['company'].value or 'Unternehmen nicht erkannt'} – "
        f"{m['standard'].value or 'Standard unklar'}-{m['statement_type'].value or 'Abschlussart unklar'}, "
        f"Geschäftsjahr {m['fiscal_year'].value or 'unklar'}. Datenquelle: {MODE_LABELS.get(case.mode, case.mode)}."
    )
    c = case.status_counts()
    total = len(case.values)
    if total:
        lines.append(
            f"Von {total} vorgesehenen Rohwerten (Positionen × Jahre) sind {c[STATUS_AUTO]} automatisch übernommen "
            f"und nicht manuell geprüft, {c[STATUS_MANUAL]} manuell geändert, {c[STATUS_UNCLEAR]} unklar und "
            f"{c[STATUS_MISSING]} nicht verfügbar."
        )
    else:
        lines.append("Es liegen noch keine extrahierten Rohwerte vor.")
    years = case.years()
    if len(years) >= 2:
        cur_y, prev_y = years[-1], years[-2]
        for f in FIELD_CATALOG:
            a, b = case.get(f.field_id, cur_y), case.get(f.field_id, prev_y)
            av = a.effective_value if a else None
            bv = b.effective_value if b else None
            if av is not None and bv is not None:
                flag = " Hinweis: mindestens ein Wert ist als unklar markiert." if STATUS_UNCLEAR in (a.status, b.status) else ""
                lines.append(
                    f"{f.name}: {format_value(av)} {unit} ({cur_y}) gegenüber {format_value(bv)} {unit} ({prev_y}); "
                    f"rechnerische Veränderung {change_text(av, bv)}.{flag}"
                )
            elif av is not None:
                lines.append(f"{f.name}: {format_value(av)} {unit} ({cur_y}); Vorjahreswert nicht verfügbar.")
    elif len(years) == 1:
        lines.append(f"Es liegt nur das Jahr {years[0]} vor; ein Zeitvergleich ist nicht möglich.")
    lines.append("Kennzahlen sind noch nicht definiert und werden daher nicht berechnet. "
                 "Die Zusammenfassung enthält keine Ursachenanalyse und kein Krediturteil.")
    if case.mode == MODE_TEST:
        lines.insert(0, "ACHTUNG: Simulierter Testdatensatz – keine echten Unternehmenszahlen.")
    return lines
