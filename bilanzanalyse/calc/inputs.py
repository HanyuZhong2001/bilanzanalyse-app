"""Eingangsgrößen für den Rechenkern: normalisierte wirksame Werte mit Herkunft.

Der Rechenkern liest Rohwerte ausschließlich über diese Schicht. Hier wird nicht
geschätzt: Fehlende Werte bleiben fehlend (None) und tragen einen Grund.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Optional

from ..fields import FIELD_BY_ID
from ..models import (
    AV_ASSUMPTION,
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    AV_VALUE,
    STATUS_MISSING,
    STATUS_UNCLEAR,
    AnalysisCase,
)
from ..units import normalize


@dataclass(frozen=True)
class InputRef:
    field_id: str
    year: int
    value: Optional[float]          # normalisiert (Mio. Fallwährung bzw. EUR je Aktie / Mio. Stück)
    availability: str
    status: str
    reason: str = ""
    source: str = ""
    unclear: bool = False

    @property
    def name(self) -> str:
        f = FIELD_BY_ID.get(self.field_id)
        return f.name if f else self.field_id

    @property
    def has_value(self) -> bool:
        return self.value is not None

    @property
    def counts_as_zero_in_sum(self) -> bool:
        """In Summen 0, weil in anderer Position enthalten bzw. nicht vorhanden (kein Fehlen)."""
        return self.value is None and self.availability in (AV_NOT_SEPARATE, AV_NOT_APPLICABLE)

    @property
    def label(self) -> str:
        return f"{self.name} {self.year}"


# Aufwandsgrößen, die laut Felddefinition als positiver Betrag geführt werden; Berichte drucken sie teils negativ.
MAGNITUDE_FIELDS = {"zinsaufwand", "finanzaufwendungen", "umsatzkosten", "vertriebskosten", "verwaltungskosten",
                    "fue_kosten", "sonst_betr_aufwendungen", "materialaufwand", "personalaufwand", "planmaessige_afa",
                    "abschreibungen_netto", "abschreibungen_brutto", "wertaufholungen_brutto", "wertminderungen_av",
                    "wertaufholungen_av", "aufwand_einmalig"}
SAME_TOL = 0.5  # gleiche Bilanzzeile (Rundung)


def _source_text(v) -> str:
    parts = []
    if v.source_filename:
        parts.append(v.source_filename)
    if v.pdf_page:
        parts.append(f"PDF-S. {v.pdf_page}" + (f" (gedr. {v.printed_page})" if v.printed_page else ""))
    elif v.correction_ref:
        parts.append(v.correction_ref)
    elif v.source_ref:
        parts.append(v.source_ref)
    elif v.printed_page:
        parts.append(f"gedr. S. {v.printed_page}")
    if not parts and v.source:
        parts.append(v.source)
    return ", ".join(parts)


class Inputs:
    def __init__(self, case: AnalysisCase):
        self.case = case
        self._map: dict[tuple[str, int], InputRef] = {}
        self.derived: dict[tuple[str, int], str] = {}   # durch festen Code gebildete Eingänge mit Rechenweg
        cur = case.base_currency()
        for v in case.values:
            if v.fiscal_year is None:
                continue
            avail = v.availability
            if v.corrected_value is not None:
                avail = AV_VALUE if avail not in (AV_ASSUMPTION,) else avail
            norm = normalize(v, cur)
            reason = ""
            if norm.value is None:
                if avail == AV_NOT_SEPARATE:
                    reason = "nicht separat ausgewiesen" + (f" (enthalten in: {v.contained_in})" if v.contained_in else "")
                elif avail == AV_NOT_APPLICABLE:
                    reason = "nicht anwendbar"
                elif v.status == STATUS_MISSING or avail == AV_MISSING:
                    reason = "fehlt" + (f" – {v.note}" if v.note else "")
                else:
                    reason = norm.note or "nicht verwendbar"
                    avail = AV_MISSING if avail == AV_VALUE else avail
            value = norm.value
            if value is not None and value < 0 and v.field_id in MAGNITUDE_FIELDS:
                value = -value
                reason = (norm.note + "; " if norm.note else "") + "als Aufwand gedruckt mit Minuszeichen, positiv geführt"
            self._map[(v.field_id, v.fiscal_year)] = InputRef(
                v.field_id, v.fiscal_year, value, avail, v.status, reason or norm.note, _source_text(v),
                v.status == STATUS_UNCLEAR and v.corrected_value is None)
        for y in self.years():
            self._derive_intangibles(y)
            self._derive_depreciation(y)

    def _derive_intangibles(self, y: int) -> None:
        """Zeigt die Bilanz nur „Immaterielle Vermögenswerte“, rechnet fester Code Gesamtzeile − Goodwill."""
        total, gw, other = (self.get(f, y) for f in ("immat_vw_gesamt", "goodwill", "sonst_immat_vw"))
        if total.value is None:
            return
        gw_v = gw.value if gw.value is not None else (0.0 if gw.availability == AV_NOT_APPLICABLE else None)
        same_line = other.value is not None and abs(other.value - total.value) <= SAME_TOL and bool(gw_v)
        if other.value is not None and not same_line:
            return
        if gw_v is None:
            self._map[("sonst_immat_vw", y)] = replace(
                other, value=None, availability=AV_MISSING,
                reason=f"nur Gesamtzeile Immaterielle Vermögenswerte ({total.value:,.0f}) vorhanden; Goodwill fehlt, daher "
                       "nicht aufteilbar")
            return
        note = f"fester Code: Immaterielle Vermögenswerte insgesamt {total.value:,.0f} − Goodwill {gw_v:,.0f}"
        if same_line:
            note += " (erfasster Wert war die Gesamtzeile einschließlich Goodwill – keine Doppelzählung)"
        self.derived[("sonst_immat_vw", y)] = note
        self._map[("sonst_immat_vw", y)] = InputRef("sonst_immat_vw", y, total.value - gw_v, AV_VALUE, total.status, note,
                                                    total.source, total.unclear or gw.unclear)

    def _derive_depreciation(self, y: int) -> None:
        """Abschreibungen netto = vor Wertaufholungen − Wertaufholungen derselben Überleitung (Formelblatt F3: netto)."""
        net, gross, rev = (self.get(f, y) for f in ("abschreibungen_netto", "abschreibungen_brutto",
                                                    "wertaufholungen_brutto"))
        if net.value is not None or gross.value is None:
            return
        if rev.value is None and not rev.counts_as_zero_in_sum:
            self._map[("abschreibungen_netto", y)] = replace(
                net, reason=f"Abschreibungen vor Wertaufholungen {gross.value:,.0f} vorhanden; Wertaufholungen derselben "
                            "Überleitung fehlen – Betrag eintragen oder „nicht anwendbar“ festlegen, wenn es keine gab")
            return
        note = f"fester Code: Abschreibungen vor Wertaufholungen {gross.value:,.0f} − Wertaufholungen {rev.value or 0:,.0f}"
        self.derived[("abschreibungen_netto", y)] = note
        self._map[("abschreibungen_netto", y)] = InputRef("abschreibungen_netto", y, gross.value - (rev.value or 0.0),
                                                          AV_VALUE, gross.status, note, gross.source,
                                                          gross.unclear or rev.unclear)

    def get(self, field_id: str, year: int) -> InputRef:
        ref = self._map.get((field_id, year))
        if ref is None:
            return InputRef(field_id, year, None, AV_MISSING, STATUS_MISSING, "fehlt (nicht erfasst)")
        return ref

    def val(self, field_id: str, year: int) -> Optional[float]:
        return self.get(field_id, year).value

    def years(self) -> list[int]:
        return sorted({y for (_, y) in self._map})


def missing_of(refs: Iterable[InputRef]) -> list[InputRef]:
    return [r for r in refs if r.value is None]


def describe_missing(refs: Iterable[InputRef]) -> str:
    return "; ".join(f"{r.label}: {r.reason or 'fehlt'}" for r in refs)
