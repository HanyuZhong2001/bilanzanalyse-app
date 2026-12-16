"""Seiten der Anwendung (Oberfläche auf Deutsch).

Alle Ergebnisse stammen aus `state.get_result(case)` – demselben Objekt, das auch der PDF-Bericht nutzt.
"""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st

from .. import config
from ..calc.inputs import Inputs
from ..calc.ratios import METRIC_BY_ID, METRICS, PLANNED, UNIT_QUOTE
from ..calc.split import check_overlap_conflict, propose_standard_reclasses
from ..case_io import ImportProblem, export_case, import_case
from ..fields import FIELD_BY_ID, SCOPE_CORE
from ..fmt import amount, metric_change, metric_value, node_value, tendency
from ..industry import DATA_VERSION, compare, distance_text, industry_hint, load_datasets
from ..methods import POT_LABELS, POT_NOTE
from ..models import (
    AVAILABILITY_LABELS,
    META_KEYS,
    MODE_DEMO,
    MODE_FRAME_ONLY,
    MODE_LABELS,
    QUAL_SECTIONS,
    RC_ACCEPTED,
    RC_PROPOSED,
    RC_REJECTED,
    RC_STATUSES,
    STATUS_MISSING,
    STATUS_SHORT,
    STATUS_UNCLEAR,
    AnalysisCase,
    HiddenReserve,
    Reclassification,
)
from ..numbers import format_value
from ..pdf_export import build_pdf
from ..pdf_reader import PdfProblem, file_hash
from ..pipeline import add_previous_report, can_extract, new_case_from_pdf, run_ai_extraction
from ..state import (
    apply_correction,
    bump_editor,
    clear_case,
    extraction_cache,
    get_case,
    get_doc,
    get_prev_doc,
    get_result,
    set_availability,
    set_case,
    set_prev_doc,
)
from ..summary import data_status_line, summary_lines
from ..testdata import build_test_case
from .common import apply_delta, controls_table, lines_table, mode_banner, show_messages
from .style import chip, status_legend

PAGES: dict[str, st.Page] = {}


def build_pages() -> dict[str, st.Page]:
    PAGES.update({
        "report": st.Page(page_report, title="Start und Bericht", icon=":material/upload_file:", url_path="bericht",
                          default=True),
        "data": st.Page(page_data, title="Daten und Korrekturen", icon=":material/table_edit:", url_path="daten"),
        "structure": st.Page(page_structure, title="Strukturbilanz", icon=":material/account_balance:",
                             url_path="strukturbilanz"),
        "split": st.Page(page_split, title="Erfolgsspaltung A/B/C/D", icon=":material/call_split:",
                         url_path="erfolgsspaltung"),
        "overview": st.Page(page_overview, title="Analyseübersicht", icon=":material/dashboard:", url_path="uebersicht"),
        "metrics": st.Page(page_metrics, title="Kennzahlen und Zeitvergleich", icon=":material/bar_chart:",
                           url_path="kennzahlen"),
        "roi": st.Page(page_roi, title="ROI-Baum", icon=":material/account_tree:", url_path="roi"),
        "industry": st.Page(page_industry, title="Branchenvergleich", icon=":material/compare_arrows:",
                            url_path="branche"),
        "qual": st.Page(page_qual, title="Würdigung und offene Fragen", icon=":material/rate_review:",
                        url_path="wuerdigung"),
        "export": st.Page(page_export, title="Bericht und Export", icon=":material/picture_as_pdf:", url_path="export"),
    })
    return PAGES


def _require_case() -> Optional[AnalysisCase]:
    case = get_case()
    if case is None:
        with st.container(key="card_nocase"):
            st.info("Kein Analysefall geöffnet. Bitte einen Geschäftsbericht hochladen oder den Demofall laden.")
            st.page_link(PAGES["report"], label="Zu „Start und Bericht“", icon=":material/arrow_forward:")
        return None
    mode_banner(case)
    return case


def _require_values(case: AnalysisCase) -> bool:
    if not case.values:
        st.info("Für diesen Analysefall liegen noch keine Rohwerte vor. Ergebnisse sind daher nicht berechenbar.")
        st.page_link(PAGES["report"], label="Zu „Start und Bericht“", icon=":material/arrow_back:")
        return False
    return True


def _year_label(res) -> str:
    return f"{res.t1} / {res.t}" if res.t1 else str(res.t)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ==========================================================================
# 1. Start und Bericht
# ==========================================================================
def _start_analysis(data: bytes, filename: str, prev: Optional[tuple[bytes, str]]) -> None:
    try:
        with st.spinner("PDF wird vollständig gelesen und der Berichtsrahmen erkannt …"):
            case, doc = new_case_from_pdf(data, filename)
    except PdfProblem as exc:
        st.session_state["upload_error"] = str(exc)
        return
    st.session_state.pop("upload_error", None)
    set_case(case, doc)  # alter Fall (auch Demofall) wird vollständig ersetzt – keine Übernahme von Werten
    prev_doc = None
    if prev is not None:
        try:
            prev_doc, msg = add_previous_report(case, *prev)
            case.messages.append(("info" if prev_doc else "warning", msg))
            set_prev_doc(prev_doc)
        except PdfProblem as exc:
            case.messages.append(("warning", f"Vorjahresbericht nicht lesbar: {exc}"))
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("warning", msg))
        return
    problem = config.config_problem()
    if problem:
        case.messages.append(("warning", f"Berichtsrahmen erkannt, aber keine Werte extrahiert. {problem} "
                                         "Es werden keine Beispieldaten eingesetzt."))
        return
    _run_extraction(case, doc, prev_doc, "KI-Extraktion in Batches (Haupttabellen, dann Anhang)")


RUNNING_KEY = "extraction_running"


def _run_extraction(case, doc, prev_doc, title: str) -> None:
    """Startet die Batch-Extraktion genau einmal je Klick; zeigt Batch, Fortschritt, Laufzeit und gefundene Werte.

    Ein Rerun ohne Klick löst nie eine Extraktion aus. Wird der Lauf durch eine Interaktion unterbrochen, bleiben
    alle bis dahin erfolgreichen Batches im Sitzungscache und werden beim Fortsetzen nicht erneut gesendet.
    """
    if st.session_state.get(RUNNING_KEY):
        st.warning("In dieser Sitzung läuft bereits eine Extraktion; es wird kein zweiter Lauf gestartet.")
        return
    st.session_state[RUNNING_KEY] = True
    try:
        with st.status(f"{title} – {config.provider_label()}, Modell {config.active_model()}", expanded=True) as box:
            line = st.empty()
            bar = st.progress(0.0)
            hist = st.empty()
            done_rows: list[str] = []

            def progress(ev: dict) -> None:
                total = max(ev.get("total") or 1, 1)
                bar.progress(min(ev.get("done", 0) / total, 1.0))
                head = (f"Batch {min(ev.get('done', 0) + (1 if ev['event'] == 'batch_start' else 0), total)}/{total}"
                        f" · Laufzeit {ev.get('elapsed_s', 0):.0f} s · bisher {ev.get('values_found', 0)} Werte gefunden")
                if ev["event"] == "batch_start":
                    pages = ev.get("pages") or []
                    line.markdown(f"**{head}**  \nAktuell: `{ev['batch_id']}` {ev.get('group', '')} · PDF-Seiten "
                                  f"{', '.join(map(str, pages))} · {ev.get('n_fields')} Felder · {ev.get('chars')} "
                                  f"Zeichen · Ausgabebudget {ev.get('max_tokens')} Tokens · Lese-Timeout "
                                  f"{int(config.saia_timeout())} s")
                elif ev["event"] in ("batch_done", "batch_split"):
                    dur = f", {ev['duration_s']} s" if ev.get("duration_s") is not None else ""
                    done_rows.append(f"- `{ev['batch_id']}` {ev.get('group', '')}: {ev.get('status')}"
                                     + (f" ({ev.get('kind')})" if ev.get("kind") else "") + dur)
                    hist.markdown("\n".join(done_rows[-12:]))
                    line.markdown(f"**{head}**")

            run_ai_extraction(case, doc, cache=extraction_cache(), prev_doc=prev_doc, progress=progress)
            est = case.extraction_state or {}
            state = {"vollständig": "complete", "unvollständig": "error", "fehlgeschlagen": "error"}.get(
                est.get("status"), "complete")
            box.update(label=f"{title}: {est.get('status', 'beendet')} ({est.get('n_ok', 0)}/{est.get('n_batches', 0)} "
                             f"Batches, {est.get('elapsed_s', 0)} s)", state=state, expanded=False)
    finally:
        st.session_state[RUNNING_KEY] = False


