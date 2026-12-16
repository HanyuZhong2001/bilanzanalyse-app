"""Konfiguration aus Streamlit Secrets oder Umgebungsvariablen.

Priorität je Einstellung: 1. st.secrets (lokal `.streamlit/secrets.toml` bzw. Secrets der Streamlit Community
Cloud) -> 2. Umgebungsvariable gleichen Namens -> 3. Standardwert. Leere Werte und Platzhalter zählen als
„nicht gesetzt“. Schlüssel werden nie ausgegeben oder protokolliert.

Provider (`LLM_PROVIDER`):
- "saia" (Standard): GWDG SAIA / Chat AI, OpenAI-kompatibel (`SAIA_BASE_URL`, `SAIA_MODEL`, `GWDG_API_KEY`).
- "anthropic" (optional): Anthropic API (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_EFFORT`).
Es gibt keinen automatischen Wechsel zwischen den Providern.
"""
from __future__ import annotations

import os
from typing import Optional

PROVIDER_SAIA = "saia"
PROVIDER_ANTHROPIC = "anthropic"
PROVIDERS = (PROVIDER_SAIA, PROVIDER_ANTHROPIC)
DEFAULT_PROVIDER = PROVIDER_SAIA

DEFAULT_SAIA_BASE_URL = "https://chat-ai.academiccloud.de/v1"
DEFAULT_SAIA_MODEL = "gemma-4-31b-it"    # Verbindungskandidat (Diagnose bestanden); Extraktionsqualität nicht validiert
DEFAULT_SAIA_TIMEOUT = 120               # Lese-Timeout je kleinem Batch (s); Ausgangswert, keine garantierte Laufzeit
DEFAULT_SAIA_MAX_TOKENS = 16000          # Obergrenze je Aufruf; das Budget je Batch wird kleiner berechnet
DEFAULT_SAIA_THINKING = "aus"            # "aus": dokumentierten Non-Thinking-Schalter des Modellprofils nutzen; "modell": nichts senden
DEFAULT_SAIA_BATCH_FIELDS = 8            # höchstens so viele Felder je Extraktionsbatch
DEFAULT_SAIA_BATCH_CHARS = 20000         # Zielumfang Seitentext je Batch (Zeichen); Seiten werden nie weggelassen
DEFAULT_SAIA_TEMPERATURE = 0.0           # wie im Chat-Beispiel der SAIA-Doku; für Extraktion deterministischer
DEFAULT_SAIA_RESPONSE_FORMAT = "none"    # "none" | "json_object"; response_format ist in der SAIA-Doku nicht dokumentiert

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
# Modelle, für die die serverseitige Ausweichlösung bei Ablehnungen genutzt werden kann
FALLBACK_CAPABLE_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}

_PLACEHOLDER_MARKERS = ("DEIN", "PLATZHALTER", "YOUR_", "XXX")


def _secrets_value(name: str) -> Optional[str]:
    try:
        import streamlit as st

        if name in st.secrets:
            value = st.secrets[name]
            if value not in (None, ""):
                return str(value)
    except Exception:
        # Keine secrets.toml vorhanden oder außerhalb von Streamlit.
        pass
    return None


def get_setting(name: str, default: Optional[str] = None) -> Optional[str]:
    """1. Streamlit Secrets, 2. Umgebungsvariable, 3. Standardwert (leere Werte zählen als nicht gesetzt)."""
    value = _secrets_value(name)
    if value is not None:
        return value
    value = os.environ.get(name)
    if value not in (None, ""):
        return value
    return default


def _secret(name: str) -> Optional[str]:
    key = get_setting(name)
    if not key:
        return None
    k = key.strip()
    if not k or any(m in k.upper() for m in _PLACEHOLDER_MARKERS) or k in {"sk-ant-...", "..."}:
        return None  # Vorlage wurde noch nicht ausgefüllt
    return k


def provider() -> str:
    value = (get_setting("LLM_PROVIDER", DEFAULT_PROVIDER) or DEFAULT_PROVIDER).strip().lower()
    return value if value in PROVIDERS else f"ungültig:{value}"


# --------------------------------------------------------------------------- SAIA
def gwdg_api_key() -> Optional[str]:
    return _secret("GWDG_API_KEY")


def saia_base_url() -> str:
    return (get_setting("SAIA_BASE_URL", DEFAULT_SAIA_BASE_URL) or DEFAULT_SAIA_BASE_URL).strip().rstrip("/")


def saia_model() -> str:
    return (get_setting("SAIA_MODEL", DEFAULT_SAIA_MODEL) or DEFAULT_SAIA_MODEL).strip()


def _num(name: str, default, cast):
    try:
        return cast(get_setting(name, str(default)))
    except (TypeError, ValueError):
        return default


def saia_timeout() -> float:
    return max(10.0, _num("SAIA_TIMEOUT", DEFAULT_SAIA_TIMEOUT, float))


