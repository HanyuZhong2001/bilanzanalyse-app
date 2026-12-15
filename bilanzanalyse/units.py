"""Einheiten normalisieren (vor jeder Berechnung).

Beträge werden in die gemeinsame Recheneinheit „Mio.“ der Fallwährung umgerechnet.
Währungen werden nie umgerechnet: Ein Betrag in einer anderen Währung ist für die
Berechnung nicht verwendbar (keine unbelegte Wechselkursumrechnung).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .fields import KIND_COUNT, KIND_FLOW, KIND_PER_SHARE, KIND_STOCK
from .models import ExtractedValue

BASE_UNIT = "Mio."
AMOUNT_FACTORS = {"Einheiten": 1e-6, "Tsd.": 1e-3, "Mio.": 1.0, "Mrd.": 1e3}
COUNT_FACTORS = {"Stück": 1e-6, "Tsd. Stück": 1e-3, "Mio. Stück": 1.0, "Mrd. Stück": 1e3}

UNIT_MAP = [
    (r"mrd|billion|\bbn\b", "Mrd."),
    (r"mio|million|\bm\b|€m|eur ?m", "Mio."),
    (r"tsd|tausend|teur|thousand|t€|k€", "Tsd."),
]
CURRENCY_MAP = [(r"eur|€|euro", "EUR"), (r"usd|\$|dollar", "USD"), (r"chf|franken", "CHF"), (r"gbp|£", "GBP")]


def normalize_unit_text(text: str) -> tuple[Optional[str], Optional[str]]:
    """'in Mio. €' -> ('Mio.', 'EUR'); 'in €' -> ('Einheiten', 'EUR')."""
    low = (text or "").lower()
    unit = next((u for p, u in UNIT_MAP if re.search(p, low)), None)
    cur = next((c for p, c in CURRENCY_MAP if re.search(p, low)), None)
    if unit is None and cur is not None:
        unit = "Einheiten"
    return unit, cur


@dataclass
class Normalized:
    value: Optional[float]
    note: str = ""


def normalize(v: ExtractedValue, base_currency: Optional[str]) -> Normalized:
    """Wirksamen Wert in die Recheneinheit umrechnen."""
    raw = v.effective_value
    if raw is None:
        return Normalized(None, "kein wirksamer Wert")
    fdef = v.fdef
    kind = fdef.kind if fdef else KIND_FLOW
    if kind in (KIND_STOCK, KIND_FLOW):
        if v.currency and base_currency and v.currency != base_currency:
            return Normalized(None, f"Währung {v.currency} weicht von der Fallwährung {base_currency} ab – "
                                    "keine Umrechnung ohne belegten Kurs")
        unit = v.unit or BASE_UNIT
        factor = AMOUNT_FACTORS.get(unit)
        if factor is None:
            return Normalized(None, f"Einheit '{unit}' nicht umrechenbar")
        note = "" if unit == BASE_UNIT else f"umgerechnet aus {unit} (Faktor {factor:g})"
        return Normalized(raw * factor, note)
    if kind == KIND_COUNT:
        unit = v.unit or "Mio. Stück"
        factor = COUNT_FACTORS.get(unit)
        if factor is None:
            return Normalized(None, f"Stückeinheit '{unit}' nicht umrechenbar")
        return Normalized(raw * factor, "" if factor == 1 else f"umgerechnet aus {unit}")
    if kind == KIND_PER_SHARE:
        if v.currency and base_currency and v.currency != base_currency:
            return Normalized(None, f"Dividende je Aktie in {v.currency} – keine Umrechnung")
        unit = (v.unit or "Einheiten")
        if unit not in ("Einheiten", "EUR je Aktie", "je Aktie"):
            return Normalized(None, f"Einheit '{unit}' für Betrag je Aktie nicht eindeutig")
        return Normalized(raw)
    return Normalized(raw)