def _api_diagnosis() -> None:
    """Manuell startbare Verbindungsdiagnose (keine PDF-Inhalte, kein Schlüssel in der Anzeige)."""
    with st.expander("API-Verbindung prüfen (GWDG SAIA)", icon=":material/network_check:"):
        st.caption("Prüft nur auf Klick: 1. Konfiguration und Modellprofil, 2. Modellliste und gewähltes Modell, "
                   "3. kurzer Generierungsaufruf, 4. JSON-Testantwort – mit demselben Modellprofil wie die Extraktion. "
                   "Es werden keine Berichtsinhalte gesendet; je Prüfung höchstens drei kleine Anfragen (zählen zum "
                   "SAIA-Kontingent). Eine bestandene Diagnose belegt keine erfolgreiche PDF-Extraktion.")
        if st.button("API-Verbindung prüfen", key="btn_diag"):
            from ..llm_providers import diagnose

            with st.spinner("Verbindung wird geprüft …"):
                st.session_state["diag_result"] = [s.__dict__ for s in diagnose()]
        icons = {"ok": ":material/check_circle:", "fehler": ":material/error:", "übersprungen": ":material/skip_next:",
                 "hinweis": ":material/info:"}
        for step in st.session_state.get("diag_result", []):
            text = f"**{step['title']}** – {step['state']}: {step['detail']}"
            if step["state"] == "ok":
                st.success(text, icon=icons["ok"])
            elif step["state"] == "fehler":
                st.error(text, icon=icons["fehler"])
            else:
                st.info(text, icon=icons.get(step["state"]))


