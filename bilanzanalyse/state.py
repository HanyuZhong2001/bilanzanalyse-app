"""Sitzungszustand: genau ein Analysefall je Streamlit-Sitzung.

`st.session_state` ist je Browser-Sitzung getrennt; es gibt keine global geteilten
Dateien oder Zustände. Uploads werden nur im Arbeitsspeicher der Sitzung gehalten.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import streamlit as st

from .models import STATUS_AUTO, STATUS_MANUAL, STATUS_MISSING, AnalysisCase, ExtractedValue
from .pdf_reader import PdfDocument

CASE_KEY = "analysis_case"
DOC_KEY = "analysis_doc"


def get_case() -> Optional[AnalysisCase]:
    return st.session_state.get(CASE_KEY)


def get_doc() -> Optional[PdfDocument]:
    return st.session_state.get(DOC_KEY)


def set_case(case: AnalysisCase, doc: Optional[PdfDocument]) -> None:
    """Neuer Analysefall ersetzt den alten vollständig (keine Übernahme alter Werte)."""
    st.session_state[CASE_KEY] = case
    st.session_state[DOC_KEY] = doc
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


def clear_case() -> None:
    st.session_state.pop(CASE_KEY, None)
    st.session_state.pop(DOC_KEY, None)
    st.session_state["editor_rev"] = st.session_state.get("editor_rev", 0) + 1


def apply_correction(case: AnalysisCase, value: ExtractedValue, new_value: Optional[float], reason: str) -> bool:
    """Korrektur getrennt vom Originalwert speichern. Gibt True zurück, wenn sich etwas geändert hat."""
    reason = (reason or "").strip()
    old_corr = value.corrected_value
    if new_value is not None and value.value_original is not None and new_value == value.value_original \
            and value.status != STATUS_MISSING:
        new_value = None  # identisch mit Original -> keine Korrektur
    if new_value == old_corr and reason == value.correction_reason:
        return False
    now = datetime.now().isoformat(timespec="seconds")
    value.corrected_value = new_value
    value.correction_reason = reason
    if new_value is not None:
        if value.status != STATUS_MANUAL:
            value.status_before_correction = value.status
        value.status = STATUS_MANUAL
        value.corrected_at = now
    else:
        value.corrected_at = None
        fallback = STATUS_AUTO if value.value_original is not None else STATUS_MISSING
        value.status = value.status_before_correction or fallback if value.status == STATUS_MANUAL else value.status
    case.change_log.append({
        "zeit": now, "feld": value.field_name, "jahr": value.fiscal_year,
        "original": value.value_original, "alt": old_corr, "neu": new_value, "grund": reason,
    })
    return True
