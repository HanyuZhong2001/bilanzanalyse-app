"""Sitzungszustand: genau ein Analysefall je Streamlit-Sitzung.

`st.session_state` ist je Browser-Sitzung getrennt; es gibt keine global geteilten Dateien oder
Bestätigungszustände. Uploads werden nur im Arbeitsspeicher der Sitzung gehalten.
Eine neue Sitzung (z. B. nach Neuladen der Seite) beginnt ohne Analysefall; der Demofall wird nur per Button
geladen, damit er nie unbemerkt einen eigenen Bericht ersetzt.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import streamlit as st

from .calc.engine import AnalysisResult, analyze, case_fingerprint
from .models import (
    AV_ASSUMPTION,
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    AV_VALUE,
    STATUS_AUTO,
    STATUS_MANUAL,
    STATUS_MISSING,
    AnalysisCase,
    ExtractedValue,
)
from .pdf_reader import PdfDocument

CASE_KEY = "analysis_case"
DOC_KEY = "analysis_doc"
PREV_DOC_KEY = "analysis_prev_doc"
RESULT_KEY = "analysis_result"
CACHE_KEY = "extraction_cache"
INIT_KEY = "session_initialized"


def ensure_initialized() -> None:
    """Erster Aufruf einer Sitzung: nur markieren – kein automatisches Laden des Demofalls."""
    if not st.session_state.get(INIT_KEY):
        st.session_state[INIT_KEY] = True


def get_case() -> Optional[AnalysisCase]:
    return st.session_state.get(CASE_KEY)


def get_doc() -> Optional[PdfDocument]:
    return st.session_state.get(DOC_KEY)


def get_prev_doc() -> Optional[PdfDocument]:
    return st.session_state.get(PREV_DOC_KEY)


def set_prev_doc(doc: Optional[PdfDocument]) -> None:
    st.session_state[PREV_DOC_KEY] = doc


def extraction_cache() -> dict:
    """Cache der Extraktionsantworten dieser Sitzung (Schlüssel: Dokument, Prompt, Schema, Modell, Seiten, Felder)."""
    return st.session_state.setdefault(CACHE_KEY, {})


def set_case(case: AnalysisCase, doc: Optional[PdfDocument]) -> None:
    """Neuer Analysefall ersetzt den alten vollständig (keine Übernahme alter Werte)."""
    st.session_state[CASE_KEY] = case
    st.session_state[DOC_KEY] = doc
    st.session_state[PREV_DOC_KEY] = None
    st.session_state.pop(RESULT_KEY, None)
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


def clear_case() -> None:
    for k in (CASE_KEY, DOC_KEY, PREV_DOC_KEY, RESULT_KEY):
        st.session_state.pop(k, None)
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


def get_result(case: AnalysisCase) -> AnalysisResult:
    """Ein Ergebnisobjekt je Eingabestand; Oberfläche und PDF-Bericht verwenden dasselbe Objekt."""
    from .workflow import sync_release

    sync_release(case)
    fp = case_fingerprint(case)
    cached = st.session_state.get(RESULT_KEY)
    if cached is not None and cached.fingerprint == fp:
        return cached
    res = analyze(case)
    st.session_state[RESULT_KEY] = res
    return res


def bump_editor() -> None:
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


# --------------------------------------------------------------------------
# Korrekturen (Original bleibt unverändert)
# --------------------------------------------------------------------------
def apply_correction(case: AnalysisCase, value: ExtractedValue, new_value: Optional[float], reason: str) -> bool:
    """Korrektur getrennt vom Originalwert speichern. Gibt True zurück, wenn sich etwas geändert hat."""
    reason = (reason or "").strip()
    old_corr = value.corrected_value
    if new_value is not None and value.value_original is not None and new_value == value.value_original \
            and value.status != STATUS_MISSING and value.availability == AV_VALUE:
        new_value = None  # identisch mit Original -> keine Korrektur
    if new_value == old_corr and reason == value.correction_reason:
        return False
    now = datetime.now().isoformat(timespec="seconds")
    value.corrected_value = new_value
    value.correction_reason = reason
    if new_value is not None:
        if value.status != STATUS_MANUAL:
            value.status_before_correction = value.status
        if value.availability_before_correction is None:
            value.availability_before_correction = value.availability
        value.status = STATUS_MANUAL
        if value.availability != AV_ASSUMPTION:
            value.availability = AV_VALUE
        value.corrected_at = now
    else:
        value.corrected_at = None
        fallback = STATUS_AUTO if value.value_original is not None else STATUS_MISSING
        if value.status == STATUS_MANUAL:
            value.status = value.status_before_correction or fallback
        if value.availability_before_correction is not None:
            value.availability = value.availability_before_correction
            value.availability_before_correction = None
    case.change_log.append({
        "zeit": now, "feld": value.field_name, "jahr": value.fiscal_year,
        "original": value.value_original, "alt": old_corr, "neu": new_value, "grund": reason,
    })
    return True


def value_for(case: AnalysisCase, field_id: str, year: int) -> ExtractedValue:
    """Vorhandenen Rohwert liefern oder einen leeren Eintrag „fehlt“ für eine manuelle Eingabe anlegen
    (Einheit Mio. in Berichtswährung, wie in der Eingabemaske angezeigt)."""
    v = case.get(field_id, year)
    if v is None:
        v = ExtractedValue(field_id=field_id, fiscal_year=year, unit="Mio.", currency=case.base_currency(),
                           source="Manuelle Eingabe", status=STATUS_MISSING, availability=AV_MISSING)
        case.values.append(v)
    return v


AVAILABILITY_CHOICES = [AV_VALUE, AV_MISSING, AV_NOT_SEPARATE, AV_NOT_APPLICABLE, AV_ASSUMPTION]


def set_availability(case: AnalysisCase, value: ExtractedValue, availability: str, reason: str,
                     contained_in: str = "") -> bool:
    """Verfügbarkeit fachlich festlegen (z. B. „nicht separat“). Original bleibt erhalten."""
    if availability == value.availability and contained_in == value.contained_in:
        return False
    now = datetime.now().isoformat(timespec="seconds")
    if value.availability_before_correction is None:
        value.availability_before_correction = value.availability
    old = value.availability
    value.availability = availability
    if contained_in:
        value.contained_in = contained_in
    if value.status != STATUS_MANUAL:
        value.status_before_correction = value.status
    value.status = STATUS_MANUAL
    value.correction_reason = reason or value.correction_reason
    value.corrected_at = now
    case.change_log.append({"zeit": now, "feld": value.field_name, "jahr": value.fiscal_year,
                            "original": value.value_original, "alt": old, "neu": availability, "grund": reason})
    return True