def page_report() -> None:
    case = get_case()
    st.title("Start und Bericht")
    mode_banner(case)

    with st.container(key="card_intro"):
        st.markdown("#### Zweck")
        st.write("Die Anwendung erstellt aus einem IFRS-Konzernabschluss einen **Analysevorschlag zur fachlichen "
                 "Prüfung** aus Kreditgebersicht: Strukturbilanz, Erfolgsspaltung, Kennzahlen F1–F5 und E1–E5, ROI-Baum, "
                 "Zeit- und Branchenvergleich. Sie vergibt **keinen Kreditscore und kein Kreditvotum**.")
        c1, c2, c3 = st.columns(3)
        if c1.button("Eigenen Geschäftsbericht analysieren", type="primary", key="btn_own",
                     help="Schließt den aktuellen Fall (auch den Demofall). Es werden keine adidas-Werte übernommen."):
            clear_case()
            st.session_state["show_upload"] = True
            st.rerun()
        if c2.button("Demofall adidas 2024 laden", key="btn_demo",
                     help="Hinterlegte Beispieldaten, ohne API-Aufruf, über denselben Rechenkern."):
            from ..demo.builder import build_demo_case

            set_case(build_demo_case(), None)
            st.session_state["show_upload"] = False
            st.rerun()
        with c3.popover("Weitere Optionen"):
            if st.button("Technischen Testdatensatz laden (simuliert)", key="btn_test"):
                set_case(build_test_case(), None)
                st.rerun()
            up = st.file_uploader("Analysefall aus JSON importieren", type=["json"], key="json_import")
            if up is not None and st.button("Import starten", key="btn_import"):
                try:
                    set_case(import_case(up.getvalue()), None)
                    st.rerun()
                except ImportProblem as exc:
                    st.error(str(exc))

    api = config.api_status()
    if case is None or case.mode != MODE_DEMO or st.session_state.get("show_upload"):
        with st.container(key="card_upload"):
            st.markdown("#### Geschäftsbericht hochladen")
            problem = config.config_problem()
            if not problem:
                st.success(f"KI-Extraktion konfiguriert: {api['provider_label']} · Modell `{api['model']}`"
                           + (f" · `{api['base_url']}` · Lese-Timeout {int(config.saia_timeout())} s je Batch · "
                              f"SAIA_THINKING={config.saia_thinking()}" if api["provider"] == config.PROVIDER_SAIA else
                              f" · Effort `{api['effort']}`") + ". Die Extraktionsqualität dieses Modells ist "
                           "noch nicht validiert – Werte bitte stichprobenartig prüfen.")
            else:
                st.warning(f"{problem} PDF lesen, Rahmen erkennen, manuelle Eingabe, Demofall und Export funktionieren "
                           "trotzdem. Schlüssel nur in `.streamlit/secrets.toml` bzw. den Secrets der Streamlit "
                           "Community Cloud hinterlegen.")
            st.caption(config.data_flow_text())
            _api_diagnosis()
            uploaded = st.file_uploader("Geschäftsbericht (PDF, textbasiert)", type=["pdf"], key="pdf_upload")
            prev = st.file_uploader("Optional: Vorjahresbericht (PDF) – für Bestände 31.12. t−2 (z. B. F4-Durchschnitt "
                                    "des Vorjahres)", type=["pdf"], key="pdf_prev")
            new_doc = uploaded is not None and (case is None or case.doc_hash != file_hash(uploaded.getvalue()))
            if case is not None and new_doc:
                st.info("„Analyse starten“ legt einen **neuen** Analysefall an; Werte und Entscheidungen des bisherigen "
                        "Falls werden nicht übernommen.")
            if st.button("Analyse starten", type="primary", disabled=uploaded is None, key="btn_start"):
                _start_analysis(uploaded.getvalue(), uploaded.name,
                                (prev.getvalue(), prev.name) if prev is not None else None)
                st.session_state["show_upload"] = False
                st.rerun()
            if st.session_state.get("upload_error"):
                st.error(st.session_state["upload_error"])

    if case is None:
        return
    with st.container(key="card_status"):
        st.markdown("#### Bearbeitungsstatus")
        c1, c2, c3 = st.columns([2, 1, 1])
        docs = ", ".join(f"{d.filename} ({d.role})" for d in case.documents) or case.filename
        c1.markdown(f"**Datenquelle:** {escape(MODE_LABELS.get(case.mode, case.mode))}  \n"
                    f"**Dokument(e):** {escape(docs)}")
        c2.metric("KI-Extraktionsläufe", case.extraction_runs)
        c3.metric("Rohwerte", len(case.values))
        st.markdown(" ".join(chip(s, f"{STATUS_SHORT[s]}: {n}") for s, n in case.status_counts().items() if n),
                    unsafe_allow_html=True)
        show_messages(case)
        doc = get_doc()
        est = case.extraction_state or {}
        if est.get("status") in ("unvollständig", "fehlgeschlagen"):
            st.warning(f"**Extraktion {est['status']}:** {est.get('n_ok', 0)} von {est.get('n_batches', 0)} Batches "
                       f"erfolgreich, {est.get('n_failed', 0)} fehlgeschlagen ("
                       + ", ".join(f"{b}: {k}" for b, k in list((est.get("failed") or {}).items())[:8])
                       + "). Betroffene Felder sind als fehlend markiert (nicht null). Details im "
                       "Extraktionsprotokoll unten.", icon=":material/warning:")
        running = bool(st.session_state.get(RUNNING_KEY))
        can_run = doc is not None and not config.config_problem() and can_extract(case)[0]
        if case.mode == MODE_FRAME_ONLY and can_run and est.get("status") != "fehlgeschlagen":
            if st.button("KI-Extraktion für dieses Dokument starten", key="btn_extract_now", disabled=running):
                _run_extraction(case, doc, get_prev_doc(), "KI-Extraktion in Batches")
                st.rerun()
        if can_run and est.get("status") in ("unvollständig", "fehlgeschlagen"):
            if st.button("Extraktion fortsetzen (nur fehlgeschlagene Batches)", key="btn_extract_resume",
                         disabled=running, help="Erfolgreiche Batches werden aus dem Sitzungscache übernommen und "
                                                "nicht erneut gesendet. Zuvor per Zeitüberschreitung abgebrochene "
                                                "Batches werden verkleinert gesendet."):
                _run_extraction(case, doc, get_prev_doc(), "Extraktion fortsetzen")
                st.rerun()
        if case.values:
            l1, l2, l3 = st.columns(3)
            l1.page_link(PAGES["overview"], label="Weiter zur Analyseübersicht", icon=":material/dashboard:")
            l2.page_link(PAGES["data"], label="Daten prüfen/korrigieren (optional)", icon=":material/table_edit:")
            l3.page_link(PAGES["export"], label="PDF-Bericht", icon=":material/picture_as_pdf:")

    with st.container(key="card_frame"):
        st.markdown("#### Erkannter Berichtsrahmen")
        st.caption("Unsichere Angaben sind markiert und können korrigiert werden (gilt dann als manuell).")
        rows = [{"Angabe": label, "Wert": case.meta[k].value or "",
                 "Sicherheit": "unsicher" if case.meta[k].uncertain else "erkannt", "Herkunft": case.meta[k].source,
                 "Hinweis": case.meta[k].note} for k, label in META_KEYS]
        rev = st.session_state.get("editor_rev", 0)
        edited = st.data_editor(pd.DataFrame(rows), key=f"meta_editor_{case.case_id}_{rev}", hide_index=True,
                                width="stretch", disabled=["Angabe", "Sicherheit", "Herkunft", "Hinweis"],
                                column_config={"Wert": st.column_config.TextColumn("Wert (bearbeitbar)")})
        changed = False
        for (key, _), new in zip(META_KEYS, edited["Wert"].tolist()):
            mf = case.meta[key]
            new = (new or "").strip() or None
            if new != (mf.value or None):
                mf.value, mf.source, mf.uncertain, mf.note = new, "manuell", new is None, "Manuell gesetzt."
                changed = True
        if changed:
            bump_editor()
            st.rerun()
        if case.meta["standard"].value == "HGB" or case.meta["statement_type"].value == "Einzelabschluss":
            st.warning("HGB-/Einzelabschlüsse werden nicht analysiert (nicht unterstützter Bereich).")

    if case.page_selection_info or case.extraction_log:
        with st.expander("Geprüfte Abschnitte und Extraktionsprotokoll"):
            doc = get_doc()
            st.markdown(f"**Haupttabellen (Stufe 1):** PDF-Seiten {', '.join(map(str, case.selected_pages)) or '–'}  \n"
                        f"**Anhang (Stufe 2):** PDF-Seiten {', '.join(map(str, case.note_pages)) or '–'}")
            if case.page_selection_info:
                st.dataframe(pd.DataFrame([{
                    "PDF-Seite": r["pdf_page"],
                    "gedruckte Seite": (doc.printed_label(r["pdf_page"]) if doc else None) or "–",
                    "vermuteter Inhalt": r["statement"],
                    "Punktzahl": r["score"] if r["score"] is not None else "Folgeseite"}
                    for r in case.page_selection_info]), hide_index=True, width="stretch")
            if case.extraction_log:
                def _i(r, k):
                    return (r.get("info") or {}).get(k)

                st.dataframe(pd.DataFrame([{
                    "Batch": r.get("batch_id") or r["stage"], "Gruppe": r.get("group") or r["stage"],
                    "Dokument": r["doc_role"], "PDF-Seiten": ", ".join(map(str, r["pages"])),
                    "Felder": len(r["field_ids"]), "Zeichen": r.get("chars"), "Budget": r.get("max_tokens"),
                    "Status": r.get("status") or ("cache" if r.get("cached") else ""),
                    "Fehlerart": r.get("kind") or "", "HTTP": _i(r, "http_status"), "Laufzeit s": _i(r, "duration_s"),
                    "finish": _i(r, "finish_reason"), "Tokens ein": _i(r, "input_tokens"),
                    "Tokens aus": _i(r, "output_tokens"), "davon Denken": _i(r, "reasoning_tokens"),
                    "Einträge": r.get("n_items"), "Modell": _i(r, "model"), "Prompt": _i(r, "prompt_version"),
                    "Meldung": r.get("error") or ""} for r in case.extraction_log]), hide_index=True, width="stretch")
            st.caption("Je Batch nur sichere Metadaten (keine Berichtstexte, kein Schlüssel). Cache-Schlüssel: "
                       "Dokument-Hash, Prompt-/Schema-/Formatversion, Provider, Modell, Modellprofil, Seiten und Felder. "
                       "Navigation löst keine neue Extraktion aus; „Fortsetzen“ sendet nur nicht erfolgreiche Batches.")


# ==========================================================================
# 2. Daten und Korrekturen
# ==========================================================================
AV_BY_LABEL = {v: k for k, v in AVAILABILITY_LABELS.items()}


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
        reason = changes.get("Korrekturgrund", v.correction_reason) or ""
        if "Verfügbarkeit" in changes:
            new_av = AV_BY_LABEL.get(changes["Verfügbarkeit"], v.availability)
            set_availability(case, v, new_av, reason, changes.get("enthalten in", v.contained_in) or "")
        elif "enthalten in" in changes:
            v.contained_in = changes["enthalten in"] or ""
        if "Korrigierter Wert" in changes or "Korrekturgrund" in changes:
            new_val = changes.get("Korrigierter Wert", v.corrected_value)
            if isinstance(new_val, float) and pd.isna(new_val):
                new_val = None
            apply_correction(case, v, None if new_val is None else float(new_val), reason)
    bump_editor()


