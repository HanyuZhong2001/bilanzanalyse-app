"""Seiten der Anwendung (Oberfläche auf Deutsch), gegliedert nach Abbildung 1 der Konzeption.

1 Daten einlesen       – Geschäftsbericht hochladen (Mensch) · KI liest aus · Werte prüfen und bestätigen (Mensch)
                         · automatische Prüfung auf Widersprüche (fester Code)
2 Daten aufbereiten    – Strukturbilanz nach festen Regeln (Code) · C/D-Vorschläge · jeden Vorschlag bestätigen
                         (Mensch) · Erfolgsspaltung A–D (Code)
3 Kennzahlen berechnen – Vergleichsbranche wählen (Mensch) · Kennzahlen im Zeit- und Branchenvergleich mit Pfeil,
                         Farbe, Satz (Code)
4 ROI-Baum             – ROI-Baum für beide Jahre (Code) · Ergebnisse bewerten (Mensch)
5 Prüfung und Freigabe – Prüfliste (prüfende Person) · freigegeben -> PDF-Bericht · nicht freigegeben -> Rückfrage

Alle Ergebnisse stammen aus `state.get_result(case)` – demselben Objekt, das auch der PDF-Bericht nutzt.
"""
from __future__ import annotations

import re
from datetime import datetime
from html import escape
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st

from .. import completion, config
from ..calc.inputs import Inputs
from ..calc.ratios import METRIC_BY_ID, METRICS, PLANNED, UNIT_FACTOR, UNIT_QUOTE
from ..calc.split import check_overlap_conflict, propose_standard_reclasses
from ..calc.structure import NOT_DETERMINED, RESERVE_GROUPS, RS_DONE, RS_INCLUDED, RS_NONE, RS_OPEN
from ..case_io import export_case
from ..definitions import METHODOLOGY, OPEN_POINTS
from ..fields import FIELD_BY_ID, SCOPE_CORE
from ..fmt import amount, metric_change, metric_value, node_value, ref_value
from ..industry import DATA_VERSION, LIMITED_NOTE, active_dataset, compare, distance_text, industry_hint, load_datasets, suggest_dataset, year_note
from ..laientexte import TEXT_STATUS, lay_view
from ..methods import POT_LABELS, POT_NOTE
from ..models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    AVAILABILITY_LABELS,
    HR_ASSET,
    HR_LIABILITY,
    META_KEYS,
    MODE_DEMO,
    CONFIRM_SINGLE,
    CONFIRM_TEST,
    MODE_FRAME_ONLY,
    MODE_LABELS,
    QUAL_REQUIRED,
    QUAL_SECTIONS,
    RC_ACCEPTED,
    RC_PROPOSED,
    RC_REJECTED,
    RC_STATUSES,
    STATUS_MISSING,
    STATUS_SHORT,
    STATUS_UNCLEAR,
    WF_LIMITED,
    WF_QUERY,
    WF_RELEASED,
    WF_REVIEW,
    WF_TEST,
    AnalysisCase,
    HiddenReserve,
    Reclassification,
)
from ..note_search import search_hint_for
from ..numbers import format_value
from ..pdf_export import build_pdf
from ..pdf_reader import PdfProblem
from ..pipeline import can_extract, new_case_from_pdf, run_ai_extraction
from ..state import (
    apply_correction,
    bump_editor,
    extraction_cache,
    get_case,
    get_doc,
    get_result,
    set_availability,
    set_case,
    value_for,
)
from ..summary import summary_lines
from ..testdata import build_test_case
from ..workflow import (
    case_status,
    check_counts,
    checklist_items,
    current_reasons,
    data_gaps,
    Gap,
    is_released,
    is_checked,
    is_test_run,
    release_kind,
    set_gap_reasons,
    sync_release,
    unchecked_preview,
    confirm_values,
    frame_blockers,
    provisional_reasons,
    ready_for_review,
    release,
    send_back,
    step_states,
    submit,
    unconfirm_value,
    unconfirmed,
    values_to_confirm,
)
from .import_ui import confirm_replace, in_progress, mapping_card, template_block, upload_block
from .common import status_card, apply_delta, controls_table, lines_table, mode_banner, show_messages
from .style import chip, status_legend

PAGES: dict[str, st.Page] = {}
CONFIRM_LABELS = {CONFIRM_SINGLE: "einzeln geprüft", CONFIRM_TEST: "per „Alle Werte abhaken“"}


def build_pages() -> dict[str, st.Page]:
    PAGES.update({
        "report": st.Page(page_report, title="Geschäftsbericht hochladen", icon=":material/upload_file:",
                          url_path="bericht", default=True),
        "data": st.Page(page_data, title="Werte prüfen und bestätigen", icon=":material/fact_check:", url_path="daten"),
        "structure": st.Page(page_structure, title="Strukturbilanz", icon=":material/account_balance:",
                             url_path="strukturbilanz"),
        "split": st.Page(page_split, title="Erfolgsspaltung A–D", icon=":material/call_split:",
                         url_path="erfolgsspaltung"),
        "industry": st.Page(page_industry, title="Vergleichsbranche wählen", icon=":material/compare_arrows:",
                            url_path="branche"),
        "metrics": st.Page(page_metrics, title="Kennzahlen im Zeit- und Branchenvergleich", icon=":material/bar_chart:",
                           url_path="kennzahlen"),
        "roi": st.Page(page_roi, title="ROI-Baum", icon=":material/account_tree:", url_path="roi"),
        "qual": st.Page(page_qual, title="Ergebnisse bewerten", icon=":material/rate_review:", url_path="bewertung"),
        "review": st.Page(page_review, title="Prüfliste und Freigabe", icon=":material/verified:", url_path="freigabe"),
        "export": st.Page(page_export, title="PDF-Bericht", icon=":material/picture_as_pdf:", url_path="export"),
    })
    return PAGES


NAV_SECTIONS = [
    ("1 · Daten einlesen", ["report", "data"]),
    ("2 · Daten aufbereiten", ["structure", "split"]),
    ("3 · Kennzahlen berechnen", ["industry", "metrics"]),
    ("4 · ROI-Baum", ["roi", "qual"]),
    ("5 · Prüfung und Freigabe", ["review", "export"]),
]


# ==========================================================================
# Gemeinsame Hilfen
# ==========================================================================
def _roles(*parts: tuple[str, str]) -> None:
    """Rollen des Schritts wie in Abbildung 1: KI (blau), Mensch (braun), fester Code (grün)."""
    colors = {"KI": "#2f5d9c", "Mensch": "#8a5a1c", "Fester Code": "#2e7d4f"}
    st.markdown(" ".join(f'<span class="ba-chip" style="background:{colors[r]}">{escape(r)}: {escape(t)}</span>'
                         for r, t in parts), unsafe_allow_html=True)


def _require_case() -> Optional[AnalysisCase]:
    case = get_case()
    if case is None:
        with st.container(key="card_nocase"):
            st.info("Keine Analyse geladen. Bitte unter „Geschäftsbericht hochladen“ einen Bericht hochladen oder den "
                    "Demofall laden. Hinweis: Nach dem Neuladen der Browserseite beginnt eine neue, leere Sitzung.")
            st.page_link(PAGES["report"], label="Zu „Geschäftsbericht hochladen“", icon=":material/arrow_forward:")
        return None
    sync_release(case)
    mode_banner(case)
    return case


def _require_values(case: AnalysisCase) -> bool:
    if not case.values:
        st.info("Für diesen Analysefall liegen noch keine Rohwerte vor. Ergebnisse sind daher nicht berechenbar.")
        st.page_link(PAGES["report"], label="Zu „Geschäftsbericht hochladen“", icon=":material/arrow_back:")
        return False
    blockers = frame_blockers(case)
    if blockers:
        st.error("Ergebnisse werden erst berechnet, wenn der Berichtsrahmen eindeutig ist. Bitte zuerst entscheiden: "
                 + "; ".join(blockers))
        st.page_link(PAGES["report"], label="Berichtsrahmen festlegen", icon=":material/arrow_back:")
        return False
    return True


def _provisional(case: AnalysisCase, res) -> None:
    """Kennzeichnung jeder Ergebnisseite: ungeprüfte Vorschau, danach Lücken mit Wirkung und direkter Eingabe."""
    text = unchecked_preview(case)
    if text:
        st.warning(text, icon=":material/visibility:")
    gaps = data_gaps(case, res)
    if gaps:
        is_open = len(gaps) <= 3 or st.session_state.get("fix_gap") in {g.key for g in gaps}
        with st.expander(("Vorläufig: 1 Angabe fehlt" if len(gaps) == 1 else f"Vorläufig: {len(gaps)} Angaben fehlen")
                         + " – hier ergänzen", expanded=is_open, icon=":material/edit_note:"):
            _gap_list(case, gaps)
    other = [r for r in provisional_reasons(case, res) if "Umbuchungsvorschläge" in r]
    if other:
        st.caption("Stand vorläufig: " + "; ".join(other) + ".")


def _gap_list(case: AnalysisCase, gaps: list[Gap]) -> None:
    """Je Lücke: Wirkung und ein Knopf, der die geführte Eingabe öffnet."""
    current = st.session_state.get("fix_gap")
    for g in gaps:
        st.markdown(f"**{escape(g.text)}**<div class='ba-note'>betrifft: "
                    f"{escape(', '.join(g.affected) or 'nur Kontrollen')}</div>", unsafe_allow_html=True)
        if current == g.key:
            _gap_form(case, g)
        elif st.button("Jetzt ergänzen", key=f"fix_{g.key}", icon=":material/edit:"):
            st.session_state["fix_gap"] = g.key
            st.rerun()


