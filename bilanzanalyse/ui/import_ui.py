"""Einheitlicher Datei-Upload (PDF, Excel, CSV, JSON) und Prüfung der Zuordnung bei Unternehmensdateien.

Die Dateiart wird am Inhalt erkannt. Unternehmensdateien (Excel, CSV, Rohdaten-JSON) werden erst nach der vom Menschen
bestätigten Zuordnung zu einem Analysefall; ein laufender Fall wird nur nach ausdrücklicher Zustimmung ersetzt.
"""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Callable, Optional

import pandas as pd
import streamlit as st

from ..case_io import ImportProblem, export_case, import_case
from ..fields import FIELD_BY_ID, SCOPE_CORE, extraction_fields
from ..models import MODE_DEMO, MODE_TEST, AnalysisCase
from ..pdf_reader import file_hash
from ..source_import import (
    CHOICE_NA,
    CHOICE_NOTSEP,
    KIND_CASE_JSON,
    KIND_LABELS,
    KIND_PDF,
    KIND_TEMPLATE,
    SUPPORTED_TEXT,
    MapEntry,
    RawSource,
    SourceProblem,
    build_case,
    cell_text,
    detect_kind,
    items_of,
    read_source,
    relevant_tables,
    suggest_mapping,
)
from ..state import bump_editor, get_case, set_case
from ..table_import import TEMPLATE_NAME, TableProblem, first_year_guess, import_table, template_csv, template_xlsx

PENDING = "pending_import"
UPLOAD_KEY = "source_upload"
NEXT_STEP = {
    KIND_PDF: "Die KI liest die Pflichtfelder aus; danach prüfen Sie jeden Wert anhand der Fundstelle.",
    KIND_TEMPLATE: "Die Werte werden über die Feldkennungen der Vorlage übernommen; danach prüfen Sie jeden Wert.",
    KIND_CASE_JSON: "Der gespeicherte Stand (Werte, Prüfungen, Umbuchungen, Freigabestatus) wird wiederhergestellt und neu "
                    "berechnet. Ein Freigabestatus wird nur übernommen, wenn seine Voraussetzungen erfüllt sind.",
}
MAPPING_STEP = ("Die Datei enthält Rohdaten, keinen geprüften Analysefall. Im nächsten Schritt prüfen Sie, welche Position "
                "zu welchem Feld gehört.")


def in_progress(case: Optional[AnalysisCase]) -> bool:
    """Fall mit eigener Arbeit – darf nicht ohne Hinweis ersetzt werden."""
    return case is not None and (case.mode not in (MODE_DEMO, MODE_TEST) or bool(case.change_log)
                                 or bool(case.workflow.history))


def confirm_replace(key: str) -> bool:
    """True, wenn kein laufender Fall ersetzt wird oder der Mensch zustimmt. Bietet vorher die JSON-Sicherung an."""
    case = get_case()
    if not in_progress(case):
        return True
    name = case.meta["company"].value or case.filename
    st.warning(f"Es ist ein Fall in Bearbeitung („{name}“, Status: {case.workflow.status}). Er wird vollständig ersetzt; "
               "Werte und Entscheidungen werden nicht übernommen. Sichern Sie den Stand bei Bedarf vorher als JSON.")
    c1, c2 = st.columns(2)
    c1.download_button("Aktuellen Fall als JSON sichern", export_case(case), key=f"{key}_backup",
                       file_name=f"Bilanzanalyse_Sicherung_{datetime.now():%Y%m%d_%H%M}.json", mime="application/json")
    return c2.checkbox("Aktuellen Fall ersetzen", key=f"{key}_ok")


def _detect(data: bytes, name: str) -> tuple[Optional[str], str]:
    h = file_hash(data)
    cached = st.session_state.get("upload_kind")
    if cached and cached[0] == h:
        return cached[1], cached[2]
    try:
        kind, err = detect_kind(data, name), ""
    except SourceProblem as exc:
        kind, err = None, str(exc)
    st.session_state["upload_kind"] = (h, kind, err)
    return kind, err