def page_data() -> None:
    st.title("Daten und Korrekturen")
    case = _require_case()
    if case is None:
        return
    with st.container(key="card_data"):
        st.markdown("#### Rohwerte mit Belegen")
        st.write("Automatisch extrahierte Werte sind bereits übernommen und bleiben als „nicht manuell geprüft“ "
                 "gekennzeichnet. Korrekturen sind optional; der Originalwert bleibt erhalten. „Verfügbarkeit“ "
                 "unterscheidet fehlende Werte von „nicht separat ausgewiesen“, „nicht anwendbar“ und „Annahme“ – "
                 "fehlend ist nicht null.")
        status_legend()
        if not case.values:
            st.info("Noch keine Rohwerte. Werte können nach einer Extraktion bzw. im Demofall bearbeitet werden.")
            return
        c1, c2 = st.columns([1, 2])
        scope = c1.segmented_control("Umfang", ["Kernfelder", "Alle Felder"], default="Kernfelder",
                                     key="data_scope") or "Kernfelder"
        only_open = c2.checkbox("nur fehlende/unklare Werte", key="data_open")
        vals = [v for v in case.values if (scope == "Alle Felder" or (v.fdef and v.fdef.scope == SCOPE_CORE))
                and (not only_open or v.status in (STATUS_MISSING, STATUS_UNCLEAR))]
        rows, keys = [], []
        for v in vals:
            keys.append(v.key)
            rows.append({
                "Position": v.field_name, "Jahr": v.fiscal_year, "Art": v.fdef.kind if v.fdef else "",
                "Wirksamer Wert": format_value(v.effective_value) if v.effective_value is not None else "–",
                "Einheit": f"{v.unit or ''} {v.currency or ''}".strip(), "Status": STATUS_SHORT[v.status],
                "Verfügbarkeit": AVAILABILITY_LABELS.get(v.availability, v.availability),
                "enthalten in": v.contained_in,
                "Original (gedruckt)": v.value_as_printed or "–",
                "Korrigierter Wert": v.corrected_value, "Korrekturgrund": v.correction_reason,
                "PDF-Seite": v.pdf_page, "gedr. Seite": v.printed_page or "",
                "Originalbezeichnung": v.label_original or "",
                "Fundstellenprüfung (technisch)": v.evidence_check, "Hinweis": v.note, "Quelle": v.source,
            })
        df = pd.DataFrame(rows)
        editor_key = f"values_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}_{scope}_{only_open}"
        editable = ["Korrigierter Wert", "Korrekturgrund", "Verfügbarkeit", "enthalten in"]
        st.data_editor(
            df, key=editor_key, hide_index=True, width="stretch", height=min(36 * (len(df) + 1) + 4, 640),
            disabled=[c for c in df.columns if c not in editable],
            column_config={
                "Jahr": st.column_config.NumberColumn(format="%d"),
                "PDF-Seite": st.column_config.NumberColumn(format="%d"),
                "Verfügbarkeit": st.column_config.SelectboxColumn("Verfügbarkeit ✎",
                                                                  options=list(AVAILABILITY_LABELS.values())),
                "Korrigierter Wert": st.column_config.NumberColumn("Korrigierter Wert ✎",
                                                                   help="In der Einheit der Zeile."),
                "Korrekturgrund": st.column_config.TextColumn("Korrekturgrund ✎"),
                "enthalten in": st.column_config.TextColumn("enthalten in ✎"),
            },
            on_change=_on_values_edit, args=(editor_key, keys),
        )
        st.caption("Die technische Fundstellenprüfung vergleicht Betrag und Bezeichnung mit dem PDF-Text. Sie ist keine "
                   "fachliche Bestätigung.")

    with st.container(key="card_evidence"):
        st.markdown("#### Beleg ansehen")
        with_src = [v for v in case.values if v.evidence or v.pdf_page]
        if not with_src:
            st.caption("Keine Belegtexte vorhanden.")
        else:
            labels = {f"{v.field_name} {v.fiscal_year}" + (f" (PDF-S. {v.pdf_page})" if v.pdf_page else ""): v
                      for v in with_src}
            v = labels[st.selectbox("Wert auswählen", list(labels), key="evidence_select")]
            st.markdown(f"**Originalbezeichnung:** {escape(v.label_original or '–')}  \n"
                        f"**Gedruckter Betrag:** `{escape(v.value_as_printed or '–')}` · **Einheit:** "
                        f"{escape(v.unit or '?')} {escape(v.currency or '')} · **Stichtag:** {escape(v.stichtag or '–')}"
                        f"  \n**Quelldokument:** {escape(v.source_filename or '–')} (Hash "
                        f"{escape((v.source_doc_hash or '')[:12])}) · gedruckte Seite {escape(v.printed_page or '–')}")
            st.code(v.evidence or "–", language=None)
            doc = get_doc()
            if doc is not None and v.pdf_page and v.source_doc_hash == doc.doc_hash:
                with st.expander(f"Volltext PDF-Seite {v.pdf_page}"):
                    st.code(doc.page_text(v.pdf_page), language=None)

    if case.change_log:
        with st.container(key="card_log"):
            st.markdown("#### Änderungsprotokoll")
            st.dataframe(pd.DataFrame(case.change_log), hide_index=True, width="stretch")


# ==========================================================================
# 3. Strukturbilanz
# ==========================================================================
HR_COLS = ["ID", "Jahr", "Bezeichnung", "Buchwert", "Zeitwert", "Fristigkeit", "Beleg", "Ansetzen", "Betrag"]


def _num(x) -> Optional[float]:
    return None if x is None or (isinstance(x, float) and pd.isna(x)) else float(x)


def _on_hr_edit(editor_key: str) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    recs = [{"ID": h.rid, "Jahr": h.year, "Bezeichnung": h.label, "Buchwert": h.book_value, "Zeitwert": h.fair_value,
             "Fristigkeit": h.maturity, "Beleg": h.evidence, "Ansetzen": h.active} for h in case.hidden_reserves]
    new = []
    for i, r in enumerate(apply_delta(recs, delta, HR_COLS)):
        if not r.get("Jahr"):
            continue
        old = next((h for h in case.hidden_reserves if h.rid == r.get("ID")), None)
        new.append(HiddenReserve(rid=r.get("ID") or f"SR-M{i + 1}", year=int(r["Jahr"]),
                                 label=r.get("Bezeichnung") or "Stille Reserve (manuell)",
                                 book_value=_num(r.get("Buchwert")), fair_value=_num(r.get("Zeitwert")),
                                 maturity=r.get("Fristigkeit") or "langfristig", evidence=r.get("Beleg") or "",
                                 active=bool(r.get("Ansetzen")), note=old.note if old else "Manuelle Eingabe"))
    case.hidden_reserves = new
    case.change_log.append({"zeit": _now(), "feld": "Stille Reserven", "jahr": None, "original": None, "alt": None,
                            "neu": f"{sum(h.active for h in new)} angesetzt", "grund": "Nutzerentscheidung (O-4)"})
    bump_editor()


