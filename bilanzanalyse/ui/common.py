"""Gemeinsame Bausteine der Oberfläche (Tabellen, Hinweise, Editor-Deltas)."""
from __future__ import annotations

from html import escape
from typing import Optional

import streamlit as st

from ..calc.structure import Control, Line
from ..fmt import amount, control_texts
from ..models import MODE_TABLE, AnalysisCase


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
    if case.is_demo:
        title = escape((case.demo_info or {}).get("titel") or "Demofall adidas 2024 – hinterlegte Beispieldaten")
        st.markdown(f'<div class="ba-demobanner">{title}. Keine PDF-Extraktion, kein API-Aufruf. Berechnet mit demselben Rechenkern wie eigene Berichte.</div>',
                    unsafe_allow_html=True)
    elif case.mode == MODE_TABLE:
        st.markdown('<div class="ba-demobanner">Rohwerte aus Datei importiert (Excel/CSV/JSON) – keine PDF-Extraktion; '
                    'Fundstelle = Zelle bzw. Pfad der Datei.</div>', unsafe_allow_html=True)
    elif case.is_test_data:
        st.markdown('<div class="ba-testbanner">TESTDATENSATZ – simulierte Werte eines fiktiven Unternehmens.</div>',
                    unsafe_allow_html=True)


def status_card(status: list[tuple[str, str, str]]) -> None:
    """Vier getrennte Angaben: Daten, menschliche Prüfung, Bearbeitung/Freigabe, Betriebsart."""
    colors = {"ok": "#1b7f3b", "offen": "#a15c00", "hinweis": "#6b3fa0"}
    cells = "".join(f'<div style="flex:1 1 170px"><div class="ba-note">{escape(k)}</div>'
                    f'<div style="font-weight:600;color:{colors[c]}">{escape(v)}</div></div>' for k, v, c in status)
    st.markdown(f'<div style="display:flex;flex-wrap:wrap;gap:.8rem">{cells}</div>', unsafe_allow_html=True)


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
            empty = (match.open_text if match else "") or ("" if ln.kind == "hinweis" else "–")
            cells.append(f"<td>{escape(amount(v) if v is not None else empty)}</td>")
            if match and match.note and match.note not in notes:
                notes.append(match.note)
        if ln.counter:
            notes.append(ln.counter)
        cls = {"summe": "ba-sum", "rest": "ba-rest", "korrektur": "ba-korr", "hinweis": "ba-hint"}.get(ln.kind, "")
        txt = escape(label) + (f'<div class="ba-note">{escape(" · ".join(notes))}</div>' if notes else "")
        body.append(f'<tr class="{cls}"><td>{txt}</td>{"".join(cells)}</tr>')
    return (f'<div class="ba-scroll"><table class="ba-table"><thead><tr><th>in {escape(unit)}</th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def controls_table(controls: list[Control]) -> str:
    rows = []
    for c in controls:
        color = {"erfüllt": "#1b7f3b", "nicht erfüllt": "#b00020"}.get(c.state, "#8a94a6")
        diff, tol = control_texts(c)
        rows.append(f"<tr><td>{escape(c.name)}{'<div class=ba-note>' + escape(c.note) + '</div>' if c.note else ''}</td>"
                    f"<td>{diff}</td><td>{tol}</td>"
                    f"<td style='color:{color};font-weight:600'>{c.state}</td></tr>")
    return ('<div class="ba-scroll"><table class="ba-table"><thead><tr><th>Kontrolle</th><th>Differenz</th><th>Toleranz</th><th>Ergebnis</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def note(text: str) -> None:
    st.markdown(f'<div class="ba-tile-sub">{escape(text)}</div>', unsafe_allow_html=True)
