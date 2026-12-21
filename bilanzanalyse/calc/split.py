"""Erfolgsspaltung A/B/C/D mit allgemeinem Umbuchungsregister (Formelblatt Abschnitt 3).

Ausgangspunkt: A = Betriebsergebnis laut GuV, B = Finanzerträge − Finanzaufwendungen, C = D = 0.
Jede übernommene Umbuchung entfernt ihren Ergebnisbeitrag aus dem Ursprungstopf und fügt ihn
dem Zieltopf hinzu; die Summe A+B+C+D bleibt unverändert. Nur Einträge mit Status „übernommen“
wirken. Vorgeschlagene Einträge bleiben offen und werden als solche ausgewiesen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..methods import RULE_BY_ID, MethodProfile
from ..models import RC_ACCEPTED, RC_PROPOSED, RC_REJECTED, AnalysisCase, Reclassification
from .inputs import Inputs, describe_missing
from .structure import Control


@dataclass
class AppliedReclass:
    rc: Reclassification
    amount: Optional[float]
    to_pot: str
    applied: bool
    note: str = ""


@dataclass
class SplitResult:
    year: int
    a_reported: Optional[float] = None      # Betriebsergebnis laut GuV
    b_reported: Optional[float] = None
    b_source: str = ""
    pots: dict[str, Optional[float]] = field(default_factory=lambda: {"A": None, "B": None, "C": None, "D": None})
    betriebsleistung_guv: Optional[float] = None
    betriebsaufwand_guv: Optional[float] = None
    betriebsleistung: Optional[float] = None
    betriebsaufwand: Optional[float] = None
    bl_note: str = ""
    ebt: Optional[float] = None
    entries: list[AppliedReclass] = field(default_factory=list)
    controls: list[Control] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    missing: dict[str, str] = field(default_factory=dict)
    n_proposed: int = 0
    n_accepted: int = 0
    n_rejected: int = 0
    deviations: list[str] = field(default_factory=list)

    @property
    def a(self) -> Optional[float]:
        return self.pots["A"]

    @property
    def b(self) -> Optional[float]:
        return self.pots["B"]

    @property
    def ab(self) -> Optional[float]:
        if self.a is None or self.b is None:
            return None
        return self.a + self.b

    @property
    def state_label(self) -> str:
        if self.n_proposed:
            return f"vorläufig – {self.n_proposed} Umbuchungsvorschlag/-vorschläge offen"
        return "alle erfassten Umbuchungen entschieden"


def rule_amount(rc: Reclassification, inp: Inputs) -> tuple[Optional[float], str, str]:
    """Ergebnisbeitrag und Zieltopf eines Eintrags; bei Feldbezug aus dem aktuellen Rohwert."""
    if not rc.field_id:
        return rc.amount, rc.to_pot, ""
    ref = inp.get(rc.field_id, rc.year)
    if ref.value is None:
        return None, rc.to_pot, f"Rohwert fehlt ({describe_missing([ref])})"
    rule = RULE_BY_ID.get(rc.rule)
    sign = rule.sign if rule else ("ertrag" if (rc.amount or 0) >= 0 else "aufwand")
    v = ref.value
    if sign == "ertrag":
        return v, rc.to_pot, ""
    if sign == "aufwand":
        return -v, rc.to_pot, ""
    # netto: Aufwand (+) -> C mit −Wert; Ertrag (−) -> D mit +|Wert|
    if v > 0:
        return -v, "C", f"Wert {v:+,.0f}: Aufwand im Jahr -> C"
    if v < 0:
        return -v, "D", f"Wert {v:+,.0f}: Ertrag aus Auflösung/Reduzierung -> D"
    return 0.0, rc.to_pot, "Betrag 0"


def compute_split(case: AnalysisCase, inp: Inputs, year: int, profile: MethodProfile) -> SplitResult:
    res = SplitResult(year=year)
    be = inp.get("betriebsergebnis", year)
    fe, fa, fer = inp.get("finanzertraege", year), inp.get("finanzaufwendungen", year), inp.get("finanzergebnis", year)
    ebt = inp.get("ergebnis_vor_steuern", year)
    res.ebt = ebt.value
    res.a_reported = be.value
    fe_fa = fe.value - abs(fa.value) if fe.value is not None and fa.value is not None else None
    if fer.value is not None:
        # Vorrang: ausgewiesenes Finanzergebnis. Es enthält alle Bestandteile zwischen EBIT und EBT
        # (z. B. sonstiges Finanzergebnis, Nettozinsaufwand Pensionen, IAS 29) – sonst fehlt ein Teil von B.
        res.b_reported = fer.value
        res.b_source = "ausgewiesenes Finanzergebnis (Saldo laut GuV)"
        if fe_fa is not None and abs(fe_fa - fer.value) > profile.tolerance_split:
            res.b_source += (f"; Finanzerträge − Finanzaufwendungen = {fe_fa:,.0f} – Differenz {fer.value - fe_fa:+,.0f} "
                             "= weitere Bestandteile des Finanzergebnisses (z. B. sonstiges Finanzergebnis)")
    elif fe_fa is not None:
        res.b_reported = fe_fa
        res.b_source = "Finanzerträge − Finanzaufwendungen"
    else:
        res.missing["B"] = describe_missing([r for r in (fe, fa, fer) if r.value is None])
    if be.value is None:
        res.missing["A"] = describe_missing([be])
    pots = {"A": be.value, "B": res.b_reported, "C": 0.0, "D": 0.0}

    # Betriebsleistung/-aufwand laut GuV (UKV: Aufwand als Restgröße)
    u, lz, sbe = inp.get("umsatz", year), inp.get("lizenz_provision", year), inp.get("sonst_betr_ertraege", year)
    parts = [u, lz, sbe]
    if all(r.value is not None or r.counts_as_zero_in_sum for r in parts):
        res.betriebsleistung_guv = sum(r.value or 0.0 for r in parts)
        if lz.counts_as_zero_in_sum:
            res.bl_note = "Lizenz-/Provisionserträge nicht separat ausgewiesen bzw. nicht vorhanden – nicht zusätzlich addiert."
        if be.value is not None:
            res.betriebsaufwand_guv = res.betriebsleistung_guv - be.value
    else:
        res.bl_note = "Betriebsleistung laut GuV nicht vollständig: " + describe_missing(
            [r for r in parts if r.value is None and not r.counts_as_zero_in_sum])
    bl, ba = res.betriebsleistung_guv, res.betriebsaufwand_guv

    # Umbuchungen anwenden
    seen_groups: dict[str, str] = {}
    seen_fields: dict[str, str] = {}
    for rc in [r for r in case.reclassifications if r.year == year]:
        if rc.status == RC_PROPOSED:
            res.n_proposed += 1
        elif rc.status == RC_ACCEPTED:
            res.n_accepted += 1
        else:
            res.n_rejected += 1
        amount, to_pot, note = rule_amount(rc, inp)
        applied = False
        if rc.status == RC_ACCEPTED:
            if amount is None:
                note = (note + "; " if note else "") + "nicht angewendet – Betrag fehlt"
            elif rc.overlap_group and rc.overlap_group in seen_groups:
                note = (f"nicht angewendet – Überlappungsgruppe '{rc.overlap_group}' bereits durch "
                        f"{seen_groups[rc.overlap_group]} belegt (keine Doppelerfassung)")
                res.controls.append(Control(f"Überlappung {rc.overlap_group} {year}", 1, 0, 0, note))
            elif rc.field_id and rc.field_id in seen_fields:
                note = f"nicht angewendet – Rohwert bereits durch {seen_fields[rc.field_id]} umgebucht"
                res.controls.append(Control(f"Doppelte Umbuchung {rc.field_id} {year}", 1, 0, 0, note))
            elif pots.get(rc.from_pot) is None:
                note = f"nicht angewendet – Topf {rc.from_pot} nicht ermittelbar"
            else:
                pots[rc.from_pot] -= amount
                pots[to_pot] = (pots.get(to_pot) or 0.0) + amount
                applied = True
                if rc.overlap_group:
                    seen_groups[rc.overlap_group] = rc.rid
                if rc.field_id:
                    seen_fields[rc.field_id] = rc.rid
                if bl is not None and ba is not None:
                    if rc.from_pot == "A":
                        if rc.pl_area == "ertrag":
                            bl -= amount
                        else:
                            ba += amount
                    elif to_pot == "A":
                        if rc.pl_area == "ertrag":
                            bl += amount
                        else:
                            ba -= amount
                if rc.method_deviation:
                    res.deviations.append(f"{rc.rid}: Umbuchung {rc.from_pot} -> {to_pot} ({rc.issue}) – dokumentierte "
                                          "Methodenabweichung von den Standardregeln")
        res.entries.append(AppliedReclass(rc, amount, to_pot, applied, note))
    if be.value is None:
        pots["A"] = None
    res.pots = pots
    res.betriebsleistung, res.betriebsaufwand = bl, ba
    if all(v is not None for v in pots.values()) and ebt.value is not None:
        res.controls.append(Control(f"A + B + C + D = Ergebnis vor Steuern {year}", sum(pots.values()), ebt.value,
                                    profile.tolerance_split))
    elif ebt.value is None:
        res.missing["EBT"] = describe_missing([ebt])
    if bl is not None and ba is not None and pots["A"] is not None:
        res.controls.append(Control(f"Betriebsleistung − Betriebsaufwand (bereinigt) = A {year}", bl - ba, pots["A"], 0.5))
    return res


def propose_standard_reclasses(case: AnalysisCase, inp: Inputs, years: list[int], origin: str = "Standardregel",
                               status: str = RC_PROPOSED) -> int:
    """Erzeugt fehlende Einträge der Standardregeln (keine Duplikate). Gibt die Anzahl neuer Einträge zurück."""
    from ..methods import RECLASS_RULES

    existing = {(r.rule, r.year) for r in case.reclassifications if r.rule}
    n = 0
    for year in years:
        for rule in RECLASS_RULES:
            if (rule.rule_id, year) in existing:
                continue
            ref = inp.get(rule.field_id, year)
            if ref.value is None or ref.value == 0:
                continue
            to_pot = rule.to_pot if rule.to_pot != "C/D" else ("C" if ref.value > 0 else "D")
            case.reclassifications.append(Reclassification(
                rid=f"U-{year}-{len([r for r in case.reclassifications if r.year == year]) + 1:02d}",
                year=year, issue=rule.issue, from_pot=rule.from_pot, to_pot=to_pot, pl_area=rule.pl_area,
                field_id=rule.field_id, rule=rule.rule_id, evidence=ref.source, reason=rule.reason, status=status,
                origin=origin, ambiguous=rule.ambiguous))
            n += 1
    return n


def check_overlap_conflict(case: AnalysisCase, rc: Reclassification) -> Optional[str]:
    """Verhindert, dass ein Gesamteffekt und seine Komponenten gleichzeitig übernommen werden."""
    for other in case.reclassifications:
        if other is rc or other.year != rc.year or other.status != RC_ACCEPTED:
            continue
        if rc.overlap_group and other.overlap_group == rc.overlap_group:
            return (f"{other.rid} derselben Überlappungsgruppe '{rc.overlap_group}' ist bereits übernommen. "
                    "Bitte zuerst verwerfen (keine Doppelerfassung).")
        if rc.field_id and other.field_id == rc.field_id:
            return f"Der Rohwert ist bereits durch {other.rid} umgebucht."
    return None


__all__ = ["SplitResult", "compute_split", "propose_standard_reclasses", "check_overlap_conflict", "RC_REJECTED"]