def page_structure() -> None:
    st.title("Strukturbilanz")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    res = get_result(case)
    unit = case.unit_label()
    st.caption(f"Methodenprofil: {res.profile.name} (Formelversion {res.profile.formula_version}). Berichtete Werte "
               "bleiben unverändert; die bilanzanalytischen Werte entstehen nur über die gezeigten Überleitungen.")
    with st.container(key="card_struct"):
        st.markdown(f"#### Bilanzanalytische Strukturbilanz {_year_label(res)}")
        left, right = st.columns(2)
        with left:
            st.markdown("**Aktiva**")
            st.markdown(lines_table({y: res.structures[y].aktiva_lines for y in res.years}, unit),
                        unsafe_allow_html=True)
        with right:
            st.markdown("**Passiva**")
            st.markdown(lines_table({y: res.structures[y].passiva_lines for y in res.years}, unit),
                        unsafe_allow_html=True)
    with st.container(key="card_bridge"):
        st.markdown("#### Überleitung Eigenkapital (berichtet → bilanzanalytisch)")
        st.markdown(lines_table({y: res.structures[y].bridge_lines for y in res.years}, unit), unsafe_allow_html=True)
        for y in res.years:
            s = res.structures[y]
            for a in s.assumptions:
                st.caption(f"Annahme: {a}")
            for n in s.notes:
                st.caption(f"Hinweis: {n}")
            for k, why in s.missing.items():
                st.warning(f"{k} {y} nicht berechenbar: {why}")
    with st.container(key="card_struct_ctl"):
        st.markdown("#### Kontrollen")
        st.markdown(controls_table([c for y in res.years for c in res.structures[y].controls]), unsafe_allow_html=True)
    with st.container(key="card_hr"):
        st.markdown("#### Stille Reserven / stille Lasten (nur Nutzereingabe, O-4)")
        st.write("Angesetzt wird nur, was Sie mit „Ansetzen“ aktivieren. Betrag = Buchwert − beizulegender Zeitwert der "
                 "Finanzverbindlichkeit (positiv = stille Reserve: + EK, − FK). Im Standardprofil ist nichts angesetzt.")
        df = pd.DataFrame([{"ID": h.rid, "Jahr": h.year, "Bezeichnung": h.label, "Buchwert": h.book_value,
                            "Zeitwert": h.fair_value, "Fristigkeit": h.maturity, "Beleg": h.evidence,
                            "Ansetzen": h.active, "Betrag": h.amount} for h in case.hidden_reserves], columns=HR_COLS)
        ekey = f"hr_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
        st.data_editor(df, key=ekey, num_rows="dynamic", hide_index=True, width="stretch", disabled=["ID", "Betrag"],
                       column_config={"Jahr": st.column_config.NumberColumn(format="%d"),
                                      "Fristigkeit": st.column_config.SelectboxColumn(
                                          options=["langfristig", "kurzfristig"]),
                                      "Ansetzen": st.column_config.CheckboxColumn("Ansetzen ✎")},
                       on_change=_on_hr_edit, args=(ekey,))


# ==========================================================================
# 4. Erfolgsspaltung
# ==========================================================================
RC_COLS = ["ID", "Jahr", "Sachverhalt", "Von", "Nach", "GuV-Bereich", "Betrag", "Feld", "Regel", "Beleg", "Begründung",
           "Status", "Überlappungsgruppe", "Herkunft", "mehrdeutig", "wirksam"]


def _rc_records(case: AnalysisCase, res) -> list[dict]:
    recs = []
    for rc in case.reclassifications:
        sp = res.splits.get(rc.year)
        applied = next((e for e in (sp.entries if sp else []) if e.rc.rid == rc.rid), None)
        recs.append({"ID": rc.rid, "Jahr": rc.year, "Sachverhalt": rc.issue, "Von": rc.from_pot,
                     "Nach": applied.to_pot if applied else rc.to_pot, "GuV-Bereich": rc.pl_area,
                     "Betrag": applied.amount if applied else rc.amount,
                     "Feld": FIELD_BY_ID[rc.field_id].name if rc.field_id in FIELD_BY_ID else "",
                     "Regel": rc.rule, "Beleg": rc.evidence, "Begründung": rc.reason, "Status": rc.status,
                     "Überlappungsgruppe": rc.overlap_group, "Herkunft": rc.origin,
                     "mehrdeutig": "ja" if rc.ambiguous else "",
                     "wirksam": ("ja" if applied and applied.applied else "nein") +
                                (f" – {applied.note}" if applied and applied.note else "")})
    return recs


def _on_rc_edit(editor_key: str, recs: list[dict]) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    now = _now()
    by_id = {r.rid: r for r in case.reclassifications}
    for idx, ch in delta.get("edited_rows", {}).items():
        rc = by_id.get(recs[int(idx)]["ID"])
        if rc is None:
            continue
        if "Status" in ch and ch["Status"] != rc.status:
            if ch["Status"] == RC_ACCEPTED:
                conflict = check_overlap_conflict(case, rc)
                if conflict:
                    case.messages.append(("warning", f"{rc.rid}: nicht übernommen – {conflict}"))
                    continue
            rc.status, rc.decided_at = ch["Status"], now
            case.change_log.append({"zeit": now, "feld": f"Umbuchung {rc.rid}", "jahr": rc.year, "original": None,
                                    "alt": None, "neu": rc.status, "grund": ch.get("Begründung", rc.reason)})
        for col, attr in (("Begründung", "reason"), ("Beleg", "evidence"), ("Überlappungsgruppe", "overlap_group"),
                          ("Sachverhalt", "issue")):
            if col in ch:
                setattr(rc, attr, ch[col] or "")
        if not rc.field_id:
            for col, attr in (("Von", "from_pot"), ("Nach", "to_pot"), ("GuV-Bereich", "pl_area")):
                if col in ch and ch[col]:
                    setattr(rc, attr, ch[col])
            if "Betrag" in ch:
                rc.amount = _num(ch["Betrag"])
    for i in sorted((int(x) for x in delta.get("deleted_rows", [])), reverse=True):
        rc = by_id.get(recs[i]["ID"])
        if rc is not None and rc.origin == "manuell":
            case.reclassifications.remove(rc)
        elif rc is not None:  # Regelvorschläge werden nicht gelöscht, sondern verworfen (nachvollziehbar)
            rc.status, rc.decided_at = RC_REJECTED, now
    for row in delta.get("added_rows", []):
        year = int(row.get("Jahr") or case.latest_year())
        n = len([r for r in case.reclassifications if r.year == year]) + 1
        case.reclassifications.append(Reclassification(
            rid=f"U-{year}-M{n:02d}", year=year, issue=row.get("Sachverhalt") or "manuelle Umbuchung",
            from_pot=row.get("Von") or "A", to_pot=row.get("Nach") or "C", pl_area=row.get("GuV-Bereich") or "ertrag",
            amount=_num(row.get("Betrag")), evidence=row.get("Beleg") or "", reason=row.get("Begründung") or "",
            status=RC_PROPOSED, overlap_group=row.get("Überlappungsgruppe") or "", origin="manuell"))
    bump_editor()


