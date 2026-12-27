"""Einheitliche Darstellung von Kennzahlen (Prozent, Prozentpunkte, Faktor) und Beträgen."""
from __future__ import annotations

from typing import Optional

from .calc.ratios import UNIT_DAYS, UNIT_FACTOR, UNIT_QUOTE, UNIT_YEARS, MetricResult
from .numbers import format_value


def de(x: float, decimals: int) -> str:
    if round(x, decimals) == 0:
        x = 0.0  # keine Anzeige von „-0“
    s = f"{x:,.{decimals}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def amount(x: Optional[float], decimals: int = 0) -> str:
    return "–" if x is None else de(x, decimals)


def growth_text(factor: float) -> str:
    """Umsatzfaktor t/t−1 als Veränderung in % mit Vorzeichen (gerechnet wird unverändert mit dem Faktor)."""
    g = (factor - 1) * 100
    return f"{'+' if round(g, 1) > 0 else ''}{de(g, 1)} %".replace("-", "−")


def ref_value(ref) -> str:
    """Branchenwert wie die Kennzahl anzeigen: Quoten in %, Umsatzveränderung als Wachstum in %."""
    return growth_text(ref.value) if ref.unit == "Faktor" else f"{ref.printed} %"


def control_texts(c) -> tuple[str, str]:
    """Differenz und Toleranz einer Rechenkontrolle in lesbarer Form (rein technische Toleranz = „exakt“)."""
    exact = c.tolerance < 1e-6
    tol = "exakt" if exact else "±" + f"{c.tolerance:g}".replace(".", ",") + " Mio."
    if c.diff is None:
        return "–", tol
    if exact:
        return ("0" if c.ok else f"{c.diff:+.6f}".replace(".", ",")), tol
    return ("0" if round(c.diff, 1) == 0 else f"{c.diff:+.1f}".replace(".", ",")), tol


def metric_value(m: Optional[MetricResult], short: bool = False) -> str:
    if m is None:
        return "–"
    if not m.available or m.value is None:
        return "nicht berechenbar"
    if m.unit == UNIT_QUOTE:
        txt = de(m.value * 100, 2) + " %"
    elif m.unit == UNIT_FACTOR:
        txt = growth_text(m.value) + ("" if short else f" (Faktor {de(m.value, 4)})")
    elif m.unit == UNIT_DAYS:
        txt = de(m.value, 1) + " Tage"
    elif m.unit == UNIT_YEARS:
        txt = de(m.value, 2) + " Jahre"
    else:
        txt = format_value(m.value, 2)
    if not m.interpretable:
        txt += " ⚠"
    return txt


def metric_change(cur: Optional[MetricResult], prev: Optional[MetricResult]) -> str:
    """Veränderung: Quoten und Umsatzveränderung in Prozentpunkten. Nur bei gleicher Basis/Variante."""
    if not cur or not prev or not cur.available or not prev.available:
        return "–"
    if cur.variant != prev.variant:
        return "nicht vergleichbar (unterschiedliche Basis)"
    if not cur.interpretable or not prev.interpretable:
        return "nicht interpretierbar"
    d = cur.value - prev.value
    if cur.unit == UNIT_QUOTE:
        return f"{'+' if d >= 0 else ''}{de(d * 100, 2)} PP"
    if cur.unit == UNIT_FACTOR:
        return f"{'+' if d >= 0 else ''}{de(d * 100, 1)} PP"
    return f"{'+' if d >= 0 else ''}{de(d, 4)}"


def tendency(cur: Optional[MetricResult], prev: Optional[MetricResult], hypothesis: str) -> str:
    """Rechnerische Richtung relativ zur Arbeitshypothese (keine Bewertung, kein Kreditvotum)."""
    if metric_change(cur, prev) in ("–", "nicht interpretierbar") or cur.variant != prev.variant:
        return "keine Aussage"
    d = cur.value - prev.value
    if abs(d) < 1e-12 or hypothesis == "○":
        return "unverändert" if abs(d) < 1e-12 else "ohne Hypothese"
    up = d > 0
    return "in Richtung der Hypothese" if (up and hypothesis == "↑") or (not up and hypothesis == "↓") \
        else "entgegen der Hypothese"


def node_value(value: Optional[float], unit: str) -> str:
    if value is None:
        return "nicht verfügbar"
    if unit == "quote":
        return de(value * 100, 2) + " %"
    if unit == "faktor":
        return de(value, 4)
    return de(value, 0)
