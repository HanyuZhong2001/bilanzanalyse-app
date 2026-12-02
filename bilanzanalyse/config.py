"""Konfiguration aus Streamlit Secrets oder Umgebungsvariablen.

Reihenfolge: st.secrets (lokal .streamlit/secrets.toml bzw. Secrets der
Streamlit Community Cloud) -> Umgebungsvariable -> Standardwert.
Schlüssel werden nie ausgegeben oder protokolliert.
"""
from __future__ import annotations

import os
from typing import Optional

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
# Modelle, für die die serverseitige Ausweichlösung bei Ablehnungen genutzt werden kann
FALLBACK_CAPABLE_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}


def get_setting(name: str, default: Optional[str] = None) -> Optional[str]:
    try:
        import streamlit as st

        if name in st.secrets:
            value = st.secrets[name]
            if value not in (None, ""):
                return str(value)
    except Exception:
        # Keine secrets.toml vorhanden oder außerhalb von Streamlit.
        pass
    value = os.environ.get(name)
    if value not in (None, ""):
        return value
    return default


def api_key() -> Optional[str]:
    key = get_setting("ANTHROPIC_API_KEY")
    if key and ("DEIN" in key.upper() or "PLATZHALTER" in key.upper() or key.strip() in {"sk-ant-...", "..."}):
        return None  # Vorlage wurde noch nicht ausgefüllt
    return key


def model_id() -> str:
    return get_setting("ANTHROPIC_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def effort() -> str:
    value = (get_setting("ANTHROPIC_EFFORT", DEFAULT_EFFORT) or DEFAULT_EFFORT).lower()
    return value if value in {"low", "medium", "high", "xhigh", "max"} else DEFAULT_EFFORT


def api_status() -> dict:
    """Konfigurationsstatus ohne Preisgabe des Schlüssels."""
    return {"api_key_set": api_key() is not None, "model": model_id(), "effort": effort()}