def page_split() -> None:
    st.title("Erfolgsspaltung A/B/C/D")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    res = get_result(case)
    unit = case.unit_label()
    st.info(POT_NOTE + " Kein „adjusted EBIT“ als Topf A.")
    with st.container(key="card_pots"):
        st.markdown(f"#### Töpfe {_year_label(res)} ({unit})")
        rows = []
        for pot in "ABCD":
            rows.append({"Topf": POT_LABELS[pot], **{str(y): amount(res.splits[y].pots.get(pot)) for y in res.years}})
        rows.append({"Topf": "Summe A+B+C+D", **{
            str(y): amount(sum(res.splits[y].pots.values())) if all(v is not None for v in res.splits[y].pots.values())
            else "–" for y in res.years}})
        rows.append({"Topf": "Ergebnis vor Steuern laut GuV", **{str(y): amount(res.splits[y].ebt) for y in res.years}})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        for y in res.years:
            sp = res.splits[y]
            st.caption(f"{y}: A-Ausgangswert = Betriebsergebnis laut GuV {amount(sp.a_reported)}; B = "
                       f"{sp.b_source or 'nicht ermittelbar'}; Betriebsleistung (bereinigt) {amount(sp.betriebsleistung)},"
                       f" Betriebsaufwand (bereinigt, Restgröße) {amount(sp.betriebsaufwand)}. Stand: {sp.state_label}.")
            for k, why in sp.missing.items():
                st.warning(f"{k} {y} nicht ermittelbar: {why}")
            for d in sp.deviations:
                st.warning(d)
    with st.container(key="card_register"):
        st.markdown("#### Umbuchungsregister")
        st.write("Nur Einträge mit Status **übernommen** wirken. Eine Umbuchung verschiebt den Betrag zwischen Töpfen; "
                 "die Summe A+B+C+D bleibt unverändert. Mehrdeutige Vorschläge brauchen eine Einzelentscheidung. "
                 "Einträge einer Überlappungsgruppe werden nie doppelt gezählt. Umbuchungen aus B gelten als "
                 "Methodenabweichung. Löschen einer Regelzeile setzt sie auf „verworfen“.")
        c1, c2 = st.columns(2)
        if c1.button("Standardregeln vorschlagen (fehlende ergänzen)", key="btn_propose"):
            n = propose_standard_reclasses(case, Inputs(case), res.years)
            case.messages.append(("info", f"{n} neue Vorschläge ergänzt."))
            bump_editor()
            st.rerun()
        if c2.button("Eindeutige Standardvorschläge übernehmen", key="btn_accept_std"):
            now, n = _now(), 0
            for rc in case.reclassifications:
                if rc.status == RC_PROPOSED and rc.rule and not rc.ambiguous and not check_overlap_conflict(case, rc):
                    rc.status, rc.decided_at, rc.decision_note = RC_ACCEPTED, now, "Sammelübernahme eindeutiger Regeln"
                    n += 1
            case.change_log.append({"zeit": now, "feld": "Umbuchungsregister", "jahr": None, "original": None,
                                    "alt": None, "neu": f"{n} übernommen", "grund": "Sammelübernahme eindeutiger Regeln"})
            bump_editor()
            st.rerun()
        recs = _rc_records(case, res)
        ekey = f"rc_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
        st.data_editor(
            pd.DataFrame(recs, columns=RC_COLS), key=ekey, num_rows="dynamic", hide_index=True, width="stretch",
            disabled=["ID", "Feld", "Regel", "Herkunft", "mehrdeutig", "wirksam"],
            column_config={
                "Jahr": st.column_config.NumberColumn(format="%d"),
                "Status": st.column_config.SelectboxColumn("Status ✎", options=RC_STATUSES, required=True),
                "Von": st.column_config.SelectboxColumn(options=list("ABCD")),
                "Nach": st.column_config.SelectboxColumn(options=list("ABCD")),
                "GuV-Bereich": st.column_config.SelectboxColumn(options=["ertrag", "aufwand", "finanz"]),
                "Betrag": st.column_config.NumberColumn("Ergebnisbeitrag", format="%.1f",
                                                        help="Bei Regeln mit Feldbezug aus dem aktuellen Rohwert; "
                                                             "nur manuelle Einträge sind direkt editierbar."),
            },
            on_change=_on_rc_edit, args=(ekey, recs),
        )
        show_messages(case, 3)
    with st.container(key="card_split_ctl"):
        st.markdown("#### Kontrollen")
        st.markdown(controls_table([c for y in res.years for c in res.splits[y].controls]), unsafe_allow_html=True)


# ==========================================================================
# 5. Analyseübersicht
# ==========================================================================
def _tile(label: str, value: str, sub: str, key: str) -> None:
    with st.container(key=f"card_tile_{key}"):
        st.markdown(f'<div class="ba-tile-label">{escape(label)}</div><div class="ba-tile-value">{escape(value)}</div>'
                    f'<div class="ba-tile-sub">{escape(sub)}</div>', unsafe_allow_html=True)


def _metrics_df(res) -> pd.DataFrame:
    rows = []
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        cur = res.metric(mid, res.t)
        prev = res.metric(mid, res.t1) if res.t1 else None
        rows.append({"Kennung": md.code, "Kennzahl": md.name, str(res.t1 or "t−1"): metric_value(prev, short=True),
                     str(res.t): metric_value(cur, short=True), "Veränderung": metric_change(cur, prev),
                     "Hypothese": md.hypothesis, "Richtung": tendency(cur, prev, md.hypothesis),
                     "Basis": md.basis + (f" · {cur.variant}" if cur and cur.variant else "")})
    return pd.DataFrame(rows)


def page_overview() -> None:
    case = _require_case()
    if case is None:
        return
    res = get_result(case)
    st.title(f"Analyseübersicht {res.t or ''}".strip())
    m = case.meta
    with st.container(key="card_head"):
        items = [("Unternehmen", m["company"].value),
                 ("Abschluss", f"{m['standard'].value or '?'} · {m['statement_type'].value or '?'}"),
                 ("Geschäftsjahr", m["fiscal_year"].value), ("Vergleichsjahr", str(res.t1) if res.t1 else None),
                 ("Einheit", case.unit_label()), ("Methodenprofil", res.profile.name)]
        st.markdown('<div class="ba-headline">' + "".join(f"<div>{escape(k)}<br><b>{escape(v or 'unklar')}</b></div>"
                                                           for k, v in items) + "</div>", unsafe_allow_html=True)
        st.caption(data_status_line(case) + " Darstellung neutral – kein Kreditscore, kein Kreditvotum.")
        if res.open_reclass_count():
            st.warning(f"Vorläufig: {res.open_reclass_count()} Umbuchungsvorschläge sind offen (Seite Erfolgsspaltung).")
        failed = [c for c in res.all_controls() if c.ok is False]
        if failed:
            st.warning("Nicht erfüllte Kontrollen: " + "; ".join(c.name for c in failed))
    if not case.values or res.t is None:
        st.info("Noch keine Rohwerte – Ergebnisse nicht berechenbar.")
        return
    t, t1 = res.t, res.t1
    s, sp = res.structures[t], res.splits[t]
    cols = st.columns(4)
    with cols[0]:
        _tile("Strukturbilanzsumme", amount(s.sbs), f"{t} · {case.unit_label()}", "sbs")
    with cols[1]:
        _tile("EK bilanzanalytisch", amount(s.ek), f"{t} · berichtet {amount(s.ek_reported)}", "ek")
    with cols[2]:
        _tile("Topf A (ordentl. Betriebserfolg)", amount(sp.a), f"{t} · {sp.state_label}", "a")
    with cols[3]:
        _tile("ROI (A / SBS)", metric_value(res.metric("roi", t)),
              f"{t1}: {metric_value(res.metric('roi', t1))}" if t1 else "", "roi")
    with st.container(key="card_ov_metrics"):
        st.markdown("#### Ausgewählte Kennzahlen")
        st.dataframe(_metrics_df(res), hide_index=True, width="stretch")
        st.page_link(PAGES["metrics"], label="Details mit Formeln und Eingängen", icon=":material/arrow_forward:")
    with st.container(key="card_ov_summary"):
        st.markdown("#### Beschreibende Zusammenfassung")
        for line in summary_lines(case, res)[2:]:
            st.markdown(f"- {escape(line)}")


# ==========================================================================
# 6. Kennzahlen und Zeitvergleich
# ==========================================================================
def _on_select_metrics(key: str) -> None:
    case = get_case()
    if case is not None:
        labels = st.session_state.get(key, [])
        case.selected_metrics = [m.metric_id for m in METRICS if f"{m.code} {m.name}" in labels]


