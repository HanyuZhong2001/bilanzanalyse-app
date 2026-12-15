"""Eingangsgrößen für den Rechenkern: normalisierte wirksame Werte mit Herkunft.

Der Rechenkern liest Rohwerte ausschließlich über diese Schicht. Hier wird nicht
geschätzt: Fehlende Werte bleiben fehlend (None) und tragen einen Grund.
"""
from __future__ import annotations

from dataclasses import dataclass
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


def _source_text(v) -> str:
    parts = []
    if v.source_filename:
        parts.append(v.source_filename)
    if v.pdf_page:
        parts.append(f"PDF-S. {v.pdf_page}" + (f" (gedr. {v.printed_page})" if v.printed_page else ""))
    elif v.printed_page:
        parts.append(f"gedr. S. {v.printed_page}")
    if not parts and v.source:
        parts.append(v.source)
    return ", ".join(parts)


class Inputs:
    def __init__(self, case: AnalysisCase):
        self.case = case
        self._map: dict[tuple[str, int], InputRef] = {}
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
            self._map[(v.field_id, v.fiscal_year)] = InputRef(
                v.field_id, v.fiscal_year, norm.value, avail, v.status, reason or norm.note, _source_text(v),
                v.status == STATUS_UNCLEAR)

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