def _gap_form(case: AnalysisCase, gap: Gap) -> None:
    """Geführte Eingabe: was fehlt, wo es steht, Antwort je Jahr, Seite, speichern."""
    with st.container(border=True, key=f"form_{gap.key}"):
        what, place = completion.explain(gap), completion.where(case, gap)
        if what:
            st.markdown(f"**Was fehlt?** {escape(what)}")
        if place:
            st.markdown(f"**Wo steht es?** {escape(place)}")
        base, answers = f"{case.case_id}_{gap.key}", {}
        opts = completion.options(gap)
        for y in gap.years:
            hint = completion.suggest(case, gap, y)
            if hint is not None:
                st.info(f"Vorschlag für {y}: **{amount(hint.value)}**. {hint.text}", icon=":material/lightbulb:")
            zero = hint is not None and hint.value == 0
            choice = st.radio(f"{y}: Was steht im Bericht?", opts, key=f"opt_{base}_{y}",
                              index=opts.index(completion.OPT_ZERO) if zero else 0)
            vals = {}
            known = [v for f in gap.fields if (v := case.get(f, y)) is not None and v.effective_value is not None]
            if known:
                st.caption("Bereits gelesen: " + "; ".join(f"{v.field_name} {amount(v.effective_value)} ({v.location or '–'})"
                                                           for v in known))
            if choice == completion.OPT_AMOUNT:
                for f in completion.open_fields(case, gap, y):
                    v = case.get(f, y)
                    unit = (v.unit if v else None) or "Mio."
                    unit = unit if "Aktie" in unit or "Stück" in unit else f"{unit} {case.base_currency() or ''}".strip()
                    vals[f] = st.number_input(f"{FIELD_BY_ID[f].name} {y} ({unit})", key=f"val_{base}_{f}_{y}",
                                              value=hint.value if hint is not None else None, step=None, format="%.10g",
                                              placeholder="Betrag wie im Bericht")
            answers[y] = (choice, vals)
        ref = st.text_input("Seite im Bericht", value=completion.default_ref(case, gap), key=f"ref_{base}",
                            placeholder="z. B. PDF-S. 256")
        name = case.workflow.editor
        if not name:
            name = st.text_input("Ihr Name (dann gilt die Eingabe als geprüft)", key=f"name_{base}")
        c1, c2 = st.columns(2)
        if c1.button("Speichern und neu berechnen", type="primary", key=f"save_{gap.key}", width="stretch"):
            problems = completion.save(case, gap, answers, ref, name)
            for x in problems:
                st.error(x)
            if not problems:
                case.workflow.editor = case.workflow.editor or name.strip()
                st.session_state.pop("fix_gap", None)
                bump_editor()
                st.toast("Gespeichert. Alle Ergebnisse wurden neu berechnet.")
                st.rerun()
        if c2.button("Abbrechen", key=f"cancel_{gap.key}", width="stretch"):
            st.session_state.pop("fix_gap", None)
            st.rerun()


def _year_label(res) -> str:
    return f"{res.t1} / {res.t}" if res.t1 else str(res.t)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _num(x) -> Optional[float]:
    return None if x is None or (isinstance(x, float) and pd.isna(x)) else float(x)


def _editor_name_input(case: AnalysisCase, key: str) -> str:
    def _store():
        case.workflow.editor = (st.session_state.get(key) or "").strip()

    st.text_input("Bearbeitende Person (Name)", value=case.workflow.editor, key=key, on_change=_store,
                  help="Wird beim Bestätigen der Werte und bei der Übergabe zur Prüfung vermerkt. Keine Benutzerkonten.")
    return case.workflow.editor


def _reviewer_notes(ids) -> None:
    for pid in ids:
        op = OPEN_POINTS.get(pid)
        if op:
            st.markdown(f"- **{escape(op.title)}** ({escape(op.status)}): {escape(op.summary)}  \n"
                        f"  <span class='ba-note'>Quelle: {escape(op.sources)} · Kennung {op.point_id}</span>",
                        unsafe_allow_html=True)


# ==========================================================================
# Schritt 1a – Geschäftsbericht hochladen
# ==========================================================================
def _start_analysis(data: bytes, filename: str) -> None:
    try:
        with st.spinner("PDF wird vollständig gelesen und der Berichtsrahmen erkannt …"):
            case, doc = new_case_from_pdf(data, filename)
    except PdfProblem as exc:
        st.session_state["upload_error"] = str(exc)
        return
    st.session_state.pop("upload_error", None)
    set_case(case, doc)  # alter Fall (auch Demofall) wird vollständig ersetzt – keine Übernahme von Werten
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("warning", msg))
        return
    problem = config.config_problem()
    if problem:
        case.messages.append(("warning", f"Berichtsrahmen erkannt, aber keine Werte extrahiert. {problem} "
                                         "Es werden keine Beispieldaten eingesetzt."))
        return
    with st.spinner(f"KI-Extraktion läuft (Haupttabellen, dann Anhang; {config.provider_label()}, Modell "
                    f"{config.active_model()}) – das kann einige Minuten dauern …"):
        run_ai_extraction(case, doc, cache=extraction_cache())


def _api_diagnosis() -> None:
    """Manuell startbare Verbindungsdiagnose (keine PDF-Inhalte, kein Schlüssel in der Anzeige)."""
    with st.expander("API-Verbindung prüfen (GWDG SAIA)", icon=":material/network_check:"):
        st.caption("Prüft nur auf Klick: 1. Konfiguration, 2. Modellliste und gewähltes Modell, 3. kurzer "
                   "Generierungsaufruf, 4. JSON-Testantwort. Es werden keine Berichtsinhalte gesendet; je Prüfung "
                   "höchstens drei kleine Anfragen (zählen zum SAIA-Kontingent).")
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


def _meta_editor(case: AnalysisCase) -> None:
    blockers = frame_blockers(case)
    rows = [{"Angabe": label, "Wert": case.meta[k].value or "", "bestätigt": case.meta[k].confirmed,
             "Sicherheit": ("Entscheidung erforderlich" if any(b.startswith(case.meta[k].label) for b in blockers)
                            else "unsicher" if case.meta[k].uncertain and not case.meta[k].confirmed else "erkannt"),
             "Herkunft": case.meta[k].source, "Hinweis": case.meta[k].note} for k, label in META_KEYS]
    rev = st.session_state.get("editor_rev", 0)
    edited = st.data_editor(pd.DataFrame(rows), key=f"meta_editor_{case.case_id}_{rev}", hide_index=True,
                            width="stretch", disabled=["Angabe", "Sicherheit", "Herkunft", "Hinweis"],
                            column_config={"Wert": st.column_config.TextColumn("Wert ✎"),
                                           "bestätigt": st.column_config.CheckboxColumn("bestätigt ✎")})
    changed = False
    for (key, _), new, conf in zip(META_KEYS, edited["Wert"].tolist(), edited["bestätigt"].tolist()):
        mf = case.meta[key]
        new = (new or "").strip() or None
        if new != (mf.value or None):
            mf.value, mf.source, mf.uncertain, mf.confirmed = new, "manuell", new is None, new is not None
            mf.note = "Manuell gesetzt."
            changed = True
        elif bool(conf) != mf.confirmed:
            mf.confirmed = bool(conf)
            if mf.confirmed:
                mf.note = (mf.note + " Vom Menschen bestätigt.").strip()
            changed = True
    if changed:
        case.change_log.append({"zeit": _now(), "feld": "Berichtsrahmen", "jahr": None, "original": None, "alt": None,
                                "neu": "geändert/bestätigt", "grund": "Nutzereingabe"})
        bump_editor()
        st.rerun()
    pl = case.meta["pl_method"]
    if any(b.startswith(pl.label) for b in blockers):
        st.warning(f"GuV-Verfahren widersprüchlich bzw. unsicher: {pl.note or pl.value}. Bitte festlegen – vorher "
                   "werden keine Ergebnisse berechnet.")
        choice = st.radio("GuV-Verfahren laut Konzern-GuV", ["Umsatzkostenverfahren", "Gesamtkostenverfahren"],
                          index=None, horizontal=True, key=f"pl_choice_{case.case_id}")
        if choice and st.button("Festlegung übernehmen", key=f"btn_pl_{case.case_id}"):
            pl.value, pl.source, pl.uncertain, pl.confirmed = choice, "manuell entschieden", False, True
            pl.note = (pl.note + f" Entscheidung: {choice}.").strip()
            case.change_log.append({"zeit": _now(), "feld": "GuV-Verfahren", "jahr": None, "original": None, "alt": None,
                                    "neu": choice, "grund": "Widerspruch Heuristik/KI vom Menschen entschieden"})
            bump_editor()
            st.rerun()
    elif blockers:
        st.warning("Vor der Berechnung bitte entscheiden (Wert korrigieren oder „bestätigt“ setzen): " + "; ".join(blockers))
    if case.meta["standard"].value == "HGB" or case.meta["statement_type"].value == "Einzelabschluss":
        st.warning("HGB-/Einzelabschlüsse werden nicht analysiert (nicht unterstützter Bereich). Ist die Erkennung falsch, "
                   "korrigieren Sie bitte den Wert.")


def _load_sample(which: str, force: bool = False) -> None:
    """Demo-/Testdaten nur auf Klick; ein Fall in Bearbeitung wird erst nach Zustimmung ersetzt."""
    if in_progress(get_case()) and not force:
        st.session_state["pending_sample"] = which
        st.rerun()
    if which == "test":
        set_case(build_test_case(), None)
    else:
        from ..demo.builder import build_demo_case

        set_case(build_demo_case(), None)
    for k in ("pending_sample", "pending_import"):
        st.session_state.pop(k, None)
    st.session_state["show_upload"] = False
    st.rerun()