def page_metrics() -> None:
    st.title("Kennzahlen und Zeitvergleich")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    res = get_result(case)
    with st.container(key="card_select"):
        st.markdown("#### Kennzahlenauswahl")
        key = f"metric_select_{case.case_id}"
        options = [f"{m.code} {m.name}" for m in METRICS]
        if key not in st.session_state:
            st.session_state[key] = [f"{METRIC_BY_ID[x].code} {METRIC_BY_ID[x].name}" for x in res.selected]
        st.multiselect("Diese Auswahl steuert Übersicht, Zeitvergleich und PDF-Bericht.", options, key=key,
                       on_change=_on_select_metrics, args=(key,))
        st.caption("Quoten in %, Veränderungen in Prozentpunkten (PP); E1 als Faktor mit Wachstum in %. ⚠ = Wert nicht "
                   "wie üblich interpretierbar (z. B. negativer Nenner). Richtung nur bei gleicher Basis.")
    with st.container(key="card_mtable"):
        st.markdown(f"#### Zeitvergleich {_year_label(res)}")
        st.dataframe(_metrics_df(res), hide_index=True, width="stretch")
        chart_rows = [{"Kennzahl": METRIC_BY_ID[mid].code, "Jahr": str(y), "Wert in %": r.value * 100}
                      for mid in res.selected if METRIC_BY_ID[mid].unit == UNIT_QUOTE
                      for y in res.years if (r := res.metric(mid, y)) and r.available]
        if chart_rows:
            st.altair_chart(alt.Chart(pd.DataFrame(chart_rows)).mark_bar().encode(
                x=alt.X("Kennzahl:N", title=None, sort=None), xOffset="Jahr:N", y=alt.Y("Wert in %:Q"),
                color=alt.Color("Jahr:N", scale=alt.Scale(range=["#9db7f0", "#1f3fbf"]),
                                legend=alt.Legend(orient="bottom")),
                tooltip=["Kennzahl", "Jahr", alt.Tooltip("Wert in %:Q", format=".2f")]).properties(height=240),
                width="stretch")
    st.caption("Je Kennzahl aufklappbar: Kennzahl → abgeleitete Größe → Rohwert → Beleg, mit Definitionsquelle und "
               "Bestätigungsstatus. Technisch umgesetzt heißt nicht fachlich freigegeben.")
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        with st.expander(f"{md.code} {md.name} – Formel, Eingänge, Herleitung und Belege"):
            _render_trace(case, res, mid)
    with st.container(key="card_catalog"):
        st.markdown("#### Kennzahlenkatalog – Erweiterungen (nicht umgesetzt)")
        st.dataframe(pd.DataFrame([{"Kennung": c, "Kennzahl": n, "Formel (Formelblatt 4.2/4.3)": f,
                                    "Status": "nicht umgesetzt"} for c, n, f in PLANNED]), hide_index=True,
                     width="stretch")


def _render_trace(case, res, mid: str) -> None:
    from ..trace import build_trace

    tv = build_trace(case, res, mid)
    md = METRIC_BY_ID[mid]
    st.markdown("\n".join(f"- **{escape(k)}:** {escape(v)}" for k, v in tv.header.items()))
    st.caption(escape(md.explanation) + f" · Arbeitshypothese {md.hypothesis}")

    st.markdown("##### 1. Ergebnis und Eingänge je Jahr")
    for y in res.years:
        r = res.metric(mid, y)
        st.markdown(f"**{y}: {metric_value(r)}**" + (f" · Variante: {escape(r.variant)}" if r.variant else ""))
        st.dataframe(pd.DataFrame([{
            "Eingang": o.label,
            "Wert (Mio. bzw. Einheit)": "fehlt" if o.value is None else amount(o.value, 0 if abs(o.value) >= 100 else 3),
            "Herkunft": o.source, "Hinweis": o.note} for o in r.operands]), hide_index=True, width="stretch")

    if tv.terms:
        st.markdown("##### 2. Abgeleitete Größen und ihre Zusammensetzung")
        for tt in tv.terms:
            t = tt.term
            st.markdown(f"**{escape(t.name)}** = {escape(t.formula)}  \n"
                        + " · ".join(f"{y}: **{escape(v)}**" for y, v in tt.values.items() if v))
            st.caption(f"{escape(t.definition)} Quelle: {escape(t.source)}. Status: {escape(t.status)}."
                       + "".join(f" {escape(n)}" for n in t.notes))
            if tt.components:
                st.dataframe(pd.DataFrame([{"±": c.sign, "Bestandteil": c.label, "Art": c.kind,
                                            **{str(y): c.values.get(y, "") for y in res.years}, "Hinweis": c.note}
                                           for c in tt.components]), hide_index=True, width="stretch")

    st.markdown("##### 3. Rohwerte mit Quelle und Beleg")
    st.caption("„verwendet“ = normalisierter Wert, mit dem gerechnet wird. „gedruckt“ = Originalwert laut Quelle. "
               "Die Fundstellenprüfung ist technisch und keine fachliche Bestätigung.")
    st.dataframe(pd.DataFrame([{
        "Feld": r.field_name, "Jahr": r.year, "Originalbezeichnung": r.label_original, "gedruckt": r.printed,
        "Einheit": r.unit, "verwendet": r.used, "Status": r.status, "Dokument": r.document, "PDF-Seite": r.pdf_page,
        "gedr. Seite": r.printed_page, "Beleg": r.evidence, "Fundstellenprüfung": r.check, "Korrektur": r.correction,
        "Abgrenzung": r.field_note} for r in tv.raw]), hide_index=True, width="stretch",
        column_config={"Jahr": st.column_config.NumberColumn(format="%d"),
                       "Beleg": st.column_config.TextColumn(width="large")})

    st.markdown("##### 4. Fehlende Eingaben, Annahmen und offene fachliche Fragen")
    any_limit = False
    for y, items in tv.limits.items():
        for it in items:
            any_limit = True
            st.warning(f"{y}: {it}")
    if not any_limit:
        st.caption("Keine fehlenden Eingaben oder Annahmen für diese Kennzahl.")
    for op in tv.open_points:
        st.info(f"**{op.point_id} – {escape(op.title)}:** {escape(op.summary)}  \nFundstellen: {escape(op.sources)}",
                icon=":material/help:")


# ==========================================================================
# 7. ROI-Baum
# ==========================================================================
def _roi_dot(res, year: int, prev: Optional[int]) -> str:
    tree = res.roi[year]
    ptree = res.roi.get(prev) if prev else None
    out = ['digraph G { rankdir=LR; ranksep=0.35; nodesep=0.12; node [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#1f3fbf", '
           'fontname="Helvetica", fontsize=10]; edge [color="#8a94a6"];']
    for n in tree.nodes:
        pv = ptree.get(n.node_id) if ptree else None
        label = f"{n.label}\\n{year}: {node_value(n.value, n.unit)}"
        if pv is not None:
            label += f"\\n{prev}: {node_value(pv.value, pv.unit)}"
        if n.formula and n.kind == "kennzahl":
            label += f"\\n({n.formula})"
        fill = {"rest": "#fff4e5", "fehlt": "#eef0f4", "kennzahl": "#eef2fb"}.get(n.kind, "#ffffff")
        out.append(f'"{n.node_id}" [label="{label.replace(chr(34), chr(39))}", fillcolor="{fill}"];')
        if n.parent:
            out.append(f'"{n.parent}" -> "{n.node_id}";')
    out.append("}")
    return "\n".join(out)


