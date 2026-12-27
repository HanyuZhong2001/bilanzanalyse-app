"""Deterministische Zahlenverarbeitung (Vorzeichen, Tausender-/Dezimaltrennzeichen).

Die KI liefert den Wert so, wie er im Bericht gedruckt ist. Die Umwandlung in
eine Zahl erfolgt hier regelbasiert, damit Vorzeichen und Trennzeichen
nachvollziehbar behandelt werden.
"""
from __future__ import annotations

import re
from typing import Optional

DASHES = "–—−‒"  # Gedankenstriche / Minuszeichen
EMPTY_MARKERS = {"", "-", "–", "—", "−", "n.a.", "n/a", "k.a.", "x"}


def detect_decimal_convention(texts: list[str]) -> str:
    """'de' (1.234,5) oder 'en' (1,234.5) anhand eindeutiger Zahlenmuster."""
    joined = re.sub(r"\b(0?[1-9]|[12]\d|3[01])\.(0?[1-9]|1[0-2])\b(\.(\d{4}|\d{2})?)?", " ", "\n".join(texts))  # Datumsangaben
    de = len(re.findall(r"\b[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?\b", joined)) + len(re.findall(r"\b\d+,\d{1,2}\b", joined))
    en = len(re.findall(r"\b[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?\b", joined)) \
        + len(re.findall(r"\b\d+\.\d{1,2}\b(?!\.)", joined))
    ungrouped = {c for c in ",." if re.search(rf"\b(?!(?:19|20)\d\d\b)\d{{4,}}\{c}\d", joined)}   # „1431,000“: eindeutig dezimal
    if len(ungrouped) == 1:
        return "de" if "," in ungrouped else "en"
    return "en" if en > de * 1.5 else "de"


def parse_number(printed: Optional[str], convention: str = "de") -> Optional[float]:
    """Gedruckten Betrag in eine Zahl umwandeln. Gibt None zurück, wenn nicht eindeutig."""
    if printed is None:
        return None
    s = str(printed).strip()
    if s.lower() in EMPTY_MARKERS:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()
    s = s.replace(" ", "").replace(" ", "").replace("'", "")
    if s and (s[0] == "-" or s[0] in DASHES):
        negative = True
        s = s[1:]
    if s.endswith("-") or (s and s[-1] in DASHES):
        negative = True
        s = s[:-1]
    s = re.sub(r"[^\d.,]", "", s)
    if not s or not re.search(r"\d", s):
        return None
    if convention == "en":
        s = s.replace(",", "")
    else:
        s = s.replace(".", "").replace(",", ".")
    try:
        value = float(s)
    except ValueError:
        return None
    return -value if negative else value


def number_variants(printed: str) -> list[str]:
    """Schreibvarianten eines gedruckten Betrags für die Fundstellensuche."""
    base = printed.strip()
    variants = {base}
    core = base.strip("()").lstrip("-" + DASHES).strip()
    if core:
        variants.add(core)
    return [v for v in variants if v]


def format_value(value: Optional[float], decimals: int = 0) -> str:
    """Deutsche Darstellung; None wird als Lücke angezeigt, nicht als 0."""
    if value is None:
        return "nicht verfügbar"
    if decimals == 0 and abs(value - round(value)) > 1e-9:
        decimals = 1
    s = f"{value:,.{decimals}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")