def upload_block(start_pdf: Callable[[bytes, str], None]) -> None:
    """Ein Upload-Feld für alle Dateiarten."""
    up = st.file_uploader("Datei auswählen (PDF, Excel, CSV oder JSON)", type=["pdf", "xlsx", "xlsm", "xls", "csv", "txt",
                                                                              "json"], key=UPLOAD_KEY)
    st.caption(SUPPORTED_TEXT + " Die Dateiart wird automatisch erkannt.")
    if up is not None:
        data = up.getvalue()
        kind, err = _detect(data, up.name)
        if kind is None:
            st.error(err)
        else:
            st.info(f"Erkannt: **{KIND_LABELS[kind]}**. {NEXT_STEP.get(kind, MAPPING_STEP)}",
                    icon=":material/description:")
            label = {KIND_PDF: "Analyse starten", KIND_TEMPLATE: "Vorlage importieren",
                     KIND_CASE_JSON: "Analysefall laden"}.get(kind, "Positionen zuordnen")
            needs_ok = kind in (KIND_PDF, KIND_TEMPLATE, KIND_CASE_JSON)  # die Zuordnung ersetzt noch nichts
            ok = confirm_replace("upload") if needs_ok else True
            if st.button(label, type="primary", key="btn_start", disabled=not ok):
                _run(kind, data, up.name, start_pdf)
    if st.session_state.get("upload_error"):
        st.error(st.session_state["upload_error"])


def _run(kind: str, data: bytes, name: str, start_pdf: Callable[[bytes, str], None]) -> None:
    st.session_state.pop("upload_error", None)
    try:
        if kind == KIND_PDF:
            start_pdf(data, name)
        elif kind == KIND_CASE_JSON:
            set_case(import_case(data), None)
        elif kind == KIND_TEMPLATE:
            out = import_table(data, name)
            for w in out.warnings[:20]:
                out.case.messages.append(("warning", w))
            set_case(out.case, None)
        else:
            with st.spinner("Tabellen und Positionen werden gelesen …"):
                begin_mapping(read_source(data, name, kind))
            st.rerun()
    except (SourceProblem, TableProblem, ImportProblem) as exc:
        st.session_state["upload_error"] = str(exc)
        st.rerun()
    if not st.session_state.get("upload_error"):
        st.session_state.pop(PENDING, None)
        st.session_state["show_upload"] = False
    st.rerun()