def page_report() -> None:
    case = get_case()
    st.title("Schritt 1 · Geschäftsbericht hochladen")
    _roles(("Mensch", "lädt den Geschäftsbericht hoch"), ("KI", "liest Pflichtfelder mit Seite und Textstelle aus"))
    mode_banner(case)

    with st.container(key="card_intro"):
        st.markdown("#### Zweck")
        st.write("Die Anwendung erstellt aus einem IFRS-Konzernabschluss einen **Analysevorschlag zur fachlichen "
                 "Prüfung** aus Kreditgebersicht: Strukturbilanz, Erfolgsspaltung, Kennzahlen zu Finanz- und Erfolgslage, ROI-Baum, "
                 "Zeit- und Branchenvergleich. Analysezeitraum ist das Geschäftsjahr des hochgeladenen Berichts mit "
                 "Vorjahr. Sie vergibt **keinen Kreditscore und kein Kreditvotum**.")
        c1, c2 = st.columns(2)
        if c1.button("Eigene Datei analysieren", type="primary", key="btn_own", width="stretch",
                     help="Öffnet den Upload. Der aktuelle Fall bleibt bestehen, bis Sie die neue Datei starten."):
            st.session_state["show_upload"] = True
            st.rerun()
        if c2.button("Demofall adidas 2024 laden", key="btn_demo", width="stretch",
                     help="Hinterlegte Beispieldaten, ohne API-Aufruf, über denselben Rechenkern."):
            _load_sample("demo")
        with st.popover("Weitere Optionen"):
            if st.button("Technischen Testdatensatz laden (simuliert)", key="btn_test"):
                _load_sample("test")
        if st.session_state.get("pending_sample") and in_progress(case):
            if confirm_replace("sample") and st.button("Jetzt laden", key="btn_sample_go"):
                _load_sample(st.session_state["pending_sample"], force=True)
        if case is None:
            st.info("Keine Analyse geladen. Laden Sie einen Geschäftsbericht hoch oder öffnen Sie den Demofall. "
                    "Daten bleiben nur in dieser Browsersitzung erhalten; nach dem Neuladen der Seite beginnt eine neue, "
                    "leere Sitzung (Zwischenstand bei Bedarf als JSON sichern).")

    api = config.api_status()
    if case is None or case.mode != MODE_DEMO or st.session_state.get("show_upload"):
        with st.container(key="card_upload"):
            st.markdown("#### Datei hochladen")
            problem = config.config_problem()
            if not problem:
                st.success(f"KI-Extraktion konfiguriert: {api['provider_label']} · Modell `{api['model']}`"
                           + (f" · `{api['base_url']}`" if api["provider"] == config.PROVIDER_SAIA else
                              f" · Effort `{api['effort']}`") + ". Die Extraktionsqualität dieses Modells ist "
                           "nicht systematisch validiert – jeder Wert wird im nächsten Schritt geprüft und bestätigt.")
            else:
                st.warning(f"{problem} PDF lesen, Rahmen erkennen, manuelle Eingabe, Demofall und Export funktionieren "
                           "trotzdem. Schlüssel nur in `.streamlit/secrets.toml` bzw. den Secrets der Streamlit "
                           "Community Cloud hinterlegen.")
            st.caption(config.data_flow_text())
            _api_diagnosis()
            upload_block(_start_analysis)
            template_block(case)

    if mapping_card():
        return
    if case is None:
        return
    with st.container(key="card_status"):
        st.markdown("#### Bearbeitungsstatus")
        status_card(case_status(case, get_result(case) if case.values and not frame_blockers(case) else None))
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
        if case.mode == MODE_FRAME_ONLY and doc is not None and not config.config_problem() and can_extract(case)[0]:
            if st.button("KI-Extraktion für dieses Dokument starten", key="btn_extract_now"):
                with st.spinner("KI-Extraktion läuft …"):
                    run_ai_extraction(case, doc, cache=extraction_cache())
                st.rerun()
        if case.values:
            st.page_link(PAGES["data"], label="Weiter: Werte anhand der Fundstelle prüfen und bestätigen",
                         icon=":material/arrow_forward:")

    with st.container(key="card_frame"):
        st.markdown("#### Erkannter Berichtsrahmen")
        st.caption("Widersprüchliche oder unsichere Angaben (z. B. GuV-Verfahren laut KI und Textsuche) müssen vom "
                   "Menschen korrigiert oder bestätigt werden, bevor Ergebnisse berechnet werden.")
        _meta_editor(case)

    if case.page_selection_info or case.extraction_log:
        with st.expander("Details für Prüfer: geprüfte Abschnitte und Extraktionsprotokoll"):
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
                st.dataframe(pd.DataFrame([{
                    "Stufe": r["stage"], "Dokument": r["doc_role"], "Seiten": len(r["pages"]),
                    "Felder": len(r["field_ids"]), "Zeichen": r.get("chars"), "Cache": "ja" if r["cached"] else "nein",
                    "Modell": (r.get("info") or {}).get("model"), "Prompt": (r.get("info") or {}).get("prompt_version"),
                    "Eingabe-Tokens": (r.get("info") or {}).get("input_tokens"),
                    "Fehler": r.get("error") or ""} for r in case.extraction_log]), hide_index=True, width="stretch")
            st.caption("Cache-Schlüssel: Dokument-Hash, Prompt-/Schemaversion, Modell, Seiten und Felder. Navigation löst "
                       "keine neue Extraktion aus.")


# ==========================================================================
# Schritt 1b – Werte prüfen und bestätigen
# ==========================================================================
REF_COL = "Fundstelle der Korrektur"
AV_BY_LABEL = {v: k for k, v in AVAILABILITY_LABELS.items()}


def _on_values_edit(editor_key: str, value_keys: list[str]) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    by_key = {v.key: v for v in case.values}
    name = case.workflow.editor
    for idx, changes in delta.get("edited_rows", {}).items():
        v = by_key.get(value_keys[int(idx)])
        if v is None:
            continue
        reason = changes.get("Korrekturgrund", v.correction_reason) or ""
        touched = False
        if "Verfügbarkeit" in changes:
            new_av = AV_BY_LABEL.get(changes["Verfügbarkeit"], v.availability)
            set_availability(case, v, new_av, reason, changes.get("enthalten in", v.contained_in) or "")
            touched = True
        elif "enthalten in" in changes:
            v.contained_in = changes["enthalten in"] or ""
            touched = True
        if "Korrigierter Wert" in changes or "Korrekturgrund" in changes:
            new_val = changes.get("Korrigierter Wert", v.corrected_value)
            if isinstance(new_val, float) and pd.isna(new_val):
                new_val = None
            apply_correction(case, v, None if new_val is None else float(new_val), reason)
            touched = True
        if REF_COL in changes:
            v.correction_ref = (changes[REF_COL] or "").strip()
        if "geprüft" in changes:
            if changes["geprüft"]:
                confirm_values(case, [v], name)
            else:
                unconfirm_value(case, v)
        elif touched:
            confirm_values(case, [v], name)  # eine menschliche Korrektur ist zugleich eine Prüfung
    bump_editor()


def _missing_card(case: AnalysisCase) -> None:
    """Fehlende Angaben geführt ergänzen (dieselbe Eingabe wie auf den Ergebnisseiten)."""
    if frame_blockers(case):
        return
    gaps = data_gaps(case, get_result(case))
    with st.container(key="card_missing"):
        st.markdown("#### Fehlende Angaben ergänzen")
        if not gaps:
            st.success("Keine Pflichtangabe fehlt.")
            return
        st.write("Zu jeder Lücke zeigt die App, was gesucht wird und wo es im Bericht steht. Nach dem Speichern wird alles "
                 "neu berechnet. Nicht gefundene Angaben dürfen offen bleiben; sie werden vor der Freigabe begründet.")
        _gap_list(case, gaps)


def _correct_form(case: AnalysisCase, v) -> None:
    """Falsch gelesenen Wert mit einem Betrag und der Seite berichtigen."""
    st.markdown("**Stimmt der Wert nicht?** Richtigen Betrag und Seite eintragen; der gelesene Wert bleibt gespeichert.")
    k = f"{case.case_id}_{v.key}_{st.session_state.get('editor_rev', 0)}"
    c1, c2 = st.columns(2)
    new = c1.number_input(f"Richtiger Betrag ({v.unit or 'Mio.'} {v.currency or ''})".replace(" )", ")"), value=None,
                          step=None, format="%.10g", key=f"fixval_{k}", placeholder="Betrag wie im Bericht")
    ref = c2.text_input("Seite im Bericht", value=v.correction_ref or (f"PDF-S. {v.pdf_page}" if v.pdf_page else ""),
                        key=f"fixref_{k}")
    c1, c2 = st.columns(2)
    if c1.button("Berichtigung speichern", key="btn_fix_value", width="stretch", disabled=new is None):
        v.correction_ref = ref.strip()
        apply_correction(case, v, float(new), "falsch gelesenen Betrag anhand des Berichts berichtigt")
        confirm_values(case, [v], case.workflow.editor)
        bump_editor()
        st.rerun()
    if c2.button("Gelesener Wert stimmt", key="btn_value_ok", width="stretch",
                 disabled=v.effective_value is None or v.checked_individually):
        confirm_values(case, [v], case.workflow.editor)
        bump_editor()
        st.rerun()


