"""Die sechs Seiten der Anwendung."""
from __future__ import annotations

from html import escape
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st

from .. import config
from .. import metrics as mx
from ..models import (
    FIELD_BY_ID,
    FIELD_CATALOG,
    META_KEYS,
    MODE_AI,
    MODE_FRAME_ONLY,
    MODE_LABELS,
    MODE_TEST,
    STATUS_COLORS,
    STATUS_LABELS,
    STATUS_MANUAL,
    STATUS_MISSING,
    STATUS_SHORT,
    STATUS_UNCLEAR,
    AnalysisCase,
)
from ..numbers import format_value
from ..pdf_export import build_pdf
from ..pdf_reader import PdfProblem, file_hash
from ..pipeline import can_extract, new_case_from_pdf, run_ai_extraction
from ..state import apply_correction, clear_case, get_case, get_doc, set_case
from ..summary import change_text, summary_lines
from ..testdata import build_test_case
from .style import chip, dot, status_legend, test_banner

PAGES: dict[str, st.Page] = {}


def build_pages() -> dict[str, st.Page]:
    PAGES.update({
        "report": st.Page(page_report, title="Bericht und Einstellungen", icon=":material/upload_file:", url_path="bericht", default=True),
        "data": st.Page(page_data, title="Daten und Korrekturen", icon=":material/table_edit:", url_path="daten"),
        "prep": st.Page(page_prep, title="Datenaufbereitung", icon=":material/tune:", url_path="aufbereitung"),
        "overview": st.Page(page_overview, title="Analyseübersicht", icon=":material/dashboard:", url_path="uebersicht"),
        "metrics": st.Page(page_metrics, title="Kennzahlen und Vergleiche", icon=":material/bar_chart:", url_path="kennzahlen"),
        "export": st.Page(page_export, title="Bericht und Export", icon=":material/picture_as_pdf:", url_path="export"),
    })
    return PAGES


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------
def _require_case() -> Optional[AnalysisCase]:
    case = get_case()
    if case is None:
        with st.container(key="card_nocase"):
            st.info("Noch kein Analysefall vorhanden. Bitte zuerst einen Geschäftsbericht hochladen und die Analyse starten.")
            st.page_link(PAGES["report"], label="Zu „Bericht und Einstellungen“", icon=":material/arrow_forward:")
        return None
    test_banner(case)
    return case


def _show_messages(case: AnalysisCase, limit: int = 8) -> None:
    for level, text in case.messages[-limit:]:
        getattr(st, {"error": "error", "warning": "warning", "success": "success"}.get(level, "info"))(text)


def _raw_long_df(case: AnalysisCase, field_ids: list[str]) -> pd.DataFrame:
    rows = []
    for fid in field_ids:
        for y in case.years():
            v = case.get(fid, y)
            if v is not None and v.effective_value is not None:
                rows.append({"Position": FIELD_BY_ID[fid].name, "Jahr": str(y), "Wert": v.effective_value,
                             "Status": STATUS_SHORT[v.status]})
    return pd.DataFrame(rows)