def template_block(case: Optional[AnalysisCase]) -> None:
    with st.expander("Vorlage der App herunterladen (optional)"):
        st.caption("Für Fälle ohne verwertbare Datei. Leere Zellen gelten als fehlend (nicht 0). Die ausgefüllte Vorlage "
                   "wird über dasselbe Upload-Feld geladen.")
        yrs = first_year_guess(case)
        d1, d2 = st.columns(2)
        d1.download_button("Vorlage als Excel (.xlsx)", template_xlsx(yrs), file_name=f"{TEMPLATE_NAME}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="tpl_xlsx")
        d2.download_button("Vorlage als CSV (;)", template_csv(yrs), file_name=f"{TEMPLATE_NAME}.csv", mime="text/csv",
                           key="tpl_csv")


# --------------------------------------------------------------------------- Zuordnung
FRAME_CHOICES = {
    "standard": ("Rechnungslegungsstandard", ["IFRS", "HGB"]),
    "statement_type": ("Abschlussart", ["Konzernabschluss", "Einzelabschluss"]),
    "pl_method": ("GuV-Verfahren", ["Umsatzkostenverfahren", "Gesamtkostenverfahren"]),
    "unit": ("Einheit der Beträge", ["Mio.", "Tsd.", "Mrd.", "Einheiten"]),
}


def begin_mapping(src: RawSource) -> None:
    years = src.years()
    fy = int(src.hints["fiscal_year"]) if str(src.hints.get("fiscal_year", "")).isdigit() else (years[-1] if years else None)
    p = {"src": src, "overrides": {}, "fy": fy, "mapping": {}, "reasons": {}, "tables": []}
    st.session_state[PENDING] = p
    _resuggest(p)


def _resuggest(p: dict) -> None:
    items = items_of(p["src"], p["overrides"])
    sug = suggest_mapping(items, p["fy"]) if p["fy"] else {}
    p["reasons"] = {k: (s.certainty, s.reason) for k, s in sug.items()}
    p["mapping"] = {k: MapEntry(s.item_id) for k, s in sug.items() if s.item_id}
    p["tables"] = relevant_tables(p["src"], sug)
    bump_editor()


def _on_map_edit(key: str, field_ids: list[str], by_text: dict[str, str]) -> None:
    p = st.session_state.get(PENDING)
    if not p:
        return
    for idx, ch in st.session_state.get(key, {}).get("edited_rows", {}).items():
        m = p["mapping"].setdefault(field_ids[int(idx)], MapEntry())
        if "Position in der Datei ✎" in ch:
            m.item_id = by_text.get(ch["Position in der Datei ✎"] or "")
            m.choice = "" if m.item_id else m.choice
        if "+ weitere Position ✎" in ch:
            m.extra_id = by_text.get(ch["+ weitere Position ✎"] or "")
        if "Festlegung ✎" in ch:
            m.choice = ch["Festlegung ✎"] or ""
            if m.choice:
                m.item_id = m.extra_id = None
        p["reasons"][field_ids[int(idx)]] = ("vom Menschen gewählt", "")
    bump_editor()


def _on_year_edit(key: str, cols: list[tuple[str, str]]) -> None:
    p = st.session_state.get(PENDING)
    for idx, ch in st.session_state.get(key, {}).get("edited_rows", {}).items():
        if "Jahr ✎" in ch:
            y = ch["Jahr ✎"]
            p["overrides"][cols[int(idx)]] = int(y) if y else None
    _resuggest(p)


def mapping_card() -> bool:
    """Zuordnungsmaske; True, solange eine Zuordnung offen ist."""
    p = st.session_state.get(PENDING)
    if not p:
        return False
    src: RawSource = p["src"]
    rev = st.session_state.get("editor_rev", 0)
    with st.container(key="card_mapping"):
        st.markdown("#### Zuordnung prüfen")
        st.write(f"**{escape(src.filename)}** – {KIND_LABELS[src.kind]}. Die Vorschläge beruhen auf festen "
                 "Bezeichnungsregeln (keine KI). Bitte jede Zuordnung prüfen und bei Bedarf ändern. Nicht zugeordnete "
                 "Felder gelten als **fehlend (nicht 0)**. Die Beträge prüfen Sie danach einzeln.")
        for n in src.notes:
            st.caption(n)
        frame = _frame_inputs(p)
        _year_editor(p, rev)
        usable = [t for t in src.tables if not t.excluded]
        names = {t.table_id: f"{t.name} ({t.statement}{': ' + t.title.splitlines()[-1][:60] if t.title and t.title != t.name else ''})"
                 for t in usable}
        chosen = st.multiselect("Tabellen, aus denen Positionen wählbar sind", list(names), default=p["tables"],
                                format_func=lambda x: names[x], key=f"map_tables_{rev}",
                                help="Weitere Anhangtabellen hier ergänzen, wenn eine Position fehlt.")
        if chosen != p["tables"]:
            p["tables"] = chosen
        items = items_of(src, p["overrides"])
        used = {x for m in p["mapping"].values() for x in (m.item_id, m.extra_id) if x}
        fy = p["fy"]
        years = (fy, fy - 1) if fy else ()
        text_of: dict[str, str] = {}
        by_text: dict[str, str] = {}
        for it in items:
            if it.table_id in chosen or it.item_id in used:
                txt = it.display(years)
                while txt in by_text:
                    txt += " "
                text_of[it.item_id], by_text[txt] = txt, it.item_id
        fields = extraction_fields()
        rows = []
        for f in fields:
            m = p["mapping"].get(f.field_id) or MapEntry()
            cert, why = p["reasons"].get(f.field_id, ("kein Vorschlag", ""))
            rows.append({"Feld": f.name, "Pflicht": "ja" if f.scope == SCOPE_CORE else "",
                         "Position in der Datei ✎": text_of.get(m.item_id or ""),
                         "+ weitere Position ✎": text_of.get(m.extra_id or ""), "Festlegung ✎": m.choice or None,
                         "Vorschlag": cert, "Hinweis": why})
        opts = list(by_text)
        key = f"map_editor_{rev}"
        ids = [f.field_id for f in fields]
        st.data_editor(
            pd.DataFrame(rows), key=key, hide_index=True, width="stretch", height=520,
            disabled=["Feld", "Pflicht", "Vorschlag", "Hinweis"], on_change=_on_map_edit, args=(key, ids, by_text),
            column_config={
                "Feld": st.column_config.TextColumn(width="medium"),
                "Pflicht": st.column_config.TextColumn(width="small"),
                "Position in der Datei ✎": st.column_config.SelectboxColumn(options=opts, width="large"),
                "+ weitere Position ✎": st.column_config.SelectboxColumn(
                    options=opts, width="medium", help="Wird durch festen Code addiert, z. B. zwei Bilanzzeilen."),
                "Festlegung ✎": st.column_config.SelectboxColumn(options=[CHOICE_NA, CHOICE_NOTSEP], width="medium"),
            })
        open_core = [FIELD_BY_ID[i].name for i in ids if FIELD_BY_ID[i].scope == SCOPE_CORE
                     and not (p["mapping"].get(i) and (p["mapping"][i].item_id or p["mapping"][i].choice))]
        if open_core:
            with st.expander(f"{len(open_core)} Pflichtfelder ohne Zuordnung (gelten als fehlend)"):
                st.write("; ".join(open_core))
        dash = st.radio("Strich („–“) in der Datei bedeutet", ["noch offen – in Schritt 1 je Wert festlegen",
                                                                "0 (kein Betrag vorhanden)"], key="map_dash",
                        help="Ein Strich kann „kein Betrag“ oder „nicht vorhanden“ bedeuten. Leere Zellen gelten immer als "
                             "fehlend.")
        ok = confirm_replace("map")
        need = [lab for k, lab in (("fiscal_year", "Geschäftsjahr"), ("unit", "Einheit"), ("currency", "Währung"))
                if not frame.get(k)]
        if need:
            st.warning("Bitte zuerst angeben: " + ", ".join(need))
        c1, c2 = st.columns(2)
        if c1.button("Zuordnung bestätigen und Rohwerte übernehmen", type="primary", key="btn_map_apply",
                     disabled=bool(need) or not ok):
            try:
                case = build_case(src, items, p["mapping"], frame, dash_is_zero=dash.startswith("0"))
                set_case(case, None)
                st.session_state.pop(PENDING, None)
                st.session_state["show_upload"] = False
                st.rerun()
            except SourceProblem as exc:
                st.error(str(exc))
        if c2.button("Abbrechen", key="btn_map_cancel"):
            st.session_state.pop(PENDING, None)
            st.rerun()
    return True


def _frame_inputs(p: dict) -> dict[str, str]:
    src: RawSource = p["src"]
    out: dict[str, str] = {}
    c1, c2, c3 = st.columns(3)
    out["company"] = c1.text_input("Unternehmen", value=src.hints.get("company", ""), key="map_company").strip()
    years = sorted({c.year for t in src.tables if not t.excluded for c in t.columns if c.year}
                   | {y for y in p["overrides"].values() if y}, reverse=True)
    if years:
        fy = c2.selectbox("Geschäftsjahr", years, index=years.index(p["fy"]) if p["fy"] in years else 0, key="map_fy")
        if fy != p["fy"]:
            p["fy"] = fy
            _resuggest(p)
            st.rerun()
        out["fiscal_year"] = str(fy)
    out["currency"] = c3.text_input("Währung (z. B. EUR)", value=src.hints.get("currency", ""), key="map_currency",
                                    max_chars=3).strip().upper()
    for col, (key, (label, opts)) in zip(st.columns(4), FRAME_CHOICES.items()):
        hint = next((o for o in opts if o.lower() == str(src.hints.get(key, "")).strip().lower()), None)
        out[key] = col.selectbox(label, opts, index=opts.index(hint) if hint else None, key=f"map_{key}",
                                 placeholder="bitte wählen") or ""
    return out


def _year_editor(p: dict, rev: int) -> None:
    src: RawSource = p["src"]
    rows, cols = [], []
    unknown = False
    for t in src.tables:
        if t.excluded:
            continue
        for c in t.columns:
            y = p["overrides"].get((t.table_id, c.col_id), c.year)
            unknown |= y is None
            sample = next((f"{r.label[:40]} = {cell_text(r.cells[c.col_id].raw)}" for r in t.rows
                           if c.col_id in r.cells and cell_text(r.cells[c.col_id].raw)), "")
            rows.append({"Tabelle": t.name, "Spalte": c.header, "Jahr ✎": y, "Beispiel": sample})
            cols.append((t.table_id, c.col_id))
    if unknown:
        st.warning("Für mindestens eine Spalte wurde kein Jahr erkannt. Bitte unter „Spalten und Jahre“ ergänzen – Spalten "
                   "ohne Jahr werden nicht verwendet.")
    with st.expander("Spalten und Jahre prüfen", expanded=unknown):
        key = f"map_years_{rev}"
        st.data_editor(pd.DataFrame(rows), key=key, hide_index=True, width="stretch", disabled=["Tabelle", "Spalte",
                                                                                              "Beispiel"],
                       column_config={"Jahr ✎": st.column_config.NumberColumn(format="%d", min_value=1990, max_value=2100,
                                                                             step=1)},
                       on_change=_on_year_edit, args=(key, cols))