def page_data() -> None:
    st.title("Schritt 1 · Werte prüfen und bestätigen")
    case = _require_case()
    if case is None:
        return
    _roles(("Mensch", "prüft jeden Wert anhand der Fundstelle und bestätigt"),
           ("Fester Code", "prüft automatisch auf Widersprüche"))
    blockers = frame_blockers(case)
    if blockers:
        st.error("Berichtsrahmen nicht eindeutig: " + "; ".join(blockers))
        st.page_link(PAGES["report"], label="Berichtsrahmen festlegen", icon=":material/arrow_back:")
    with st.container(key="card_data"):
        st.markdown("#### Rohwerte mit Belegen")
        st.write("Prüfen Sie jeden Pflichtwert anhand der Fundstelle (PDF-Seite, Originalbezeichnung, Beleg) und setzen "
                 "Sie „geprüft“. Korrekturen werden zusätzlich zum unveränderten Originalwert gespeichert. "
                 "„Verfügbarkeit“ unterscheidet fehlende Werte von „nicht separat ausgewiesen“, „nicht anwendbar“ und "
                 "„Annahme“ – fehlend ist nicht null.")
        status_legend()
        if not case.values:
            st.info("Noch keine Rohwerte. Werte können nach einer Extraktion bzw. im Demofall bearbeitet werden.")
            return
        name = _editor_name_input(case, f"editor_name_data_{case.case_id}")
        cc = check_counts(case)
        done = cc.total - cc.open
        st.progress(done / cc.total if cc.total else 0.0,
                    text=f"{done} von {cc.total} vorhandenen Pflichtwerten (Geschäftsjahr und Vorjahr) geprüft"
                         + (f" · {cc.missing} fehlen" if cc.missing else ""))
        c1, c2, c3 = st.columns([1.2, 1, 1])
        scope = c1.segmented_control("Umfang", ["Pflichtwerte", "Alle Felder"], default="Pflichtwerte",
                                     key="data_scope") or "Pflichtwerte"
        only_unconfirmed = c2.checkbox("nur noch nicht geprüfte", key="data_unconf")
        only_open = c3.checkbox("nur fehlende/unklare Werte", key="data_open")
        years = set(case.analysis_years())
        vals = [v for v in case.values
                if (scope == "Alle Felder" or (v.fdef and v.fdef.scope == SCOPE_CORE and v.fiscal_year in years))
                and (not only_open or v.status in (STATUS_MISSING, STATUS_UNCLEAR))
                and (not only_unconfirmed or not is_checked(v))]
        rows, keys = [], []
        for v in vals:
            keys.append(v.key)
            rows.append({
                "geprüft": is_checked(v),
                "Position": v.field_name, "Jahr": v.fiscal_year,
                "Wirksamer Wert": format_value(v.effective_value) if v.effective_value is not None else "–",
                "Einheit": f"{v.unit or ''} {v.currency or ''}".strip(), "Status": STATUS_SHORT[v.status],
                "Verfügbarkeit": AVAILABILITY_LABELS.get(v.availability, v.availability),
                "enthalten in": v.contained_in,
                "Original (gedruckt)": v.value_as_printed or "–",
                "Korrigierter Wert": v.corrected_value, "Korrekturgrund": v.correction_reason,
                REF_COL: v.correction_ref, "Fundstelle": v.location if not v.correction_ref else "",
                "Originalbezeichnung": v.label_original or "", "Beleg": v.evidence or "",
                "Fundstellenprüfung (technisch)": v.evidence_check, "Hinweis": v.note,
                "geprüft von": (f"{v.confirmed_by or '–'} · {v.confirmed_at[:16].replace('T', ' ')} · "
                                f"{CONFIRM_LABELS.get(v.confirm_mode, 'Prüfart unbekannt')}" if v.confirmed else ""),
            })
        df = pd.DataFrame(rows)
        editor_key = (f"values_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}_{scope}_{only_open}_"
                      f"{only_unconfirmed}")
        editable = ["geprüft", "Korrigierter Wert", "Korrekturgrund", REF_COL, "Verfügbarkeit", "enthalten in"]
        if len(df):
            st.data_editor(
                df, key=editor_key, hide_index=True, width="stretch", height=min(36 * (len(df) + 1) + 4, 640),
                disabled=[c for c in df.columns if c not in editable],
                column_config={
                    "geprüft": st.column_config.CheckboxColumn("geprüft ✎", help="Wert anhand der Fundstelle geprüft "
                                                                                 "und übernommen"),
                    "Jahr": st.column_config.NumberColumn(format="%d"),
                    REF_COL: st.column_config.TextColumn("Fundstelle der Korrektur ✎", help="z. B. PDF-S. 285, Note 11"),
                    "Verfügbarkeit": st.column_config.SelectboxColumn("Verfügbarkeit ✎",
                                                                      options=list(AVAILABILITY_LABELS.values())),
                    "Korrigierter Wert": st.column_config.NumberColumn("Korrigierter Wert ✎",
                                                                       help="In der Einheit der Zeile."),
                    "Korrekturgrund": st.column_config.TextColumn("Korrekturgrund ✎"),
                    "enthalten in": st.column_config.TextColumn("enthalten in ✎"),
                    "Beleg": st.column_config.TextColumn(width="medium"),
                },
                on_change=_on_values_edit, args=(editor_key, keys),
            )
        else:
            st.success("Keine Werte in dieser Auswahl.")
        all_open = unconfirmed(case)
        c1, c2 = st.columns([1, 1.6], vertical_alignment="center")
        if c1.button("Alle Werte abhaken", key="btn_confirm_test", icon=":material/done_all:", width="stretch",
                     disabled=not all_open):
            confirm_values(case, all_open, name, mode=CONFIRM_TEST)
            bump_editor()
            st.rerun()
        c2.caption("Nur zum Testen: hakt alle Werte auf einmal ab.")
        if not name:
            st.caption("Für die Bestätigung bitte zuerst den Namen der bearbeitenden Person eintragen.")
        st.caption("Die technische Fundstellenprüfung vergleicht Betrag und Bezeichnung mit dem PDF-Text. Sie ist keine "
                   "fachliche Bestätigung.")

    with st.container(key="card_evidence"):
        st.markdown("#### Beleg ansehen und Wert berichtigen")
        with_src = [v for v in case.values if v.evidence or v.pdf_page or v.source_ref]
        if not with_src:
            st.caption("Keine Belegtexte vorhanden.")
        else:
            with_src.sort(key=lambda v: v.status != STATUS_UNCLEAR)      # unklare Werte zuerst
            labels = {("⚠ unklar: " if v.status == STATUS_UNCLEAR else "") + f"{v.field_name} {v.fiscal_year}"
                      + (f" ({v.location})" if v.location else ""): v for v in with_src}
            v = labels[st.selectbox("Wert auswählen", list(labels), key="evidence_select")]
            st.markdown(f"**Originalbezeichnung:** {escape(v.label_original or '–')}  \n"
                        f"**Gedruckter Betrag:** `{escape(v.value_as_printed or '–')}` · **Einheit:** "
                        f"{escape(v.unit or '?')} {escape(v.currency or '')} · **Stichtag:** {escape(v.stichtag or '–')}"
                        f"  \n**Quelldokument:** {escape(v.source_filename or '–')} (Hash "
                        f"{escape((v.source_doc_hash or '')[:12])}) · Fundstelle {escape(v.location or '–')}")
            st.code(v.evidence or "–", language=None)
            doc = get_doc()
            if doc is not None and v.pdf_page and v.source_doc_hash == doc.doc_hash:
                with st.expander(f"Volltext PDF-Seite {v.pdf_page}"):
                    st.code(doc.page_text(v.pdf_page), language=None)
            _correct_form(case, v)

    with st.container(key="card_checks"):
        st.markdown("#### Automatische Prüfung auf Widersprüche")
        if blockers:
            st.caption("Kontrollen werden nach Festlegung des Berichtsrahmens angezeigt.")
        else:
            res = get_result(case)
            ctl = [c for y in res.years for c in res.structures[y].controls if c.name.startswith(("Rohbilanz", "AV-",
                                                                                                    "UV-"))]
            st.markdown(controls_table(ctl), unsafe_allow_html=True)
            unclear = [v for v in values_to_confirm(case) if v.status == STATUS_UNCLEAR]
            if unclear:
                st.warning(f"{len(unclear)} Pflichtwerte sind als „unklar“ markiert (Fundstelle, Zuordnung oder Einheit "
                           "unsicher): " + ", ".join(f"{v.field_name} {v.fiscal_year}" for v in unclear[:8])
                           + ". Oben unter „Beleg ansehen und Wert berichtigen“ prüfen.")
            if res.goodwill_open():
                st.warning("Goodwill ist als „nicht separat ausgewiesen“ erfasst (" +
                           ", ".join(map(str, res.goodwill_open())) + "). Nach Formelblatt wird er vom Eigenkapital "
                           "gekürzt: Betrag aus dem Anhang als korrigierten Wert eintragen; die Aufteilung der "
                           "Bilanzzeile „Immaterielle Vermögenswerte“ rechnet die App.")
            if [c for c in ctl if c.name.startswith("AV-") and c.ok is False]:
                st.caption("AV-Kontrolle nicht erfüllt: Die Differenz wird als Restgröße dem AV zugeordnet (Summen "
                           "bleiben richtig). Meist ist eine Bilanzzeile keinem Feld zugeordnet oder als „nicht separat“ "
                           "erfasst – bitte in der Bilanz nachsehen und das passende Feld korrigieren.")
    _missing_card(case)

    if case.change_log:
        with st.expander("Änderungsprotokoll"):
            st.dataframe(pd.DataFrame(case.change_log), hide_index=True, width="stretch")


# ==========================================================================
# Schritt 2a – Strukturbilanz (mit Pflichtschritt stille Reserven/Lasten)
# ==========================================================================
HR_COLS = ["ID", "Jahr", "Art", "Bezeichnung", "Buchwert", "Zeitwert", "Fristigkeit", "Beleg", "Ansetzen", "Betrag"]


def _on_hr_edit(editor_key: str) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    recs = [{"ID": h.rid, "Jahr": h.year, "Art": h.kind, "Bezeichnung": h.label, "Buchwert": h.book_value,
             "Zeitwert": h.fair_value, "Fristigkeit": h.maturity, "Beleg": h.evidence, "Ansetzen": h.active}
            for h in case.hidden_reserves]
    new = []
    for i, r in enumerate(apply_delta(recs, delta, HR_COLS)):
        if not r.get("Jahr"):
            continue
        old = next((h for h in case.hidden_reserves if h.rid == r.get("ID")), None)
        new.append(HiddenReserve(rid=r.get("ID") or f"SR-M{i + 1}", year=int(r["Jahr"]),
                                 label=r.get("Bezeichnung") or "weiteres Finanzinstrument",
                                 book_value=_num(r.get("Buchwert")), fair_value=_num(r.get("Zeitwert")),
                                 maturity=r.get("Fristigkeit") or "langfristig", evidence=r.get("Beleg") or "",
                                 active=r.get("Ansetzen") is not False, note=old.note if old else "Manuelle Eingabe",
                                 kind=r.get("Art") or HR_LIABILITY))
    case.hidden_reserves = new
    case.change_log.append({"zeit": _now(), "feld": "Stille Reserven (zusätzliche Instrumente)", "jahr": None,
                            "original": None, "alt": None, "neu": f"{sum(h.active for h in new)} angesetzt",
                            "grund": "Nutzereingabe"})
    bump_editor()


RV_VALUES = "Werte laut Anhang"
RV_NONE = "kein Ansatz (keine solchen Instrumente bzw. Buchwert ≈ Zeitwert laut Anhang)"
RV_INCLUDED = "in anderer Angabe enthalten"
RV_OPEN = "offen (nicht ermittelbar)"
RV_BY_STATE = {RS_DONE: RV_VALUES, RS_NONE: RV_NONE, RS_INCLUDED: RV_INCLUDED, RS_OPEN: RV_OPEN}
RV_COLS = ["Jahr", "Gruppe", "Einheit", "Buchwert", "Zeitwert", "Festlegung", "Begründung / Fundstelle"]


def _rv_rows(case: AnalysisCase, res) -> tuple[list[dict], list[tuple[int, str, str]]]:
    rows, keys = [], []
    for y in res.years:
        items = {it.key: it for it in res.structures[y].reserve_items}
        for key, label, fb, ff, _kind, _mat in RESERVE_GROUPS:
            b, f = case.get(fb, y), case.get(ff, y)
            it = items.get(key)
            unit = (b or f).unit if (b or f) else "Mio."
            reason = next((v.correction_reason for v in (b, f) if v and v.correction_reason), "")
            rows.append({"Jahr": y, "Gruppe": label, "Einheit": f"{unit or ''} {case.base_currency() or ''}".strip(),
                         "Buchwert": b.effective_value if b else None, "Zeitwert": f.effective_value if f else None,
                         "Festlegung": RV_BY_STATE.get(it.state if it else RS_OPEN, RV_OPEN),
                         "Begründung / Fundstelle": reason})
            keys.append((y, fb, ff))
    return rows, keys