def page_roi() -> None:
    st.title("ROI-Baum")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    res = get_result(case)
    st.caption("ROI = (A / Umsatz) × (Umsatz / SBS) = (A / EK) × (EK / SBS) = A / SBS mit Jahresendwerten. A/EK ist eine "
               "Baumgröße und nicht E8. Orange = Restgröße, grau = nicht verfügbar. Keine Ampel für absolute Größen.")
    with st.container(key="card_roi"):
        st.graphviz_chart(_roi_dot(res, res.t, res.t1), width="stretch")
    with st.container(key="card_roi_tbl"):
        st.markdown("#### Werte und Veränderung")
        rows = []
        for n in res.roi[res.t].nodes:
            pv = res.roi[res.t1].get(n.node_id) if res.t1 else None
            ch = "–"
            if pv and pv.value is not None and n.value is not None:
                d = n.value - pv.value
                ch = (f"{d * 100:+.2f} PP" if n.unit == "quote" else f"{d:+.4f}" if n.unit == "faktor"
                      else f"{d:+,.0f}").replace(",", "X").replace(".", ",").replace("X", ".")
            rows.append({"Größe": n.label, str(res.t1): node_value(pv.value, pv.unit) if pv else "–",
                         str(res.t): node_value(n.value, n.unit), "Veränderung": ch, "Art": n.kind,
                         "Formel/Hinweis": " · ".join(x for x in (n.formula, n.note) if x)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        for x in res.roi[res.t].notes:
            st.caption(x)
        st.markdown(controls_table([c for y in res.years for c in res.roi[y].controls]), unsafe_allow_html=True)


# ==========================================================================
# 8. Branchenvergleich
# ==========================================================================
NO_DS = "(kein Datensatz – Vergleich nicht verfügbar)"


def page_industry() -> None:
    st.title("Branchenvergleich")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    res = get_result(case)
    ds = load_datasets()
    with st.container(key="card_ds"):
        st.markdown("#### Datensatz wählen (O-7)")
        st.write(industry_hint(case.meta["company"].value))
        options = [NO_DS] + list(ds)
        cur = case.industry_dataset if case.industry_dataset in ds else NO_DS
        choice = st.selectbox("Bundesbank-Datensatz", options, index=options.index(cur),
                              format_func=lambda k: ds[k].label if k in ds else k, key=f"ds_{case.case_id}")
        new = choice if choice in ds else None
        if new != case.industry_dataset:
            case.industry_dataset = new
            st.rerun()
        if new:
            meta = ds[new].meta
            st.markdown(f"**Herausgeber:** {escape(meta['herausgeber'])} · **Publikation:** {escape(meta['publikation'])}"
                        f" · **Ausgabe:** {escape(meta['ausgabe'])} · **Seite:** {escape(meta['seite_tabelle'])}  \n"
                        f"**Branche:** {escape(meta['branche'])} ({escape(meta['wz_code'])}) · **Größenklasse:** "
                        f"{escape(meta['groessenklasse'])} · **Rechtsform:** {escape(meta['rechtsform'])} · "
                        f"**Statistik:** {escape(meta['statistik'])} · **Bezugsjahre:** "
                        f"{', '.join(map(str, ds[new].years()))}  \n**Prüfstatus:** {escape(meta['pruefstatus'])}  \n"
                        f"{escape(meta['pruefnotiz'])}  \nQuelle: {escape(meta['quelle_url'])}")
            st.caption(f"Referenzdatei-Version: {DATA_VERSION}")
    comps = compare(res, case.industry_dataset)
    with st.container(key="card_cmp"):
        st.markdown(f"#### Neutraler Abstand {res.t}")
        rows = []
        for c in comps:
            if c.year != res.t:
                continue
            md = METRIC_BY_ID[c.metric_id]
            rows.append({"Kurskennzahl": f"{md.code} {md.name}", "Unternehmen": metric_value(c.company, short=True),
                         "Branche": (c.ref.printed + (" %" if c.ref.unit == "%" else "")) if c.ref else "nicht verfügbar",
                         "Branchenjahr": c.ref.year if c.ref else "–", "Abstand": distance_text(c),
                         "Vergleichbarkeit": c.comparability})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Der Abstand ist eine rechnerische Differenz (Unternehmen − Branche) ohne Urteil. Branchenwerte werden "
                   "nie geschätzt; ohne passenden Datensatz gilt „nicht verfügbar“.")
        for c in comps:
            if c.year == res.t and c.ref is not None:
                with st.expander(f"Einschränkungen {METRIC_BY_ID[c.metric_id].code} "
                                 f"({METRIC_BY_ID[c.metric_id].name})"):
                    st.markdown(f"Bundesbank-Definition: {escape(c.ref.definition)}")
                    for lim in c.limits:
                        st.markdown(f"- {escape(lim)}")


# ==========================================================================
# 9. Würdigung und offene Fragen
# ==========================================================================
QUAL_COLS = ["Aussage", "Beleg (optional)", "Seite (optional)", "Status"]
QUAL_STATUS = ["Notiz", "offene Frage", "fachlich geprüft"]


def _on_qual_edit(editor_key: str, section: str) -> None:
    case = get_case()
    if case is None:
        return
    recs = apply_delta(case.qualitative.get(section, []), st.session_state.get(editor_key, {}), QUAL_COLS)
    case.qualitative[section] = [r for r in recs if str(r.get("Aussage") or "").strip()]
    bump_editor()


def page_qual() -> None:
    st.title("Würdigung und offene Fragen")
    case = _require_case()
    if case is None:
        return
    st.write("Qualitative Eingaben werden von Menschen erfasst und erscheinen unverändert im Bericht. Die App erzeugt "
             "hier keine Bewertung und keine Vorschläge. Ein Beleg ist optional, aber empfohlen.")
    for sec, title in QUAL_SECTIONS:
        with st.container(key=f"card_q_{sec}"):
            st.markdown(f"#### {title}")
            ekey = f"q_{sec}_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
            st.data_editor(pd.DataFrame(case.qualitative.get(sec, []), columns=QUAL_COLS), key=ekey,
                           num_rows="dynamic", hide_index=True, width="stretch",
                           column_config={"Aussage": st.column_config.TextColumn(width="large"),
                                          "Status": st.column_config.SelectboxColumn(options=QUAL_STATUS)},
                           on_change=_on_qual_edit, args=(ekey, sec))


# ==========================================================================
# 10. Bericht und Export
# ==========================================================================
def page_export() -> None:
    st.title("Bericht und Export")
    case = _require_case()
    if case is None:
        return
    res = get_result(case)
    with st.container(key="card_summary"):
        st.markdown("#### Zusammenfassung")
        for line in summary_lines(case, res):
            st.markdown(f"- {escape(line)}")
        if res.open_reclass_count():
            st.warning("Offene Entscheidungen: Der Export ist möglich und wird als **vorläufig** gekennzeichnet.")
    with st.container(key="card_download"):
        st.markdown("#### Downloads")
        company = (case.meta["company"].value or "Analyse").split("(")[0].strip().replace(" ", "_").replace("&", "und")
        base = f"Bilanzanalyse_{company}_{res.t or ''}" + ("_DEMO" if case.mode == MODE_DEMO else "")
        pdf_key = (res.fingerprint, tuple(res.selected), case.industry_dataset, repr(case.qualitative))
        if st.session_state.get("pdf_cache_key") != pdf_key:
            st.session_state["pdf_cache_key"] = pdf_key
            st.session_state["pdf_cache"] = build_pdf(case, res)
        st.download_button("PDF-Bericht herunterladen", data=st.session_state["pdf_cache"], file_name=base + ".pdf",
                           mime="application/pdf", type="primary", key="btn_pdf", icon=":material/download:",
                           on_click="ignore")
        st.download_button("Analysefall als JSON (ohne Schlüssel, ohne PDF-Inhalt)", data=export_case(case),
                           file_name=base + ".json", mime="application/json", key="btn_json", on_click="ignore")
        csv = pd.DataFrame([v.to_dict() for v in case.values]).to_csv(index=False).encode("utf-8")
        st.download_button("Rohdaten als CSV", data=csv, file_name=base + "_Rohdaten.csv", mime="text/csv",
                           key="btn_csv", on_click="ignore")
        st.caption("Der Bericht ist ein Analysevorschlag zur fachlichen Prüfung und enthält kein Kreditvotum.")