def raw_chart(case: AnalysisCase, field_ids: list[str], height: int = 220, key: str = "") -> None:
    """Balkendiagramm nur mit verfügbaren Werten. Keine Bewertungsfarben."""
    df = _raw_long_df(case, field_ids)
    if df.empty:
        st.markdown('<div class="ba-placeholder">Keine Werte verfügbar – Diagramm entfällt.</div>', unsafe_allow_html=True)
        return
    unit = case.unit_label()
    chart = (
        alt.Chart(df)
        .mark_bar(color="#2f6fdf", cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("Jahr:N", title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Wert:Q", title=unit),
            xOffset=alt.XOffset("Position:N") if len(field_ids) > 1 else alt.Undefined,
            color=alt.Color("Position:N", legend=alt.Legend(orient="bottom", title=None),
                            scale=alt.Scale(range=["#2f6fdf", "#9db7f0", "#1f3fbf"])) if len(field_ids) > 1 else alt.Undefined,
            tooltip=["Position", "Jahr", alt.Tooltip("Wert:Q", format=",.1f"), "Status"],
        )
        .properties(height=height)
    )
    st.altair_chart(chart, width="stretch", key=f"chart_{key}" if key else None)
    if df["Jahr"].nunique() == 1:
        st.caption("Nur ein Jahr verfügbar – kein Vorjahresvergleich.")


def raw_table_html(case: AnalysisCase, field_ids: Optional[list[str]] = None) -> str:
    years = case.years()
    fids = field_ids or [f.field_id for f in FIELD_CATALOG]
    head = "".join(f"<th>{y}</th>" for y in years)
    body = []
    for fid in fids:
        cells = []
        for y in years:
            v = case.get(fid, y)
            if v is None:
                cells.append("<td>–</td>")
            else:
                txt = format_value(v.effective_value) if v.effective_value is not None else "n. v."
                cells.append(f"<td>{escape(txt)}{dot(v.status)}</td>")
        body.append(f"<tr><td>{escape(FIELD_BY_ID[fid].name)}</td>{''.join(cells)}</tr>")
    return (f'<table class="ba-table"><thead><tr><th>in {escape(case.unit_label())}</th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


def _apply_delta(records: list[dict], delta: dict, columns: list[str]) -> list[dict]:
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
        out.append({c: row.get(c, "") for c in columns})
    return out


# --------------------------------------------------------------------------
# 1. Bericht und Einstellungen
# --------------------------------------------------------------------------
def _start_analysis(data: bytes, filename: str) -> None:
    try:
        with st.spinner("PDF wird vollständig gelesen und der Berichtsrahmen erkannt …"):
            case, doc = new_case_from_pdf(data, filename)
    except PdfProblem as exc:
        st.session_state["upload_error"] = str(exc)
        return
    st.session_state.pop("upload_error", None)
    set_case(case, doc)  # alter Analysefall wird vollständig ersetzt
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("warning", msg))
        return
    if not config.api_key():
        case.messages.append(("warning", "Berichtsrahmen erkannt, aber keine Werte extrahiert: Für die KI-Extraktion "
                                         "fehlt ANTHROPIC_API_KEY (siehe Hinweis oben)."))
        return
    with st.spinner(f"KI-Extraktion läuft ({len(case.selected_pages)} Seiten an {config.model_id()}) …"):
        run_ai_extraction(case, doc)


def page_report() -> None:
    case = get_case()
    st.title("Bericht und Einstellungen")
    test_banner(case)

    api = config.api_status()
    with st.container(key="card_api"):
        st.markdown("#### KI-Zugang")
        if api["api_key_set"]:
            st.success(f"KI-Extraktion ist konfiguriert. Modell: `{api['model']}` · Effort: `{api['effort']}`")
        else:
            st.warning(
                "KI-Extraktion nicht konfiguriert: **ANTHROPIC_API_KEY** fehlt. Die App funktioniert trotzdem: "
                "PDF lesen, Berichtsrahmen erkennen, Testdatensatz, Korrekturen und PDF-Export. "
                "Eintragen lokal in `.streamlit/secrets.toml` (Vorlage: `.streamlit/secrets.toml.example`) "
                "bzw. in der Streamlit Community Cloud unter *App settings → Secrets*."
            )
        st.caption("Datenschutz: Beim Start der KI-Extraktion wird der Text der automatisch ausgewählten Abschlussseiten "
                   "(nicht das ganze PDF) an den konfigurierten Anbieter Anthropic (Claude API) übertragen.")

    with st.container(key="card_upload"):
        st.markdown("#### A. Geschäftsbericht hochladen und Analyse starten")
        uploaded = st.file_uploader("Geschäftsbericht als PDF (textbasiert)", type=["pdf"], key="pdf_upload")
        new_doc = False
        if uploaded is not None:
            data = uploaded.getvalue()
            new_doc = case is None or case.doc_hash != file_hash(data)
            if case is not None and new_doc:
                st.info("Ein anderes Dokument ist ausgewählt. „Analyse starten“ legt einen **neuen** Analysefall an; "
                        "Werte und Korrekturen des bisherigen Falls werden nicht übernommen.")
        label = "Analyse starten" if (uploaded is None or new_doc) else "Analyse für dieses Dokument neu starten"
        start = st.button(label, type="primary", disabled=uploaded is None, key="btn_start",
                          help="Liest das PDF, erkennt den Berichtsrahmen und startet – falls konfiguriert – genau "
                               "einen KI-Extraktionsaufruf. Ein Neustart verwirft vorhandene Korrekturen.")
        if start and uploaded is not None:
            _start_analysis(uploaded.getvalue(), uploaded.name)
            st.rerun()  # Seitenleiste und Hinweise mit dem neuen Fall neu aufbauen (kein erneuter API-Aufruf)
        if st.session_state.get("upload_error"):
            st.error(st.session_state["upload_error"])

        with st.expander("Technischer Testdatensatz (simuliert, ohne PDF)"):
            st.write("Lädt frei gewählte Werte eines fiktiven Unternehmens, um Oberfläche, Korrekturen und Export ohne "
                     "API-Zugang zu testen. Der Datensatz ist überall als TESTDATENSATZ gekennzeichnet.")
            if st.button("Testdatensatz laden", key="btn_test"):
                set_case(build_test_case(), None)
                st.session_state.pop("upload_error", None)
                st.rerun()

    if case is None:
        return

    with st.container(key="card_status"):
        st.markdown("#### Bearbeitungsstatus")
        c1, c2, c3 = st.columns([2, 1, 1])
        c1.markdown(f"**Datenquelle:** {escape(MODE_LABELS.get(case.mode, case.mode))}  \n"
                    f"**Dokument:** {escape(case.filename)}" + (f" ({case.page_count} PDF-Seiten)" if case.page_count else ""))
        c2.metric("KI-Aufrufe in diesem Fall", case.extraction_runs)
        c3.metric("Rohwerte", len(case.values))
        counts = case.status_counts()
        st.markdown(" ".join(chip(s, f"{STATUS_SHORT[s]}: {n}") for s, n in counts.items()), unsafe_allow_html=True)
        _show_messages(case)
        doc = get_doc()
        if case.mode == MODE_FRAME_ONLY and doc is not None and config.api_key() and can_extract(case)[0]:
            if st.button("KI-Extraktion für dieses Dokument starten", key="btn_extract_now"):
                with st.spinner("KI-Extraktion läuft …"):
                    run_ai_extraction(case, doc)
                st.rerun()
        if case.values:
            st.markdown("**Weiter ohne Korrektur:**")
            l1, l2, l3 = st.columns(3)
            l1.page_link(PAGES["overview"], label="Analyseübersicht", icon=":material/dashboard:")
            l2.page_link(PAGES["data"], label="Daten ansehen/korrigieren (optional)", icon=":material/table_edit:")
            l3.page_link(PAGES["export"], label="PDF-Bericht herunterladen", icon=":material/picture_as_pdf:")
        if st.button("Analysefall schließen", key="btn_close"):
            clear_case()
            st.rerun()

    with st.container(key="card_frame"):
        st.markdown("#### B. Erkannter Berichtsrahmen")
        st.caption("Unsichere Angaben sind markiert und können hier korrigiert werden. Korrekturen gelten als manuell.")
        rows = []
        for key, label in META_KEYS:
            mf = case.meta[key]
            rows.append({"Angabe": label, "Wert": mf.value or "", "Sicherheit": "unsicher" if mf.uncertain else "erkannt",
                         "Herkunft": mf.source, "Hinweis": mf.note})
        df = pd.DataFrame(rows)
        rev = st.session_state.get("editor_rev", 0)
        edited = st.data_editor(
            df, key=f"meta_editor_{case.case_id}_{rev}", hide_index=True, width="stretch",
            disabled=["Angabe", "Sicherheit", "Herkunft", "Hinweis"],
            column_config={"Wert": st.column_config.TextColumn("Wert (bearbeitbar)"),
                           "Hinweis": st.column_config.TextColumn(width="large")},
        )
        changed = False
        for (key, _), new in zip(META_KEYS, edited["Wert"].tolist()):
            mf = case.meta[key]
            new = (new or "").strip() or None
            if new != (mf.value or None):
                mf.value, mf.source, mf.uncertain = new, "manuell", new is None
                mf.note = "Manuell gesetzt."
                changed = True
        if changed:
            st.session_state["editor_rev"] = rev + 1
            st.rerun()
        if case.meta["standard"].value == "HGB" or case.meta["statement_type"].value == "Einzelabschluss":
            st.warning("HGB-/Einzelabschlüsse werden in dieser Version nicht analysiert.")

    if case.page_selection_info:
        with st.expander(f"Seitenauswahl für die Extraktion ({len(case.selected_pages)} von {case.page_count} Seiten)"):
            st.caption("Alle Seiten wurden per Textsuche nach Titeln und typischen Zeilen der Konzern-Abschlussbestandteile "
                       "bewertet. Nur die gewählten Seiten werden an die KI übertragen.")
            doc = get_doc()
            st.dataframe(pd.DataFrame([{
                "PDF-Seite": r["pdf_page"],
                "gedruckte Seite": (doc.printed_label(r["pdf_page"]) if doc else None) or "–",
                "vermuteter Inhalt": r["statement"],
                "Punktzahl": r["score"] if r["score"] is not None else "Folgeseite",
            } for r in case.page_selection_info]), hide_index=True, width="stretch")


# --------------------------------------------------------------------------
# 2. Daten und Korrekturen
# --------------------------------------------------------------------------
EDIT_COLS = ["Korrigierter Wert", "Korrekturgrund"]


def _on_values_edit(editor_key: str, value_keys: list[str]) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    by_key = {v.key: v for v in case.values}
    for idx, changes in delta.get("edited_rows", {}).items():
        v = by_key.get(value_keys[int(idx)])
        if v is None:
            continue
        new_val = changes.get("Korrigierter Wert", v.corrected_value)
        if isinstance(new_val, float) and pd.isna(new_val):
            new_val = None
        reason = changes.get("Korrekturgrund", v.correction_reason)
        apply_correction(case, v, None if new_val is None else float(new_val), reason or "")
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


def page_data() -> None:
    st.title("Daten und Korrekturen")
    case = _require_case()
    if case is None:
        return
    with st.container(key="card_data"):
        st.markdown(f"#### Extrahierte Rohwerte ({escape(case.unit_label())})")
        st.write("Alle extrahierten Werte sind bereits übernommen. Eine Bestätigung ist **nicht** erforderlich – diese "
                 "Ansicht kann vollständig übersprungen werden. Tragen Sie nur bei erkannten Fehlern einen korrigierten "
                 "Wert ein; der Originalwert bleibt erhalten. Leeren des Feldes nimmt die Korrektur zurück.")
        status_legend()
        if not case.values:
            st.info("Für diesen Analysefall wurden noch keine Werte extrahiert.")
            st.page_link(PAGES["report"], label="Zu „Bericht und Einstellungen“", icon=":material/arrow_back:")
            return
        rows, keys = [], []
        for v in case.values:
            keys.append(v.key)
            rows.append({
                "Position": v.field_name,
                "Jahr": v.fiscal_year,
                "Wirksamer Wert": format_value(v.effective_value),
                "Status": STATUS_SHORT[v.status],
                "Extrahierter Wert": format_value(v.value_original) if v.value_original is not None else "–",
                "Korrigierter Wert": v.corrected_value,
                "Korrekturgrund": v.correction_reason,
                "PDF-Seite": v.pdf_page,
                "gedr. Seite": v.printed_page or "",
                "Originalbezeichnung": v.label_original or "",
                "Fundstellenprüfung (technisch)": v.evidence_check,
                "Hinweis": v.note,
                "Quelle": v.source,
            })
        df = pd.DataFrame(rows)
        editor_key = f"values_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
        st.data_editor(
            df, key=editor_key, hide_index=True, width="stretch", height=min(38 * (len(df) + 1) + 4, 620),
            disabled=[c for c in df.columns if c not in EDIT_COLS],
            column_config={
                "Jahr": st.column_config.NumberColumn(format="%d"),
                "PDF-Seite": st.column_config.NumberColumn(format="%d"),
                "Korrigierter Wert": st.column_config.NumberColumn("Korrigierter Wert ✎", help="Optional. In der Einheit der Tabelle."),
                "Korrekturgrund": st.column_config.TextColumn("Korrekturgrund ✎"),
                "Hinweis": st.column_config.TextColumn(width="medium"),
            },
            on_change=_on_values_edit, args=(editor_key, keys),
        )
        st.caption("„Fundstellenprüfung (technisch)“ vergleicht Betrag und Bezeichnung automatisch mit dem PDF-Text. "
                   "Sie ist keine fachliche Prüfung durch einen Menschen.")

    with st.container(key="card_evidence"):
        st.markdown("#### Belege ansehen")
        with_src = [v for v in case.values if v.evidence or v.pdf_page]
        if not with_src:
            st.caption("Keine Belegtexte vorhanden (z. B. beim Testdatensatz).")
        else:
            labels = {f"{v.field_name} {v.fiscal_year} (PDF-Seite {v.pdf_page})": v for v in with_src}
            choice = st.selectbox("Wert auswählen", list(labels), key="evidence_select")
            v = labels[choice]
            st.markdown(f"**Originalbezeichnung:** {escape(v.label_original or '–')}  \n"
                        f"**Gedruckter Betrag:** `{escape(v.value_as_printed or '–')}` · **Einheit:** {escape(v.unit or '?')} "
                        f"{escape(v.currency or '')}  \n**Belegtext:**")
            st.code(v.evidence or "–", language=None)
            doc = get_doc()
            if doc is not None and v.pdf_page:
                with st.expander(f"Vollständiger Text von PDF-Seite {v.pdf_page}"):
                    st.code(doc.page_text(v.pdf_page), language=None)

    if case.change_log:
        with st.container(key="card_log"):
            st.markdown("#### Änderungsprotokoll")
            st.dataframe(pd.DataFrame(case.change_log), hide_index=True, width="stretch")
    st.page_link(PAGES["overview"], label="Weiter zur Analyseübersicht", icon=":material/arrow_forward:")


# --------------------------------------------------------------------------
# 3. Datenaufbereitung
# --------------------------------------------------------------------------
ADJ_COLS = ["Position", "Vorgesehene Anpassung", "Begründung"]


def _on_prep_notes(key: str) -> None:
    case = get_case()
    if case is not None:
        case.prep_notes = st.session_state.get(key, "")


def _on_adjust_edit(editor_key: str) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    case.planned_adjustments = [r for r in _apply_delta(case.planned_adjustments, delta, ADJ_COLS)
                                if any(str(r.get(c) or "").strip() for c in ADJ_COLS)]
    st.session_state["prep_rev"] = st.session_state.get("prep_rev", 0) + 1


def page_prep() -> None:
    st.title("Datenaufbereitung")
    case = _require_case()
    if case is None:
        return
    with st.container(key="card_prep_info"):
        st.markdown("#### Vorgesehene Bereinigung")
        st.write(
            "Hier sollen später beschlossene Bereinigungen (z. B. Umgliederungen oder gesonderte Behandlung einzelner "
            "Bilanzpositionen) nachvollziehbar dokumentiert und angewendet werden. Die Regeln sind noch **nicht "
            "festgelegt**. Deshalb nimmt diese Version **keine automatischen Anpassungen** vor: Alle Finanzwerte bleiben "
            "unverändert. Notizen und vorgesehene Anpassungen werden nur gespeichert und im PDF-Bericht aufgeführt."
        )
        st.markdown('<div class="ba-placeholder">Platzhalter: Bereinigungsregel 1 · Bereinigungsregel 2 · '
                    'Bereinigungsregel 3 – Berechnungs-/Bereinigungsregel noch nicht festgelegt.</div>',
                    unsafe_allow_html=True)

    with st.container(key="card_prep_notes"):
        st.markdown("#### Notizen")
        nkey = f"prep_notes_{case.case_id}"
        if nkey not in st.session_state:
            st.session_state[nkey] = case.prep_notes
        st.text_area("Kommentare zur Datenaufbereitung (optional)", key=nkey, on_change=_on_prep_notes, args=(nkey,),
                     height=120)
        st.markdown("#### Vorgesehene Anpassungen (nur Dokumentation)")
        df = pd.DataFrame(case.planned_adjustments or [], columns=ADJ_COLS)
        ekey = f"adj_editor_{case.case_id}_{st.session_state.get('prep_rev', 0)}"
        st.data_editor(
            df, key=ekey, num_rows="dynamic", hide_index=True, width="stretch",
            column_config={"Position": st.column_config.SelectboxColumn(
                options=[f.name for f in FIELD_CATALOG] + ["Sonstige Position"], required=False)},
            on_change=_on_adjust_edit, args=(ekey,),
        )

    with st.container(key="card_prep_values"):
        st.markdown("#### Werte nach Aufbereitung")
        st.caption("Identisch mit den Rohwerten – es wurde keine Anpassung angewendet.")
        if case.values:
            st.markdown(raw_table_html(case), unsafe_allow_html=True)


# --------------------------------------------------------------------------
# 4. Analyseübersicht
# --------------------------------------------------------------------------
def _headline(case: AnalysisCase) -> None:
    m = case.meta
    items = [("Unternehmen", m["company"].value), ("Abschluss", f"{m['standard'].value or '?'} · {m['statement_type'].value or '?'}"),
             ("Geschäftsjahr", m["fiscal_year"].value), ("Vergleichsjahre", m["comparison_years"].value),
             ("Einheit", case.unit_label()), ("GuV-Verfahren", m["pl_method"].value)]
    html = "".join(f"<div>{escape(k)}<br><b>{escape(v or 'unklar')}</b></div>" for k, v in items)
    st.markdown(f'<div class="ba-headline">{html}</div>', unsafe_allow_html=True)


def _raw_tile(case: AnalysisCase, fid: str, key: str) -> None:
    f = FIELD_BY_ID[fid]
    years = case.years()
    latest = case.latest_year()
    with st.container(key=f"card_tile_{key}"):
        v = case.get(fid, latest) if latest else None
        st.markdown(f'<div class="ba-tile-label">{escape(f.name)}</div>', unsafe_allow_html=True)
        if v is None or v.effective_value is None:
            st.markdown('<div class="ba-tile-value" style="color:#8a94a6">nicht verfügbar</div>', unsafe_allow_html=True)
        else:
            sub = f"{latest} · {escape(case.unit_label())}"
            prev_years = [y for y in years if y < latest]
            if prev_years:
                pv = case.get(fid, prev_years[-1])
                if pv is not None and pv.effective_value is not None:
                    sub += f" · Veränderung zu {prev_years[-1]}: {escape(change_text(v.effective_value, pv.effective_value))}"
            src = f"PDF-Seite {v.pdf_page}" if v.pdf_page else v.source
            st.markdown(f'<div class="ba-tile-value">{escape(format_value(v.effective_value))}</div>'
                        f'<div class="ba-tile-sub">{sub}</div>'
                        f'<div class="ba-tile-sub">{chip(v.status, STATUS_SHORT[v.status])} {escape(src)}</div>',
                        unsafe_allow_html=True)
        raw_chart(case, [fid], height=150, key=f"tile_{key}")


def _metric_tile(m: mx.MetricDef, case: AnalysisCase, key: str) -> None:
    res = mx.evaluate(m, case, case.latest_year())
    with st.container(key=f"card_metric_{key}"):
        st.markdown(f'<div class="ba-tile-label">{escape(m.name)}</div>'
                    f'<div class="ba-tile-sub">{escape(m.area)}{" · vorläufiger Beispielname" if m.is_example_name else ""}</div>',
                    unsafe_allow_html=True)
        if res.value is None:
            st.markdown(f'<div class="ba-placeholder" style="margin:.5rem 0">{escape(res.status)}</div>'
                        f'<div class="ba-tile-sub">Erklärung: {escape(m.explanation)}</div>', unsafe_allow_html=True)
        else:  # erst nach Beschluss einer Berechnungsregel erreichbar
            st.markdown(f'<div class="ba-tile-value">{format_value(res.value, 2)} {escape(m.unit)}</div>'
                        f'<div class="ba-tile-sub">Formel: {escape(m.formula_text or "")}</div>', unsafe_allow_html=True)


def page_overview() -> None:
    case = _require_case()
    if case is None:
        return
    st.title(f"Analyseübersicht {case.latest_year() or ''}".strip())
    with st.container(key="card_head"):
        _headline(case)
        counts = case.status_counts()
        st.markdown(" ".join(chip(s, f"{STATUS_SHORT[s]}: {n}") for s, n in counts.items() if n), unsafe_allow_html=True)
        st.caption("Veränderungen werden neutral dargestellt (keine Bewertung als gut/schlecht).")
    if not case.values:
        st.info("Noch keine Rohwerte extrahiert. Die Kennzahlenplätze sind unten dennoch sichtbar.")
    else:
        st.markdown("### Berichtete Rohwerte")
        cols = st.columns(4)
        for col, fid in zip(cols, ["umsatzerloese", "operatives_ergebnis", "bilanzsumme", "operativer_cashflow"]):
            with col:
                _raw_tile(case, fid, fid)
    st.markdown("### Kennzahlen (Platzhalter)")
    examples = [m for m in mx.METRICS if m.is_example_name] + [m for m in mx.METRICS if not m.is_example_name][:2]
    cols = st.columns(3)
    for i, m in enumerate(examples):
        with cols[i % 3]:
            _metric_tile(m, case, m.metric_id)
    if case.values:
        with st.container(key="card_keyraw"):
            st.markdown("#### Wichtige Rohdaten")
            st.markdown(raw_table_html(case), unsafe_allow_html=True)
            status_legend()


# --------------------------------------------------------------------------
# 5. Kennzahlen und Vergleiche
# --------------------------------------------------------------------------
def page_metrics() -> None:
    st.title("Kennzahlen und Vergleiche")
    case = _require_case()
    if case is None:
        return
    st.caption("Je Bereich höchstens ein vorläufig benanntes Beispiel; weitere Plätze heißen „Kennzahl n“. Es werden keine "
               "Kennzahlenwerte berechnet. Der Zeitvergleich zeigt ausschließlich extrahierte Rohwerte.")
    for area in mx.AREAS:
        with st.container(key=f"card_area_{area}"):
            st.markdown(f"#### {area}")
            left, right = st.columns([1, 1.3])
            with left:
                for m in mx.metrics_for_area(area):
                    res = mx.evaluate(m, case, case.latest_year())
                    tag = " <span class='ba-tile-sub'>(vorläufiger Beispielname)</span>" if m.is_example_name else ""
                    st.markdown(f"**{escape(m.name)}**{tag}<br>"
                                f"<span class='ba-placeholder'>{escape(res.status)}</span><br>"
                                f"<span class='ba-tile-sub'>Erklärung: {escape(m.explanation)}</span>",
                                unsafe_allow_html=True)
            with right:
                fids = mx.AREA_RAW_FIELDS[area]
                st.markdown("**Zeitvergleich der zugehörigen Rohwerte**")
                if case.values:
                    raw_chart(case, fids, height=200, key=f"area_{area}")
                    st.markdown(raw_table_html(case, fids), unsafe_allow_html=True)
                else:
                    st.markdown('<div class="ba-placeholder">Keine Rohwerte vorhanden.</div>', unsafe_allow_html=True)
    with st.container(key="card_roi"):
        st.markdown("#### ROI-Baum (Platzhalter)")
        st.caption("Struktur und Teilgrößen sind noch nicht festgelegt; es werden keine Werte berechnet.")
        st.graphviz_chart(mx.ROI_TREE_DOT, width="stretch")


# --------------------------------------------------------------------------
# 6. Bericht und Export
# --------------------------------------------------------------------------
def page_export() -> None:
    st.title("Bericht und Export")
    case = _require_case()
    if case is None:
        return
    with st.container(key="card_summary"):
        st.markdown("#### Zusammenfassung des Analysefalls")
        for line in summary_lines(case):
            st.markdown(f"- {escape(line)}")
    with st.container(key="card_export_status"):
        st.markdown("#### Datenstatus")
        counts = case.status_counts()
        st.markdown(" ".join(chip(s, f"{STATUS_SHORT[s]}: {n}") for s, n in counts.items()), unsafe_allow_html=True)
        gaps = [v for v in case.values if v.status in (STATUS_MISSING, STATUS_UNCLEAR)]
        if gaps:
            st.dataframe(pd.DataFrame([{"Position": v.field_name, "Jahr": v.fiscal_year, "Status": STATUS_SHORT[v.status],
                                        "Hinweis": v.note} for v in gaps]), hide_index=True, width="stretch")
        manual = [v for v in case.values if v.status == STATUS_MANUAL]
        st.caption(f"{len(manual)} manuell geänderte Werte. Automatisch übernommene Werte sind im Bericht als "
                   "„nicht manuell geprüft“ gekennzeichnet; der Download ändert daran nichts.")
    with st.container(key="card_download"):
        st.markdown("#### PDF-Bericht")
        pdf_bytes = build_pdf(case)  # lokal erzeugt, kein API-Aufruf
        company = (case.meta["company"].value or "Analyse").split("(")[0].strip().replace(" ", "_").replace("&", "und")
        fname = f"Bilanzanalyse_{company}_{case.latest_year() or ''}{'_TEST' if case.mode == MODE_TEST else ''}.pdf"
        st.download_button("PDF-Bericht herunterladen", data=pdf_bytes, file_name=fname, mime="application/pdf",
                           type="primary", key="btn_pdf", icon=":material/download:", on_click="ignore")
        csv = pd.DataFrame([v.to_dict() for v in case.values]).to_csv(index=False).encode("utf-8")
        st.download_button("Rohdaten als CSV herunterladen", data=csv, file_name=fname.replace(".pdf", "_Rohdaten.csv"),
                           mime="text/csv", key="btn_csv", on_click="ignore")
        st.caption("Dieser Bericht ist ein Export der Anwendung, nicht die Seminararbeit.")
