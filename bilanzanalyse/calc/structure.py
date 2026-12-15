"""Strukturbilanz (Formelblatt Abschnitt 2) mit Überleitung und Gegenbuchungen.

Berichtete Werte bleiben unverändert; die analytischen Werte entstehen nur über die
ausgewiesenen Überleitungszeilen. Jede Korrektur hat eine Gegenbuchung.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from ..methods import MethodProfile
from ..models import AV_MISSING, AV_NOT_APPLICABLE, AV_NOT_SEPARATE, AnalysisCase
from .inputs import InputRef, Inputs, describe_missing

AV_ITEMS = ["sonst_immat_vw", "sachanlagen", "nutzungsrechte", "langfr_finanzanlagen", "sonst_langfr_fin_vw",
            "sonst_langfr_vw"]
AV_EXCLUDED = ["goodwill", "aktive_lat_steuern"]
MONETARY_ITEMS = ["fluessige_mittel", "kurzfr_finanzanlagen", "ford_lul", "sonst_kurzfr_fin_vw",
                  "ertragsteuerforderungen", "sonst_kurzfr_vw"]


@dataclass
class Line:
    label: str
    amount: Optional[float]
    kind: str = "posten"   # posten / korrektur / summe / rest / hinweis / bericht
    fields: tuple[str, ...] = ()
    note: str = ""
    counter: str = ""      # Gegenbuchung


@dataclass
class Control:
    name: str
    actual: Optional[float]
    expected: Optional[float]
    tolerance: float
    note: str = ""

    @property
    def diff(self) -> Optional[float]:
        if self.actual is None or self.expected is None:
            return None
        return self.actual - self.expected

    @property
    def ok(self) -> Optional[bool]:
        d = self.diff
        return None if d is None else abs(d) <= self.tolerance + 1e-9

    @property
    def state(self) -> str:
        if self.ok is None:
            return "nicht prüfbar"
        return "erfüllt" if self.ok else "nicht erfüllt"


@dataclass
class DividendResult:
    value: Optional[float]
    method: str
    note: str = ""
    inputs: list[InputRef] = field(default_factory=list)


@dataclass
class StructureResult:
    year: int
    av: Optional[float] = None
    vorraete: Optional[float] = None
    monetaeres_uv: Optional[float] = None
    ifrs5_vw: Optional[float] = None
    uv_rest: float = 0.0
    uv: Optional[float] = None
    fluessig: Optional[float] = None
    sbs: Optional[float] = None
    ek_reported: Optional[float] = None
    ek: Optional[float] = None
    langfr_fk: Optional[float] = None
    kurzfr_fk: Optional[float] = None
    fk: Optional[float] = None
    sbs_passiva: Optional[float] = None
    minority: Optional[float] = None
    dividend: Optional[DividendResult] = None
    reserves_long: float = 0.0
    reserves_short: float = 0.0
    aktiva_lines: list[Line] = field(default_factory=list)
    passiva_lines: list[Line] = field(default_factory=list)
    bridge_lines: list[Line] = field(default_factory=list)
    controls: list[Control] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    missing: dict[str, str] = field(default_factory=dict)  # Größe -> Grund

    @property
    def complete(self) -> bool:
        return self.sbs is not None and self.ek is not None and self.fk is not None


def excel_round(x: float) -> float:
    """Kaufmännische Rundung auf ganze Zahl (wie Excel RUNDEN), dokumentierte Rundung nach O-5."""
    return float(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def dividend_for(inp: Inputs, year: int) -> DividendResult:
    """O-5: ausgewiesene Dividendensumme vorrangig, sonst Σ (Dividende je Aktie × dividendenberechtigte Aktien)."""
    total = inp.get("dividendensumme", year)
    if total.value is not None:
        return DividendResult(total.value, "ausgewiesene Dividendensumme (O-5)", "", [total])
    if total.availability == AV_NOT_APPLICABLE:
        return DividendResult(0.0, "keine Dividende vorgeschlagen (als nicht anwendbar erfasst)", "", [total])
    dps, n = inp.get("dividende_je_aktie", year), inp.get("aktienanzahl_mio", year)
    dps_v, n_v = inp.get("dividende_je_vorzugsaktie", year), inp.get("aktienanzahl_vorzug_mio", year)
    if dps.value is None or n.value is None:
        return DividendResult(None, "nicht ermittelbar",
                              "Dividendensumme fehlt; Ersatzrechnung nicht möglich: " +
                              describe_missing([r for r in (dps, n) if r.value is None]), [total, dps, n])
    parts = [dps.value * n.value]
    used = [total, dps, n]
    note = ""
    pref_na = dps_v.availability == AV_NOT_APPLICABLE and n_v.availability in (AV_NOT_APPLICABLE, AV_MISSING)
    if dps_v.value is not None and n_v.value is not None:
        parts.append(dps_v.value * n_v.value)
        used += [dps_v, n_v]
    elif dps_v.value is not None or n_v.value is not None:
        return DividendResult(None, "nicht ermittelbar",
                              "Vorzugsaktien: Dividende je Aktie und Aktienanzahl müssen beide vorliegen.",
                              used + [dps_v, n_v])
    elif not pref_na:
        note = ("Ersatzrechnung nur mit Stammaktien; ob weitere Aktiengattungen bestehen, ist nicht erfasst – "
                "bitte prüfen.")
    raw = sum(parts)
    return DividendResult(excel_round(raw), "Ersatz: Σ Dividende je Aktie × Aktienanzahl, kaufmännisch auf ganze "
                                            f"Mio. gerundet (O-5; ungerundet {raw:.3f})", note, used)


def _group(inp: Inputs, year: int, items: list[str]) -> tuple[Optional[float], list[Line], list[InputRef]]:
    lines, missing, total = [], [], 0.0
    for fid in items:
        r = inp.get(fid, year)
        if r.value is not None:
            total += r.value
            lines.append(Line(r.name, r.value, "posten", (fid,), "Wert unklar – bitte prüfen" if r.unclear else ""))
        elif r.counts_as_zero_in_sum:
            lines.append(Line(r.name, None, "hinweis", (fid,), r.reason + " – nicht zusätzlich addiert"))
        else:
            missing.append(r)
            lines.append(Line(r.name, None, "hinweis", (fid,), r.reason or "fehlt"))
    return (None if missing else total), lines, missing


def compute_structure(case: AnalysisCase, inp: Inputs, year: int, profile: MethodProfile) -> StructureResult:
    tol = profile.tolerance_balance
    res = StructureResult(year=year)

    # ---------------- Anlagevermögen ----------------
    excl = [inp.get(f, year) for f in AV_EXCLUDED]
    av_sum, av_lines, av_missing = _group(inp, year, AV_ITEMS)
    langfr = inp.get("langfr_aktiva", year)
    excl_vals = [r.value if r.value is not None else (0.0 if r.counts_as_zero_in_sum else None) for r in excl]
    excl_known = all(v is not None for v in excl_vals)
    av_lines_out = list(av_lines)
    if av_sum is not None:
        res.av = av_sum
        if langfr.value is not None and excl_known:
            diff = langfr.value - (av_sum + sum(excl_vals))
            res.controls.append(Control(f"AV-Einzelposten + Goodwill + aktive lat. Steuern = langfristige Vermögenswerte "
                                        f"{year}", av_sum + sum(excl_vals), langfr.value, tol))
            if abs(diff) > tol:
                res.av = av_sum + diff
                av_lines_out.append(Line("Nicht einzeln zugeordnete langfristige Vermögenswerte (Restgröße)", diff,
                                         "rest", ("langfr_aktiva",),
                                         "= Summe langfristige Vermögenswerte − erfasste Einzelposten − Goodwill − "
                                         "aktive latente Steuern (Arbeitsregel, prüfen)"))
    elif langfr.value is not None and excl_known:
        res.av = langfr.value - sum(excl_vals)
        known = sum(r.value for r in (inp.get(f, year) for f in AV_ITEMS) if r.value is not None)
        av_lines_out.append(Line("Restgröße für fehlende Einzelposten", res.av - known, "rest", ("langfr_aktiva",),
                                 "AV aus Zwischensumme abgeleitet: langfristige Vermögenswerte − Goodwill − aktive "
                                 "latente Steuern; fehlend: " + ", ".join(r.name for r in av_missing)))
        res.notes.append(f"AV {year} aus der Zwischensumme abgeleitet (gleiche Definition, Einzelposten unvollständig).")
    else:
        res.missing["AV"] = describe_missing(av_missing + ([langfr] if langfr.value is None else [])
                                             + [r for r in excl if r.value is None and not r.counts_as_zero_in_sum])
    nr = inp.get("nutzungsrechte", year)
    if nr.availability == AV_NOT_SEPARATE:
        res.notes.append("Nutzungsrechte sind nicht separat ausgewiesen (in den Sachanlagen enthalten) und werden nicht "
                         "zusätzlich addiert.")
    res.aktiva_lines.append(Line("Anlagevermögen (bilanzanalytisch)", res.av, "summe", (),
                                 "ohne Goodwill und aktive latente Steuern"))
    res.aktiva_lines += av_lines_out

    # ---------------- Umlaufvermögen ----------------
    vorr = inp.get("vorraete", year)
    res.vorraete = vorr.value
    ifrs5 = inp.get("zur_veraeusserung_vw", year)
    res.ifrs5_vw = ifrs5.value if ifrs5.value is not None else (0.0 if ifrs5.counts_as_zero_in_sum else None)
    mon_sum, mon_lines, mon_missing = _group(inp, year, MONETARY_ITEMS)
    kurzfr = inp.get("kurzfr_aktiva", year)
    if ifrs5.value is None and not ifrs5.counts_as_zero_in_sum:
        # Ohne Angabe: IFRS 5 als nicht vorhanden nur dann, wenn die Zwischensumme ohne Rest aufgeht.
        if mon_sum is not None and vorr.value is not None and kurzfr.value is not None and \
                abs(kurzfr.value - mon_sum - vorr.value) <= tol:
            res.ifrs5_vw = 0.0
            res.notes.append("Keine IFRS-5-Vermögenswerte erfasst; die Zwischensumme geht ohne Rest auf.")
    uv_lines = []
    if mon_sum is not None:
        res.monetaeres_uv = mon_sum
    if mon_sum is not None and vorr.value is not None and res.ifrs5_vw is not None:
        res.uv = mon_sum + vorr.value + res.ifrs5_vw
        if kurzfr.value is not None:
            diff = kurzfr.value - res.uv
            res.controls.append(Control(f"UV-Einzelposten = kurzfristige Vermögenswerte {year}", res.uv, kurzfr.value,
                                        tol))
            if abs(diff) > tol:
                res.uv_rest = diff
                res.uv += diff
                uv_lines.append(Line("Nicht einzeln zugeordnete kurzfristige Vermögenswerte (Restgröße)", diff, "rest",
                                     ("kurzfr_aktiva",), "nicht im monetären UV der F2 enthalten (Arbeitsregel, prüfen)"))
    elif kurzfr.value is not None and vorr.value is not None and res.ifrs5_vw is not None:
        res.uv = kurzfr.value
        res.monetaeres_uv = kurzfr.value - vorr.value - res.ifrs5_vw
        known = sum(r.value for r in (inp.get(f, year) for f in MONETARY_ITEMS) if r.value is not None)
        uv_lines.append(Line("Restgröße für fehlende monetäre Einzelposten", res.monetaeres_uv - known, "rest",
                             ("kurzfr_aktiva",), "monetäres UV = kurzfristige Vermögenswerte − Vorräte − IFRS-5-"
                                                 "Vermögenswerte; fehlend: " + ", ".join(r.name for r in mon_missing)))
        res.notes.append(f"Monetäres UV {year} aus der Zwischensumme abgeleitet (Einzelposten unvollständig).")
    else:
        res.missing["UV"] = describe_missing(mon_missing + [r for r in (vorr, kurzfr) if r.value is None])
    fm, kfa = inp.get("fluessige_mittel", year), inp.get("kurzfr_finanzanlagen", year)
    if fm.value is not None and (kfa.value is not None or kfa.counts_as_zero_in_sum):
        res.fluessig = fm.value + (kfa.value or 0.0)
    res.aktiva_lines.append(Line("Umlaufvermögen", res.uv, "summe"))
    res.aktiva_lines.append(Line("Vorräte", vorr.value, "posten", ("vorraete",), vorr.reason if vorr.value is None else ""))
    res.aktiva_lines.append(Line("Monetäres Umlaufvermögen (Formelblatt)", res.monetaeres_uv, "summe", (),
                                 "flüssige Mittel, kurzfr. Finanzanlagen, Forderungen LuL, sonstige kurzfristige "
                                 "(finanzielle) Vermögenswerte, Ertragsteuerforderungen"))
    res.aktiva_lines += mon_lines
    res.aktiva_lines.append(Line("Zur Veräußerung gehaltene Vermögenswerte (IFRS 5)", ifrs5.value, "posten",
                                 ("zur_veraeusserung_vw",),
                                 "bleiben im UV enthalten (Q&A Nr. 5); nicht Teil des monetären UV der F2"
                                 if ifrs5.value else (ifrs5.reason or "")))
    res.aktiva_lines += uv_lines
    if res.av is not None and res.uv is not None:
        res.sbs = res.av + res.uv
    res.aktiva_lines.insert(0, Line("Strukturbilanzsumme (AV + UV)", res.sbs, "summe"))

    # ---------------- Eigenkapital ----------------
    ek = inp.get("eigenkapital", year)
    gw, dta = inp.get("goodwill", year), inp.get("aktive_lat_steuern", year)
    mino = inp.get("ergebnis_minderheiten", year)
    if mino.value is not None:
        res.minority = mino.value
    elif mino.counts_as_zero_in_sum:
        res.minority = 0.0
    elif profile.minority_missing_as_zero:
        res.minority = 0.0
        res.assumptions.append(f"Minderheitenergebnis {year} nicht angegeben: als 0 angesetzt (Formelblatt Abschnitt 0, "
                               "ausdrückliche Annahme).")
    res.dividend = dividend_for(inp, year)
    for hr in case.hidden_reserves:
        if hr.year == year and hr.active and hr.amount is not None:
            if hr.maturity == "kurzfristig":
                res.reserves_short += hr.amount
            else:
                res.reserves_long += hr.amount
    if not any(hr.year == year and hr.active for hr in case.hidden_reserves):
        res.assumptions.append(f"Stille Reserven/Lasten {year}: nicht angesetzt (O-4: nur Nutzereingabe; Methodenwahl).")
    gw_v = gw.value if gw.value is not None else (0.0 if gw.counts_as_zero_in_sum else None)
    dta_v = dta.value if dta.value is not None else (0.0 if dta.counts_as_zero_in_sum else None)
    res.ek_reported = ek.value
    needed = {"Eigenkapital": ek.value, "Goodwill": gw_v, "Aktive latente Steuern": dta_v,
              "Dividende": res.dividend.value}
    if all(v is not None for v in needed.values()):
        reserves = res.reserves_long + res.reserves_short
        res.ek = ek.value - gw_v - dta_v - res.minority - res.dividend.value + reserves
    else:
        res.missing["EK"] = "; ".join(f"{k} fehlt" for k, v in needed.items() if v is None) + (
            f" ({res.dividend.note})" if res.dividend.value is None and res.dividend.note else "")
    b = res.bridge_lines
    b.append(Line("Eigenkapital laut Konzernbilanz (inkl. nicht beherrschender Anteile)", ek.value, "bericht",
                  ("eigenkapital",)))
    b.append(Line("− Geschäfts- oder Firmenwerte", None if gw_v is None else -gw_v, "korrektur", ("goodwill",),
                  "", "Gegenbuchung: Kürzung der Aktiva (nicht im AV)"))
    b.append(Line("− Aktive latente Steuern", None if dta_v is None else -dta_v, "korrektur", ("aktive_lat_steuern",),
                  "", "Gegenbuchung: Kürzung der Aktiva (nicht im AV)"))
    b.append(Line("− Ergebnisanteil nicht beherrschender Anteile", None if res.minority is None else -res.minority,
                  "korrektur", ("ergebnis_minderheiten",),
                  "Annahme 0 (nicht angegeben)" if mino.value is None and not mino.counts_as_zero_in_sum else "",
                  "Gegenbuchung: + kurzfristiges FK"))
    b.append(Line("− Dividendenvorschlag für das Geschäftsjahr",
                  None if res.dividend.value is None else -res.dividend.value, "korrektur",
                  ("dividendensumme", "dividende_je_aktie", "aktienanzahl_mio"),
                  res.dividend.method + (f". {res.dividend.note}" if res.dividend.note else ""),
                  "Gegenbuchung: + kurzfristiges FK"))
    b.append(Line("+ stille Reserven / − stille Lasten (Nutzereingabe)", res.reserves_long + res.reserves_short,
                  "korrektur", (), "nur aktive Einträge (O-4)", "Gegenbuchung: − Finanzverbindlichkeiten (FK)"))
    b.append(Line("Eigenkapital bilanzanalytisch", res.ek, "summe"))

    # ---------------- Fremdkapital ----------------
    lp, kp = inp.get("langfr_passiva", year), inp.get("kurzfr_passiva", year)
    bs = inp.get("bilanzsumme", year)
    kp_v = kp.value
    if kp_v is None and bs.value is not None and ek.value is not None and lp.value is not None:
        kp_v = bs.value - ek.value - lp.value
        res.notes.append(f"Kurzfristige Schulden {year} aus Bilanzsumme − Eigenkapital − langfristige Schulden abgeleitet.")
    if lp.value is not None:
        res.langfr_fk = lp.value - res.reserves_long
    else:
        res.missing["langfr. FK"] = describe_missing([lp])
    if kp_v is not None and res.minority is not None and res.dividend.value is not None:
        res.kurzfr_fk = kp_v + res.minority + res.dividend.value - res.reserves_short
    else:
        res.missing["kurzfr. FK"] = describe_missing([kp]) if kp_v is None else "Minderheitenergebnis/Dividende fehlt"
    if res.langfr_fk is not None and res.kurzfr_fk is not None:
        res.fk = res.langfr_fk + res.kurzfr_fk
    if res.ek is not None and res.fk is not None:
        res.sbs_passiva = res.ek + res.fk
    p = res.passiva_lines
    p.append(Line("Strukturbilanzsumme (EK + FK)", res.sbs_passiva, "summe"))
    p.append(Line("Eigenkapital bilanzanalytisch", res.ek, "summe", (), "siehe Eigenkapitalüberleitung"))
    p.append(Line("Langfristiges Fremdkapital", res.langfr_fk, "summe"))
    p.append(Line("Langfristige Schulden laut Bilanz", lp.value, "bericht", ("langfr_passiva",)))
    p.append(Line("− stille Reserven langfristiger Finanzverbindlichkeiten", -res.reserves_long, "korrektur", (),
                  "nur Nutzereingabe (O-4)"))
    p.append(Line("Kurzfristiges Fremdkapital", res.kurzfr_fk, "summe"))
    p.append(Line("Kurzfristige Schulden laut Bilanz", kp_v, "bericht", ("kurzfr_passiva",),
                  "" if kp.value is not None else "abgeleitet"))
    sv = inp.get("schulden_veraeusserung", year)
    if sv.value:
        p.append(Line("davon Schulden aus Veräußerungsgruppen (IFRS 5)", sv.value, "hinweis",
                      ("schulden_veraeusserung",), "bleiben im kurzfristigen FK enthalten (Q&A Nr. 5)"))
    kr = inp.get("kurzfr_rueckstellungen", year)
    if kr.value is not None:
        p.append(Line("davon kurzfristige Rückstellungen", kr.value, "hinweis", ("kurzfr_rueckstellungen",),
                      "im kurzfristigen FK enthalten (Formelblatt); BBk-Definition ohne Rückstellungen"))
    p.append(Line("+ Ergebnisanteil nicht beherrschender Anteile", res.minority, "korrektur", ("ergebnis_minderheiten",),
                  "Gegenbuchung zur EK-Kürzung"))
    p.append(Line("+ Dividendenvorschlag", None if res.dividend is None else res.dividend.value, "korrektur", (),
                  "Gegenbuchung zur EK-Kürzung"))
    p.append(Line("− stille Reserven kurzfristiger Finanzverbindlichkeiten", -res.reserves_short, "korrektur", (),
                  "nur Nutzereingabe (O-4)"))
    p.append(Line("Fremdkapital gesamt", res.fk, "summe"))

    # ---------------- Kontrollen ----------------
    la = langfr.value
    if la is not None and kurzfr.value is not None and bs.value is not None:
        res.controls.append(Control(f"Rohbilanz: langfristige + kurzfristige Vermögenswerte = Bilanzsumme {year}",
                                    la + kurzfr.value, bs.value, tol))
    if ek.value is not None and lp.value is not None and kp.value is not None and bs.value is not None:
        res.controls.append(Control(f"Rohbilanz: Eigenkapital + Schulden = Bilanzsumme {year}",
                                    ek.value + lp.value + kp.value, bs.value, tol))
    if res.sbs is not None and res.sbs_passiva is not None:
        res.controls.append(Control(f"Strukturbilanz: AV + UV = EK + FK {year}", res.sbs, res.sbs_passiva, tol))
    if res.sbs is not None and bs.value is not None and gw_v is not None and dta_v is not None:
        res.controls.append(Control(f"Bilanzsumme − Goodwill − aktive lat. Steuern = SBS {year}",
                                    res.sbs, bs.value - gw_v - dta_v, tol,
                                    "Gegenbuchung der Aktivkürzungen"))
    return res