def _on_rv_edit(editor_key: str, keys: list[tuple[int, str, str]]) -> None:
    case = get_case()
    if case is None:
        return
    delta = st.session_state.get(editor_key, {})
    name = case.workflow.editor or "–"
    for idx, ch in delta.get("edited_rows", {}).items():
        year, fb, ff = keys[int(idx)]
        vb, vf = value_for(case, fb, year), value_for(case, ff, year)
        reason = (ch.get("Begründung / Fundstelle") or vb.correction_reason or vf.correction_reason or
                  "manuell erfasst (Schritt 2, stille Reserven)")
        choice = ch.get("Festlegung")
        if choice in (RV_NONE, RV_INCLUDED, RV_OPEN):
            for v in (vb, vf):
                apply_correction(case, v, None, reason)
                set_availability(case, v, {RV_NONE: AV_NOT_APPLICABLE, RV_INCLUDED: AV_NOT_SEPARATE,
                                           RV_OPEN: AV_MISSING}[choice], reason)
        for col, v in (("Buchwert", vb), ("Zeitwert", vf)):
            if col in ch:
                val = ch[col]
                val = None if val is None or (isinstance(val, float) and pd.isna(val)) else float(val)
                apply_correction(case, v, val, reason)
            elif "Begründung / Fundstelle" in ch and v.corrected_value is not None:
                apply_correction(case, v, v.corrected_value, reason)
        if choice == RV_OPEN:
            for v in (vb, vf):
                unconfirm_value(case, v)
        else:
            confirm_values(case, [vb, vf], name)  # menschliche Eingabe ist zugleich Prüfung
    bump_editor()


def page_structure() -> None:
    st.title("Schritt 2 · Strukturbilanz")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    _roles(("Fester Code", "Strukturbilanz nach festen Regeln, einschließlich stiller Reserven/Lasten"))
    res = get_result(case)
    unit = case.unit_label()
    _provisional(case, res)
    st.caption("Berichtete Werte bleiben unverändert; die bilanzanalytischen Werte entstehen nur über die gezeigten "
               "Überleitungen. Alle Bilanzwerte sind Jahresendwerte.")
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
    with st.container(key="card_hr"):
        st.markdown("#### Stille Reserven und Lasten bei Finanzinstrumenten (Pflichtschritt)")
        st.write("Für jede Gruppe wird der Unterschied zwischen Buchwert und beizulegendem Zeitwert laut Anhang "
                 "(Tabelle nach IFRS 7) ermittelt. Verbindlichkeiten: Buchwert − Zeitwert (positiv = stille Reserve, "
                 "erhöht das EK und mindert das FK). Vermögenswerte zu fortgeführten Anschaffungskosten: Zeitwert − "
                 "Buchwert (erhöht AV und EK). Fehlen Angaben, gilt die Gruppe als **nicht ermittelbar** – sie wird nicht "
                 "als 0 behandelt, das Ergebnis ist dann vorläufig.")
        st.markdown("**Angaben je Gruppe erfassen oder festlegen** ✎")
        st.caption("Buchwert und beizulegenden Zeitwert aus der Anhangtabelle nach IFRS 7 eintragen (Einheit der Zeile). "
                   "Gibt es keine solchen Instrumente oder erklärt der Anhang, dass der Buchwert dem Zeitwert annähernd "
                   "entspricht, „kein Ansatz“ wählen – das ist eine begründete 0, keine Lücke. Bitte Fundstelle angeben. "
                   "Die Eingaben gelten zugleich als geprüft und erscheinen auch in Schritt 1.")
        rv_rows, rv_keys = _rv_rows(case, res)
        rv_key = f"rv_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
        st.data_editor(pd.DataFrame(rv_rows, columns=RV_COLS), key=rv_key, hide_index=True, width="stretch",
                       disabled=["Jahr", "Gruppe", "Einheit"],
                       column_config={"Jahr": st.column_config.NumberColumn(format="%d"),
                                      "Buchwert": st.column_config.NumberColumn("Buchwert ✎"),
                                      "Zeitwert": st.column_config.NumberColumn("Zeitwert ✎"),
                                      "Festlegung": st.column_config.SelectboxColumn(
                                          "Festlegung ✎", options=[RV_VALUES, RV_NONE, RV_INCLUDED, RV_OPEN],
                                          width="medium"),
                                      "Begründung / Fundstelle": st.column_config.TextColumn(
                                          "Begründung / Fundstelle ✎", width="medium")},
                       on_change=_on_rv_edit, args=(rv_key, rv_keys))
        st.markdown("**Ergebnis**")
        rows = []
        for y in res.years:
            for it in res.structures[y].reserve_items:
                rows.append({"Jahr": y, "Gruppe": it.label, "Buchwert": amount(it.book), "Zeitwert": amount(it.fair),
                             "Reserve (+) / Last (−)": amount(it.amount) if it.amount is not None else NOT_DETERMINED,
                             "Status": it.state, "Hinweis": it.note})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        open_ = res.reserves_open()
        if open_:
            st.warning("Nicht ermittelbar (n. e.): " + "; ".join(f"{y}: {', '.join(g)}" for y, g in open_.items())
                       + ". Diese Korrekturen sind nicht berücksichtigt – sie gelten nicht als 0. Bitte oben die "
                         "Anhangangaben eintragen oder mit Begründung „kein Ansatz“ festlegen.")
            hint = search_hint_for(case, tuple(f for g in RESERVE_GROUPS for f in g[2:4]))
            if hint:
                st.info(f"Suchhilfe: {hint}", icon=":material/search:")
        elif all(it.state == RS_DONE for y in res.years for it in res.structures[y].reserve_items):
            st.success("Stille Reserven/Lasten für alle Gruppen ermittelt.")
        with st.expander("Weitere Finanzinstrumente ergänzen (optional)"):
            st.caption("Nur für Instrumente, die nicht schon in den Gruppen oben enthalten sind (keine Doppelerfassung).")
            df = pd.DataFrame([{"ID": h.rid, "Jahr": h.year, "Art": h.kind, "Bezeichnung": h.label,
                                "Buchwert": h.book_value, "Zeitwert": h.fair_value, "Fristigkeit": h.maturity,
                                "Beleg": h.evidence, "Ansetzen": h.active, "Betrag": h.amount}
                               for h in case.hidden_reserves], columns=HR_COLS)
            ekey = f"hr_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
            st.data_editor(df, key=ekey, num_rows="dynamic", hide_index=True, width="stretch",
                           disabled=["ID", "Betrag"],
                           column_config={"Jahr": st.column_config.NumberColumn(format="%d"),
                                          "Art": st.column_config.SelectboxColumn(options=[HR_LIABILITY, HR_ASSET]),
                                          "Fristigkeit": st.column_config.SelectboxColumn(
                                              options=["langfristig", "kurzfristig"]),
                                          "Ansetzen": st.column_config.CheckboxColumn("Ansetzen ✎")},
                           on_change=_on_hr_edit, args=(ekey,))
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
    with st.expander("Details für Prüfer"):
        _reviewer_notes(["OP-F13", "OP-F05", "OP-F12"])