def saia_max_tokens() -> int:
    return max(256, _num("SAIA_MAX_TOKENS", DEFAULT_SAIA_MAX_TOKENS, int))


def saia_temperature() -> float:
    return min(2.0, max(0.0, _num("SAIA_TEMPERATURE", DEFAULT_SAIA_TEMPERATURE, float)))


def saia_thinking() -> str:
    value = (get_setting("SAIA_THINKING", DEFAULT_SAIA_THINKING) or DEFAULT_SAIA_THINKING).strip().lower()
    return value if value in ("aus", "modell") else DEFAULT_SAIA_THINKING


def saia_batch_fields() -> int:
    return min(30, max(1, _num("SAIA_BATCH_FIELDS", DEFAULT_SAIA_BATCH_FIELDS, int)))


def saia_batch_chars() -> int:
    return max(2000, _num("SAIA_BATCH_CHARS", DEFAULT_SAIA_BATCH_CHARS, int))


def saia_response_format() -> str:
    value = (get_setting("SAIA_RESPONSE_FORMAT", DEFAULT_SAIA_RESPONSE_FORMAT) or "none").strip().lower()
    return value if value in ("none", "json_object") else "none"


# --------------------------------------------------------------------------- Anthropic (optional)
def anthropic_api_key() -> Optional[str]:
    return _secret("ANTHROPIC_API_KEY")


def model_id() -> str:
    return get_setting("ANTHROPIC_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def effort() -> str:
    value = (get_setting("ANTHROPIC_EFFORT", DEFAULT_EFFORT) or DEFAULT_EFFORT).lower()
    return value if value in {"low", "medium", "high", "xhigh", "max"} else DEFAULT_EFFORT


# --------------------------------------------------------------------------- providerneutral
def api_key() -> Optional[str]:
    """Schlüssel des aktiven Providers (nur intern verwenden, nie anzeigen)."""
    p = provider()
    if p == PROVIDER_SAIA:
        return gwdg_api_key()
    if p == PROVIDER_ANTHROPIC:
        return anthropic_api_key()
    return None


def key_name() -> str:
    return "ANTHROPIC_API_KEY" if provider() == PROVIDER_ANTHROPIC else "GWDG_API_KEY"


def active_model() -> str:
    return model_id() if provider() == PROVIDER_ANTHROPIC else saia_model()


def provider_label() -> str:
    p = provider()
    if p == PROVIDER_SAIA:
        return "GWDG SAIA (Chat AI)"
    if p == PROVIDER_ANTHROPIC:
        return "Anthropic API"
    return f"unbekannter Provider ({p.split(':', 1)[-1]})"


def data_flow_text() -> str:
    """Datenschutzbeschreibung des tatsächlichen Datenflusses für die Oberfläche."""
    if provider() == PROVIDER_ANTHROPIC:
        return ("Datenschutz: Bei der KI-Extraktion wird nur der Text automatisch ausgewählter Abschluss- und "
                "Anhangseiten an die Anthropic API (Claude) übertragen, nicht das ganze PDF.")
    return ("Datenschutz: Bei der KI-Extraktion wird nur der Text automatisch ausgewählter Abschluss- und Anhangseiten "
            f"per HTTPS an den GWDG-Dienst SAIA/Chat AI ({saia_base_url()}) übertragen und dort vom Modell "
            f"„{saia_model()}“ verarbeitet, nicht das ganze PDF. Laut GWDG-Modellübersicht werden Eingaben an die "
            "GWDG-gehosteten Open-Weight-Modelle nicht gespeichert; eine eigene Aussage zur Speicherung bei "
            "API-Aufrufen enthält die SAIA-API-Dokumentation nicht. Externe Modelle (z. B. OpenAI, Anthropic) "
            "leitet SAIA an deren Server weiter – für Geschäftsberichte daher ein GWDG-gehostetes Modell wählen.")


def config_problem() -> Optional[str]:
    """Verständliche Beschreibung einer fehlenden/ungültigen Konfiguration (ohne Schlüsselwerte)."""
    p = provider()
    if p.startswith("ungültig:"):
        return (f"LLM_PROVIDER = „{p.split(':', 1)[1]}“ ist ungültig. Zulässig: „saia“ (Standard) oder "
                "„anthropic“.")
    if api_key() is None:
        return (f"KI-Extraktion nicht konfiguriert: {key_name()} fehlt oder enthält noch den Platzhalter "
                f"(Provider {provider_label()}).")
    if p == PROVIDER_SAIA and not saia_base_url().startswith("https://"):
        return "SAIA_BASE_URL muss mit https:// beginnen."
    return None


def api_status() -> dict:
    """Konfigurationsstatus ohne Preisgabe des Schlüssels."""
    return {"provider": provider(), "provider_label": provider_label(), "api_key_set": api_key() is not None,
            "key_name": key_name(), "model": active_model(),
            "base_url": saia_base_url() if provider() == PROVIDER_SAIA else "Anthropic API",
            "effort": effort()}
