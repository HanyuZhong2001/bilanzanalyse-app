"""Gemeinsame Bausteine der Oberfläche (Tabellen, Hinweise, Editor-Deltas)."""
from __future__ import annotations

from html import escape
from typing import Optional

import streamlit as st

from ..calc.structure import Control, Line
from ..fmt import amount
from ..models import MODE_DEMO, MODE_TABLE, MODE_TEST, AnalysisCase


def apply_delta(records: list[dict], delta: dict, columns: list[str]) -> list[dict]:
    """Änderungen eines st.data_editor (edited/added/deleted rows) auf eine Liste anwenden."""
    out = [dict(r) for r in records]
    for idx, changes in delta.get("edited_rows", {}).items():
        i = int(idx)
        if 0 <= i < len(out):
            out[i].update(changes)
    for i in sorted((int(x) for x in delta.get("deleted_rows", [])), reverse=True):
        if 0 <= i < len(out):
            out.pop(i)
    for row in delta.get("added_rows", []):
        out.append({c: row.get(c) for c in columns})
    return out


def show_messages(case: AnalysisCase, limit: int = 8) -> None:
    for level, text in case.messages[-limit:]:
        getattr(st, {"error": "error", "warning": "warning", "success": "success"}.get(level, "info"))(text)


def mode_banner(case: Optional[AnalysisCase]) -> None:
    if case is None:
        return
    if case.mode == MODE_DEMO:
        st.markdown('<div class="ba-demobanner">Demofall adidas 2024 – hinterlegte Beispieldaten. Keine PDF-Extraktion, '
                    'kein API-Aufruf. Berechnet mit demselben Rechenkern wie eigene Berichte.</div>',
                    unsafe_allow_html=True)
    elif case.mode == MODE_TABLE:
        st.markdown('<div class="ba-demobanner">Rohwerte aus Excel-/CSV-Vorlage importiert – keine PDF-Extraktion, '
                    'keine Originalbelege aus dem Bericht.</div>', unsafe_allow_html=True)
    elif case.mode == MODE_TEST:
        st.markdown('<div class="ba-testbanner">TESTDATENSATZ – simulierte Werte eines fiktiven Unternehmens.</div>',
                    unsafe_allow_html=True)


def lines_table(by_year: dict[int, list[Line]], unit: str) -> str:
    """Tabelle für Strukturbilanz-/Überleitungszeilen; Zeilen werden je Jahr über die Bezeichnung zugeordnet."""
    years = sorted(by_year)
    order: list[str] = []
    meta: dict[str, Line] = {}
    for y in years:
        for ln in by_year[y]:
            if ln.label not in meta:
                order.append(ln.label)
                meta[ln.label] = ln
    head = "".join(f"<th>{y}</th>" for y in years)
    body = []
    for label in order:
        ln = meta[label]
        cells, notes = [], []
        for y in years:
            match = next((x for x in by_year[y] if x.label == label), None)
            v = match.amount if match else None
            cells.append(f"<td>{escape(amount(v)) if v is not None else ('' if ln.kind == 'hinweis' else '–')}</td>")
            if match and match.note and match.note not in notes:
                notes.append(match.note)
        if ln.counter:
            notes.append(ln.counter)
        cls = {"summe": "ba-sum", "rest": "ba-rest", "korrektur": "ba-korr", "hinweis": "ba-hint"}.get(ln.kind, "")
        txt = escape(label) + (f'<div class="ba-note">{escape(" · ".join(notes))}</div>' if notes else "")
        body.append(f'<tr class="{cls}"><td>{txt}</td>{"".join(cells)}</tr>')
    return (f'<table class="ba-table"><thead><tr><th>in {escape(unit)}</th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


def controls_table(controls: list[Control]) -> str:
    rows = []
    for c in controls:
        color = {"erfüllt": "#1b7f3b", "nicht erfüllt": "#b00020"}.get(c.state, "#8a94a6")
        diff = "–" if c.diff is None else (f"{c.diff:+.6f}" if c.tolerance < 1e-6 else f"{c.diff:+.1f}").replace(".", ",")
        rows.append(f"<tr><td>{escape(c.name)}{'<div class=ba-note>' + escape(c.note) + '</div>' if c.note else ''}</td>"
                    f"<td>{diff}</td><td>±{str(c.tolerance).replace('.', ',')}</td>"
                    f"<td style='color:{color};font-weight:600'>{c.state}</td></tr>")
    return ('<table class="ba-table"><thead><tr><th>Kontrolle</th><th>Differenz</th><th>Toleranz</th><th>Ergebnis</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def note(text: str) -> None:
    st.markdown(f'<div class="ba-tile-sub">{escape(text)}</div>', unsafe_allow_html=True)