# ==========================================================================
# Schritt 2b – Erfolgsspaltung
# ==========================================================================
RC_COLS = ["ID", "Jahr", "Sachverhalt", "Von", "Nach", "GuV-Bereich", "Betrag", "Feld", "Begründung", "Beleg",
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
                     "Begründung": rc.reason, "Beleg": rc.evidence, "Status": rc.status,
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
            rc.decision_note = f"Einzelentscheidung {case.workflow.editor or ''}".strip()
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
    st.title("Schritt 2 · Erfolgsspaltung A–D")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    _roles(("KI", "liest die Anhangangaben (Signalwörter) aus, feste Regeln schlagen Topf C/D vor"),
           ("Mensch", "bestätigt jeden Vorschlag einzeln"), ("Fester Code", "Erfolgsspaltung Töpfe A–D"))
    res = get_result(case)
    unit = case.unit_label()
    _provisional(case, res)
    st.info(POT_NOTE + " Kein „adjusted EBIT“ als Topf A.")
    with st.container(key="card_register"):
        st.markdown("#### Vorschläge bestätigen (Umbuchungsregister)")
        n_prop = sum(1 for r in case.reclassifications if r.status == RC_PROPOSED)
        if n_prop:
            st.warning(f"{n_prop} Vorschläge warten auf Ihre Einzelentscheidung (Spalte „Status“: übernommen oder "
                       "verworfen). Erst danach ist die Erfolgsspaltung endgültig.")
        else:
            st.success("Alle Vorschläge sind entschieden.")
        st.write("Nur Einträge mit Status **übernommen** wirken. Eine Umbuchung verschiebt den Betrag zwischen Töpfen; "
                 "die Summe A+B+C+D bleibt unverändert. Bei Wertminderungen auf Vorräte und Forderungen bestimmt das "
                 "Vorzeichen des Jahreswerts den Topf (Aufwand → C, Ertrag aus Auflösung → D); der Topf kann daher von "
                 "Jahr zu Jahr wechseln. Einträge einer Überlappungsgruppe werden nie doppelt gezählt. Löschen einer "
                 "Regelzeile setzt sie auf „verworfen“.")
        if st.button("Fehlende Standardvorschläge ergänzen", key="btn_propose"):
            n = propose_standard_reclasses(case, Inputs(case), res.years)
            case.messages.append(("info", f"{n} neue Vorschläge ergänzt."))
            bump_editor()
            st.rerun()
        recs = _rc_records(case, res)
        ekey = f"rc_editor_{case.case_id}_{st.session_state.get('editor_rev', 0)}"
        st.data_editor(
            pd.DataFrame(recs, columns=RC_COLS), key=ekey, num_rows="dynamic", hide_index=True, width="stretch",
            disabled=["ID", "Feld", "Herkunft", "mehrdeutig", "wirksam"],
            column_config={
                "Jahr": st.column_config.NumberColumn(format="%d"),
                "Status": st.column_config.SelectboxColumn("Status ✎", options=RC_STATUSES, required=True),
                "Von": st.column_config.SelectboxColumn(options=list("ABCD")),
                "Nach": st.column_config.SelectboxColumn(options=list("ABCD")),
                "GuV-Bereich": st.column_config.SelectboxColumn(options=["ertrag", "aufwand", "finanz"]),
                "Betrag": st.column_config.NumberColumn("Ergebnisbeitrag", format="%.1f",
                                                        help="Bei Regeln mit Feldbezug aus dem aktuellen Rohwert; "
                                                             "nur manuelle Einträge sind direkt editierbar."),
                "Begründung": st.column_config.TextColumn(width="large"),
            },
            on_change=_on_rc_edit, args=(ekey, recs),
        )
        show_messages(case, 3)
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
                st.warning(f"Topf {k} {y} ist noch nicht berechenbar, weil eine Angabe fehlt. Bitte oben unter "
                           "„Vorläufig … hier ergänzen“ eintragen.")
                with st.popover("Technischer Grund"):
                    st.caption(why)
            for d in sp.deviations:
                st.warning(d)
    with st.container(key="card_split_ctl"):
        st.markdown("#### Kontrollen")
        st.markdown(controls_table([c for y in res.years for c in res.splits[y].controls]), unsafe_allow_html=True)
    with st.expander("Details für Prüfer"):
        _reviewer_notes(["OP-F08", "OP-F09"])


# ==========================================================================
# Schritt 3a – Vergleichsbranche wählen
# ==========================================================================
NO_DS = "(kein passender Datensatz – Vergleich nicht verfügbar)"


def _set_dataset(case: AnalysisCase, ds_id: Optional[str], why: str) -> None:
    case.industry_dataset, case.industry_confirmed = ds_id, True
    case.change_log.append({"zeit": _now(), "feld": "Vergleichsbranche", "jahr": None, "original": None, "alt": None,
                            "neu": ds_id or "kein Datensatz", "grund": why})


def page_industry() -> None:
    st.title("Schritt 3 · Vergleichsbranche wählen")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    _roles(("Mensch", "wählt die Vergleichsbranche"), ("Fester Code", "schlägt nach Stichwörtern vor"))
    res = get_result(case)
    ds = load_datasets()
    doc = get_doc()
    texts = [doc.page_text(p) for p in range(1, min(doc.page_count, 25) + 1)] if doc is not None else []
    sug, why = suggest_dataset(case.meta["company"].value, texts)
    with st.container(key="card_ds"):
        st.markdown("#### Vorschlag und Auswahl")
        st.write(industry_hint(case.meta["company"].value))
        if sug:
            st.info(f"Vorschlag: **{ds[sug].label}**. {why}")
        else:
            st.info(why)
        if case.industry_confirmed:
            st.success("Bestätigt: " + (ds[case.industry_dataset].label if case.industry_dataset in ds else NO_DS))
        else:
            st.warning("Noch nicht bestätigt – bis dahin zeigt die App keinen Branchenvergleich.")
        options = [NO_DS] + list(ds)
        cur = case.industry_dataset if case.industry_dataset in ds else (
            sug if sug and not case.industry_confirmed else NO_DS)
        choice = st.selectbox("Branche und Ausgabe der Bundesbank-Statistik", options, index=options.index(cur),
                              format_func=lambda k: ds[k].label if k in ds else k,
                              key=f"ds_{case.case_id}_{cur}")
        chosen = choice if choice in ds else None
        changed = not case.industry_confirmed or chosen != active_dataset(case)
        if case.industry_confirmed and changed:
            st.warning("Geänderte Auswahl noch nicht bestätigt – es gilt weiter der bestätigte Datensatz.")
        if st.button("Auswahl bestätigen", key="btn_ds_confirm", type="primary", disabled=not changed):
            _set_dataset(case, chosen, "Vorschlag der App übernommen" if chosen and chosen == sug
                         else "Auswahl durch den Menschen")
            st.rerun()
        if chosen:
            meta = ds[chosen].meta
            st.markdown(f"**Herausgeber:** {escape(meta['herausgeber'])} · **Publikation:** {escape(meta['publikation'])}"
                        f" · **Ausgabe:** {escape(meta['ausgabe'])} · **Seite:** {escape(meta['seite_tabelle'])}  \n"
                        f"**Branche:** {escape(meta['branche'])} ({escape(meta['wz_code'])}) · **Größenklasse:** "
                        f"{escape(meta['groessenklasse'])} · **Rechtsform:** {escape(meta['rechtsform'])} · "
                        f"**Statistik:** {escape(meta['statistik'])} · **Bezugsjahre:** "
                        f"{', '.join(map(str, ds[chosen].years()))}  \n"
                        f"**Prüfstatus:** {escape(meta['pruefstatus'])}  \nQuelle: {escape(meta['quelle_url'])}")
            newest = sug if sug and sug != chosen and ds[sug].meta["branche"] == meta["branche"] else None
            if newest:
                st.warning(f"Es gibt eine neuere, gegen das Original geprüfte Ausgabe: {ds[newest].label}.")
            note = year_note(res, chosen)
            if note:
                st.warning(note)
            st.caption("Bundesbank-Werte beruhen auf HGB-Einzelabschlüssen; das Unternehmen berichtet einen "
                       "IFRS-Konzernabschluss.")
    if case.industry_confirmed:
        st.page_link(PAGES["metrics"], label="Weiter: Kennzahlen im Zeit- und Branchenvergleich",
                     icon=":material/arrow_forward:")
    with st.expander("Details für Prüfer"):
        _reviewer_notes(["OP-F07", "OP-F06"])
        st.caption(f"Referenzdatei-Version: {DATA_VERSION}")
        for d in ds.values():
            st.caption(escape(f"{d.label}: {d.meta['pruefnotiz']}"))


# ==========================================================================
# Schritt 3b – Kennzahlen im Zeit- und Branchenvergleich
# ==========================================================================
def _on_select_metrics(key: str) -> None:
    case = get_case()
    if case is not None:
        labels = st.session_state.get(key, [])
        case.selected_metrics = [m.metric_id for m in METRICS if m.name in labels]


CHART_NAMES = {"eigenkapitalquote_bereinigt": "Eigenkapitalquote", "schuldentilgungsfaehigkeit": "Schuldentilgung",
               "gesamtkapitalrentabilitaet": "Gesamtkapitalrent.", "umsatzrentabilitaet_vereinfacht": "Umsatzrent. (einf.)",
               "umsatzrentabilitaet_bereinigt": "Umsatzrent. (ber.)", "roi": "ROI", "kundenziel": "Kundenziel",
               "umsatzveraenderung": "Umsatzveränderung"}


def _dot(color: str) -> str:
    return f'<span class="ba-dot" style="background:{color};margin:0 .35rem 0 0"></span>'


HYP_TEXT = {"↑": "höherer Wert", "↓": "niedrigerer Wert"}


def _soft_hyphens(name: str) -> str:
    """Trennstellen für lange Kennzahlnamen, damit die Tabelle auch in schmalen Fenstern vollständig sichtbar ist."""
    return re.sub(r"(tilgungs|kapital|umsatz)(?=fähig|rentab|quote)", "\\1&shy;", name, flags=re.I)


def _metrics_html(case: AnalysisCase, res, comps: dict) -> str:
    head = (f"<tr><th>Kennzahl</th><th>{res.t1 or 't−1'}</th><th>{res.t}</th><th style='text-align:left'>Zeitvergleich</th>"
            "<th style='text-align:left'>Gegenüber der Branche</th></tr>")
    body = []
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        cur = res.metric(mid, res.t)
        prev = res.metric(mid, res.t1) if res.t1 else None
        c = comps.get(mid)
        lv = lay_view(mid, res, case.meta["company"].value or "", c)
        branch = "–"
        if c is not None and c.ref is not None:
            branch = ""
            if lv.branch_judgement:
                branch = (f"<span class='ba-nw' style='color:{lv.branch_color};font-weight:600' "
                          f"title='{escape(lv.branch_judgement)}'>{_dot(lv.branch_color)}"
                          f"{escape(lv.branch_judgement.split(' ')[0])}</span>")
            branch += (f"<div class='ba-note'>Branche {escape(ref_value(c.ref))} ({c.ref.year})"
                       + (f"<br>{LIMITED_NOTE}" if c.limited else "") + "</div>")
        body.append(
            f"<tr><td><b>{_soft_hyphens(escape(md.name))}</b><div class='ba-note'>günstig: {HYP_TEXT.get(md.hypothesis, '–')}"
            f"</div></td><td class='ba-nw'>{escape(metric_value(prev, short=True))}</td>"
            f"<td class='ba-nw'>{escape(metric_value(cur, short=True))}</td>"
            f"<td style='text-align:left'><span class='ba-nw' style='color:{lv.color};font-weight:600'>{_dot(lv.color)}"
            f"{escape(lv.arrow)} {escape(lv.tendency)}</span><div class='ba-note'>{escape(metric_change(cur, prev))}</div>"
            f"</td><td style='text-align:left'>{branch}</td></tr>")
    return (f'<div class="ba-scroll"><table class="ba-table"><thead>{head}</thead><tbody>{"".join(body)}</tbody>'
            '</table></div>')


def page_metrics() -> None:
    st.title("Schritt 3 · Kennzahlen im Zeit- und Branchenvergleich")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    _roles(("Fester Code", "Kennzahlen mit Pfeil, Farbe und Satz"))
    res = get_result(case)
    _provisional(case, res)
    if not case.industry_confirmed:
        st.info("Die Vergleichsbranche ist noch nicht bestätigt – deshalb wird hier kein Branchenvergleich gezeigt.")
        st.page_link(PAGES["industry"], label="Vergleichsbranche wählen", icon=":material/arrow_back:")
    comps = {c.metric_id: c for c in compare(res, active_dataset(case)) if c.year == res.t}
    with st.container(key="card_mtable"):
        st.markdown(f"#### Zeit- und Branchenvergleich {_year_label(res)}")
        st.markdown(_metrics_html(case, res, comps), unsafe_allow_html=True)
        st.caption("Grün = in Richtung der Arbeitshypothese verbessert bzw. besser als die Branche; rot = das Gegenteil; "
                   "grau = keine eindeutige Richtung oder kein Vergleich. Quoten in %, Veränderungen in Prozentpunkten "
                   "(PP). ⚠ = nicht wie üblich interpretierbar. Alle Bilanzgrößen als Jahresendwerte "
                   "(31.12.), keine Durchschnittswerte.")
        note = year_note(res, active_dataset(case))
        if note:
            st.caption(note)
    with st.container(key="card_lay"):
        st.markdown("#### In Alltagssprache")
        for mid in res.selected:
            lv = lay_view(mid, res, case.meta["company"].value or "", comps.get(mid))
            md = METRIC_BY_ID[mid]
            st.markdown(f"{_dot(lv.color)}<b>{escape(md.name)}</b> {escape(lv.arrow)} – "
                        f"{escape(lv.sentence).replace(' %', chr(160) + '%')}<div class='ba-note'>{escape(lv.meaning)}</div>", unsafe_allow_html=True)
        st.caption(f"Textbausteine: {TEXT_STATUS}. Die Sätze werden ohne KI aus den Werten des Berichts gebildet.")
    with st.container(key="card_chart"):
        st.markdown("#### Entwicklung je Kennzahl")
        chart_rows = []
        for mid in res.selected:
            md = METRIC_BY_ID[mid]
            for y in res.years:
                r = res.metric(mid, y)
                if not (r and r.available):
                    continue
                if md.unit == UNIT_QUOTE:
                    chart_rows.append({"Kennzahl": CHART_NAMES.get(mid, md.name), "Jahr": str(y), "Wert in %": r.value * 100})
                elif md.unit == UNIT_FACTOR and r.growth is not None:
                    chart_rows.append({"Kennzahl": CHART_NAMES.get(mid, md.name), "Jahr": str(y), "Wert in %": r.growth * 100})
        if chart_rows:
            df = pd.DataFrame(chart_rows)
            order = list(dict.fromkeys(df["Kennzahl"]))
            chart = alt.Chart(df).mark_bar().encode(
                x=alt.X("Jahr:N", title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("Wert in %:Q", title=None),
                color=alt.Color("Jahr:N", scale=alt.Scale(range=["#9db7f0", "#1f3fbf"]), legend=None),
                tooltip=["Kennzahl", "Jahr", alt.Tooltip("Wert in %:Q", format=".2f")],
            ).properties(width=125, height=130).facet(
                facet=alt.Facet("Kennzahl:N", sort=order, title=None), columns=3,
            ).resolve_scale(y="independent")
            st.altair_chart(chart)
            st.caption("Jede Kennzahl hat eine eigene Skala, damit auch kleine Werte sichtbar sind.")
    with st.container(key="card_select"):
        st.markdown("#### Kennzahlenauswahl")
        key = f"metric_select_{case.case_id}"
        options = [m.name for m in METRICS]
        if key not in st.session_state:
            st.session_state[key] = [METRIC_BY_ID[x].name for x in res.selected]
        st.multiselect("Diese Auswahl steuert Zeitvergleich und PDF-Bericht.", options, key=key,
                       on_change=_on_select_metrics, args=(key,))
    st.caption("Je Kennzahl aufklappbar: Kennzahl → abgeleitete Größe → Rohwert → Beleg, mit Definitionsquelle und "
               "Prüfstatus (Details für Prüfer).")
    for mid in res.selected:
        md = METRIC_BY_ID[mid]
        with st.expander(f"{md.name} – Formel, Herleitung und Details für Prüfer"):
            _render_trace(case, res, mid, comps.get(mid))
    with st.container(key="card_catalog"):
        st.markdown("#### Kennzahlenkatalog – Erweiterungen (nicht umgesetzt)")
        st.dataframe(pd.DataFrame([{"Kennung": c, "Kennzahl": n, "Formel": f, "Status": "nicht umgesetzt"}
                                   for c, n, f in PLANNED]), hide_index=True, width="stretch")


def _render_trace(case, res, mid: str, comp=None) -> None:
    from ..trace import build_trace

    tv = build_trace(case, res, mid)
    md = METRIC_BY_ID[mid]
    st.markdown(f"**Kennung:** {md.code} · **Formel:** {escape(md.formula)} · **Basis:** {escape(md.basis)} · **Arbeitshypothese:** "
                f"{md.hypothesis}")
    st.caption(escape(md.explanation))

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
            st.caption(escape(t.definition) + "".join(f" {escape(n)}" for n in t.notes))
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

    st.markdown("##### 4. Fehlende Eingaben und Annahmen")
    any_limit = False
    for y, items in tv.limits.items():
        for it in items:
            any_limit = True
            st.warning(f"{y}: {it}")
    if not any_limit:
        st.caption("Keine fehlenden Eingaben oder Annahmen für diese Kennzahl.")
    if comp is not None and comp.ref is not None:
        st.markdown("##### 5. Einschränkungen im Branchenvergleich")
        st.markdown(f"Bundesbank-Definition: {escape(comp.ref.definition)} · Abstand {escape(distance_text(comp))}")
        for lim in comp.limits:
            st.markdown(f"- {escape(lim)}")
    st.markdown("##### Details für Prüfer")
    st.markdown("\n".join(f"- **{escape(k)}:** {escape(v)}" for k, v in tv.header.items()
                          if k in ("Methodenprofil", "Formelversion", "Definitionsquelle", "Bestätigungsstatus")))
    _reviewer_notes([op.point_id for op in tv.open_points])


# ==========================================================================
# Schritt 4a – ROI-Baum
# ==========================================================================
def _roi_dot(res, year: int, prev: Optional[int]) -> str:
    tree = res.roi[year]
    ptree = res.roi.get(prev) if prev else None
    out = ['digraph G { rankdir=LR; ranksep=0.35; nodesep=0.12; node [shape=box, style="rounded,filled", '
           'fillcolor="#ffffff", color="#1f3fbf", fontname="Helvetica", fontsize=10]; edge [color="#8a94a6"];']
    for n in tree.nodes:
        pv = ptree.get(n.node_id) if ptree else None
        label = f"{n.label}\\n{year}: {node_value(n.value, n.unit)}"
        if pv is not None:
            arrow = ""
            if pv.value is not None and n.value is not None:
                arrow = " ↑" if n.value > pv.value else (" ↓" if n.value < pv.value else " →")
            label += f"\\n{prev}: {node_value(pv.value, pv.unit)}{arrow}"
        if n.formula and n.kind == "kennzahl":
            label += f"\\n({n.formula})"
        fill = {"rest": "#fff4e5", "fehlt": "#eef0f4", "kennzahl": "#eef2fb"}.get(n.kind, "#ffffff")
        out.append(f'"{n.node_id}" [label="{label.replace(chr(34), chr(39))}", fillcolor="{fill}"];')
        if n.parent:
            out.append(f'"{n.parent}" -> "{n.node_id}";')
    out.append("}")
    return "\n".join(out)


def page_roi() -> None:
    st.title("Schritt 4 · ROI-Baum")
    case = _require_case()
    if case is None or not _require_values(case):
        return
    _roles(("Fester Code", "ROI-Baum für beide Jahre"))
    res = get_result(case)
    _provisional(case, res)
    st.caption("ROI = (A / Umsatz) × (Umsatz / SBS) = (A / EK) × (EK / SBS) = A / SBS mit Jahresendwerten. Pfeile zeigen "
               "die Veränderung zum Vorjahr; die Wertung trifft der Mensch im nächsten Schritt. Orange = Restgröße, "
               "grau = nicht verfügbar.")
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
    st.page_link(PAGES["qual"], label="Weiter: Ergebnisse bewerten", icon=":material/arrow_forward:")


# ==========================================================================
# Schritt 4b – Ergebnisse bewerten
# ==========================================================================
QUAL_STATUS = ["Bewertung", "Notiz", "offene Frage"]


def page_qual() -> None:
    st.title("Schritt 4 · Ergebnisse bewerten")
    case = _require_case()
    if case is None:
        return
    _roles(("Mensch", "bewertet die Ergebnisse"))
    st.write("Die Rechnung ist objektiv, die Wertung trifft der Mensch. Fassen Sie hier Ihre Bewertung der Kennzahlen "
             "und des ROI-Baums zusammen (Pflicht für die Übergabe zur Prüfung). Die übrigen Abschnitte sind optional. "
             "Die App erzeugt hier keine Bewertung und keine Vorschläge; Einträge erscheinen unverändert im Bericht.")
    for sec, title in QUAL_SECTIONS:
        entries = case.qualitative.setdefault(sec, [])
        with st.container(key=f"card_q_{sec}"):
            st.markdown(f"#### {title}")
            if sec == QUAL_REQUIRED and not entries:
                st.warning("Noch keine Bewertung erfasst.")
            for i, e in enumerate(list(entries)):
                c1, c2 = st.columns([12, 1])
                meta = " · ".join(x for x in (e.get("Status"), e.get("Beleg (optional)"),
                                              f"S. {e['Seite (optional)']}" if e.get("Seite (optional)") else "") if x)
                c1.markdown(f"{escape(e.get('Aussage') or '')}" + (f"<div class='ba-note'>{escape(meta)}</div>"
                                                                   if meta else ""), unsafe_allow_html=True)
                if c2.button("✕", key=f"del_{sec}_{i}_{case.case_id}", help="Eintrag löschen"):
                    entries.pop(i)
                    st.rerun()
            with st.form(key=f"form_{sec}_{case.case_id}", clear_on_submit=True):
                text = st.text_area("Aussage", height=90, placeholder="z. B. Die Eigenkapitalquote ist gestiegen, weil …")
                c1, c2, c3 = st.columns([3, 1, 1.4])
                beleg = c1.text_input("Beleg (optional)")
                seite = c2.text_input("Seite (optional)")
                status = c3.selectbox("Art", QUAL_STATUS, index=0 if sec == QUAL_REQUIRED else 1)
                if st.form_submit_button("Eintrag hinzufügen"):
                    if text.strip():
                        entries.append({"Aussage": text.strip(), "Beleg (optional)": beleg.strip(),
                                        "Seite (optional)": seite.strip(), "Status": status,
                                        "Person": case.workflow.editor, "Zeit": _now()})
                        st.rerun()
                    else:
                        st.warning("Bitte eine Aussage eingeben.")
    st.page_link(PAGES["review"], label="Weiter: Prüfliste und Freigabe", icon=":material/arrow_forward:")


# ==========================================================================
# Schritt 5a – Prüfliste und Freigabe (Vier-Augen-Prinzip)
# ==========================================================================
def _limitations_card(case: AnalysisCase, res) -> None:
    """Datenlücken mit Wirkung und Begründung – Grundlage einer Freigabe mit Einschränkungen."""
    gaps = data_gaps(case, res)
    if not gaps:
        return
    wf = case.workflow
    reasons = current_reasons(case, gaps)
    editable = wf.status in ("Entwurf", WF_QUERY)
    with st.container(key="card_limits"):
        st.markdown(f"#### Einschränkungen ({len(gaps)})")
        st.write("Diese Angaben fehlen. Ergänzen Sie sie in Schritt 1 bzw. 2 oder begründen Sie, warum die Analyse trotzdem "
                 "verwendbar ist. Möglich ist dann nur eine **Freigabe mit Einschränkungen**; die Einschränkungen stehen auf "
                 "der ersten Seite des PDF-Berichts.")
        if editable:
            with st.form(key=f"form_limits_{case.case_id}"):
                common = st.text_input("Gemeinsame Begründung für alle noch leeren Zeilen (optional)")
                new = {}
                for g in gaps:
                    new[g.key] = st.text_input(f"{g.text} – betrifft: {', '.join(g.affected) or 'Kontrollen'}",
                                               value=reasons[g.key], key=f"limit_{g.key}_{'_'.join(map(str, g.years))}",
                                               placeholder="Warum ist die Einschränkung vertretbar?",
                                               help=g.note or None)
                if st.form_submit_button("Begründungen speichern"):
                    set_gap_reasons(case, gaps, {k: v.strip() or common.strip() for k, v in new.items()})
                    st.rerun()
        else:
            st.dataframe(pd.DataFrame([{"Fehlende Angabe": g.text, "betrifft": ", ".join(g.affected) or "Kontrollen",
                                        "Begründung": reasons[g.key] or "–"} for g in gaps]), hide_index=True,
                         width="stretch")


def page_review() -> None:
    st.title("Schritt 5 · Prüfliste und Freigabe")
    case = _require_case()
    if case is None:
        return
    _roles(("Mensch", "prüfende Person arbeitet die Prüfliste ab und gibt frei oder fragt zurück"))
    res = get_result(case) if case.values and not frame_blockers(case) else None
    wf = case.workflow
    with st.container(key="card_wf_state"):
        st.markdown("#### Stand der Analyse")
        color = {WF_RELEASED: "#1b7f3b", WF_LIMITED: "#a15c00", WF_TEST: "#6b3fa0", WF_REVIEW: "#2f5d9c", WF_QUERY: "#b00020"}.get(wf.status, "#8a94a6")
        st.markdown(f"Status: <span class='ba-chip' style='background:{color}'>{escape(wf.status)}</span> "
                    f"Bearbeitung: **{escape(wf.editor or '–')}** · Prüfung: **{escape(wf.reviewer or '–')}**",
                    unsafe_allow_html=True)
        status_card(case_status(case, res))
        st.caption("✅ erledigt · 🟡 vorläufig (z. B. Angaben fehlen) · ⬜ offen")
        for s in step_states(case, res):
            st.markdown(f"{s.symbol} **{s.number} {escape(s.title)}** ({s.state_text}) – {escape(s.detail)}")
        if wf.status == WF_QUERY and wf.query_note:
            st.error(f"Rückfrage von {wf.reviewer}: {wf.query_note}")
    role = st.radio("Rolle", ["Bearbeitung", "Prüfung"], horizontal=True, key=f"role_{case.case_id}",
                    help="Keine Benutzerkonten: Die Rolle wird über diesen Schalter gewählt, die Namen werden "
                         "eingetragen. Gleiche Namen verhindern die Freigabe.")
    _limitations_card(case, res)
    if role == "Bearbeitung":
        with st.container(key="card_wf_edit"):
            st.markdown("#### Zur Prüfung übergeben")
            name = _editor_name_input(case, f"editor_name_review_{case.case_id}")
            missing = ready_for_review(case, res)
            for m in missing:
                st.warning(m)
            if st.button("Zur Prüfung übergeben", type="primary", key="btn_submit",
                         disabled=bool(missing) or wf.status not in ("Entwurf", WF_QUERY)):
                err = submit(case, res, name)
                (st.error(err) if err else st.rerun())
            st.caption("Zur Übergabe an eine andere Person den Analysefall unter „PDF-Bericht“ als JSON sichern und dort "
                       "über das Upload-Feld unter „Geschäftsbericht hochladen“ laden lassen.")
    else:
        with st.container(key="card_wf_review"):
            st.markdown("#### Prüfliste")
            if wf.status != WF_REVIEW:
                st.info(f"Die Analyse ist im Status „{wf.status}“. Die Prüfliste wird nach der Übergabe zur Prüfung "
                        "freigeschaltet.")
            reviewer = st.text_input("Prüfende Person (Name)", value=wf.reviewer, key=f"reviewer_{case.case_id}")
            checks = {}
            for key, label in checklist_items(case, res):
                checks[key] = st.checkbox(label, value=wf.checklist.get(key, False), key=f"chk_{key}_{case.case_id}",
                                          disabled=wf.status != WF_REVIEW)
            gaps = data_gaps(case, res)
            accept = False
            if gaps:
                accept = st.checkbox(f"Ich akzeptiere die {len(gaps)} oben aufgeführten Einschränkungen und ihre Wirkung auf "
                                     "die Ergebnisse.", key=f"accept_{case.case_id}", disabled=wf.status != WF_REVIEW)
            kind = release_kind(case, res)
            if is_test_run(case):
                st.warning("Simulierte Testdaten: Es ist nur eine Testfreigabe möglich.")
            c1, c2 = st.columns(2)
            label = {WF_RELEASED: "Freigeben", WF_LIMITED: "Mit Einschränkungen freigeben", WF_TEST: "Testfreigabe erteilen"}
            if c1.button(label[kind], type="primary", key="btn_release",
                         disabled=wf.status != WF_REVIEW or (bool(gaps) and not accept)):
                err = release(case, res, reviewer, checks, accept_limits=accept)
                (st.error(err) if err else st.rerun())
            note = c2.text_area("Rückfrage an die bearbeitende Person", key=f"query_{case.case_id}",
                                disabled=wf.status != WF_REVIEW)
            if c2.button("Nicht freigeben – Rückfrage senden", key="btn_query", disabled=wf.status != WF_REVIEW):
                err = send_back(case, reviewer, note)
                (st.error(err) if err else st.rerun())
    if wf.history:
        with st.expander("Verlauf"):
            st.dataframe(pd.DataFrame(wf.history), hide_index=True, width="stretch")
    with st.expander("Methodik und bewusste Entscheidungen (eine Stelle für alle Festlegungen)"):
        st.dataframe(pd.DataFrame([{"Thema": m.topic, "Festlegung": m.rule, "Begründung": m.reason, "Status": m.status}
                                   for m in METHODOLOGY]), hide_index=True, width="stretch",
                     column_config={"Festlegung": st.column_config.TextColumn(width="large"),
                                    "Begründung": st.column_config.TextColumn(width="large")})
    with st.expander("Details für Prüfer: Quellenlage und Arbeitsregeln"):
        _reviewer_notes(list(OPEN_POINTS))


# ==========================================================================
# Schritt 5b – PDF-Bericht
# ==========================================================================
def page_export() -> None:
    st.title("Schritt 5 · PDF-Bericht")
    case = _require_case()
    if case is None:
        return
    res = get_result(case)
    released = is_released(case)
    with st.container(key="card_summary"):
        st.markdown("#### Zusammenfassung")
        if frame_blockers(case):
            st.warning("Berichtsrahmen nicht eindeutig – Ergebnisse noch nicht berechenbar.")
        else:
            text = unchecked_preview(case)
            if text:
                st.warning(text, icon=":material/visibility:")
            for line in summary_lines(case, res):
                st.markdown(f"- {escape(line)}")
    with st.container(key="card_download"):
        st.markdown("#### PDF-Bericht mit Werten und Fundstellen")
        company = (case.meta["company"].value or "Analyse").split("(")[0].strip().replace(" ", "_").replace("&", "und")
        base = f"Bilanzanalyse_{company}_{res.t or ''}" + ("_DEMO" if case.is_demo else "") + (
            "_TESTDATEN" if is_test_run(case) else "")
        if released:
            pdf_key = (res.fingerprint, tuple(res.selected), case.industry_dataset, repr(case.qualitative),
                       case.workflow.released_at, case.workflow.released_fingerprint)
            if st.session_state.get("pdf_cache_key") != pdf_key:
                st.session_state["pdf_cache_key"] = pdf_key
                st.session_state["pdf_cache"] = build_pdf(case, res)
            note = (f"Status: {case.workflow.status} – {case.workflow.released_at[:16].replace('T', ' ')} durch "
                    f"{case.workflow.reviewer}.")
            if case.workflow.status == WF_RELEASED:
                st.success(note)
            else:
                st.warning(note + (" Der Bericht ist auf allen Seiten als simulierte Testdaten gekennzeichnet."
                                   if case.workflow.status == WF_TEST else
                                   " Die Einschränkungen stehen auf der ersten Seite; jede Folgeseite trägt den Vermerk."))
            st.download_button("PDF-Bericht herunterladen", data=st.session_state["pdf_cache"], file_name=base + ".pdf",
                               mime="application/pdf", type="primary", key="btn_pdf", icon=":material/download:",
                               on_click="ignore")
        else:
            st.info(f"Der PDF-Bericht steht nach der Freigabe durch eine zweite Person bereit (aktueller Status: "
                    f"{case.workflow.status}).")
            st.page_link(PAGES["review"], label="Zu „Prüfliste und Freigabe“", icon=":material/arrow_back:")
            st.button("PDF-Bericht herunterladen", disabled=True, key="btn_pdf_disabled")
        st.caption("Der Bericht ist ein Analysevorschlag zur fachlichen Prüfung und enthält kein Kreditvotum.")
    with st.container(key="card_handover"):
        st.markdown("#### Sichern und übergeben")
        st.download_button("Analysefall als JSON (ohne Schlüssel, ohne PDF-Inhalt)", data=export_case(case),
                           file_name=base + ".json", mime="application/json", key="btn_json", on_click="ignore")
        csv = pd.DataFrame([v.to_dict() for v in case.values]).to_csv(index=False).encode("utf-8")
        st.download_button("Rohdaten als CSV", data=csv, file_name=base + "_Rohdaten.csv", mime="text/csv",
                           key="btn_csv", on_click="ignore")
        st.caption("Die JSON-Datei enthält Werte, Prüfstatus, Entscheidungen und den Freigabestatus. Sie dient zur "
                   "Übergabe an die prüfende Person und als Sicherung, weil Daten nur in der Browsersitzung bleiben.")

