"""Strukturbilanz (Formelblatt Abschnitt 2) mit Überleitung und Gegenbuchungen.

Berichtete Werte bleiben unverändert; die analytischen Werte entstehen nur über die
ausgewiesenen Überleitungszeilen. Jede Korrektur hat eine Gegenbuchung.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from ..methods import MethodProfile
from ..models import AV_MISSING, AV_NOT_APPLICABLE, AV_NOT_SEPARATE, HR_ASSET, AnalysisCase
from .inputs import InputRef, Inputs, describe_missing

AV_ITEMS = ["sonst_immat_vw", "sachanlagen", "nutzungsrechte", "langfr_finanzanlagen", "sonst_langfr_fin_vw",
            "sonst_langfr_vw"]
AV_OPTIONAL = ["equity_beteiligungen"]  # eigene Bilanzzeile, nur wenn vorhanden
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
    open_text: str = ""    # Anzeige statt eines Betrags, z. B. „n. e.“ (nicht ermittelbar, nicht 0)


NOT_DETERMINED = "n. e."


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


# Stille Reserven/Lasten bei Finanzinstrumenten (Pflichtschritt; Vorgabe Dozent 18.12.2026)
RS_DONE = "ermittelt"
RS_NONE = "kein Ansatz (nicht anwendbar)"
RS_INCLUDED = "in anderer Angabe enthalten"
RS_OPEN = "nicht ermittelbar"

RESERVE_GROUPS = [
    # (Schlüssel, Bezeichnung, Buchwert-Feld, Zeitwert-Feld, Art, Fristigkeit)
    ("verb_lang", "Langfristige Finanzverbindlichkeiten (fortgeführte AK)", "finverb_lang_buchwert",
     "finverb_lang_zeitwert", "verbindlichkeit", "langfristig"),
    ("verb_kurz", "Kurzfristige Finanzverbindlichkeiten (fortgeführte AK)", "finverb_kurz_buchwert",
     "finverb_kurz_zeitwert", "verbindlichkeit", "kurzfristig"),
    ("verm_ac", "Finanzielle Vermögenswerte (fortgeführte AK)", "finverm_ac_buchwert", "finverm_ac_zeitwert",
     "vermoegen", "langfristig"),
]


@dataclass
class ReserveItem:
    key: str
    label: str
    year: int
    kind: str              # verbindlichkeit / vermoegen
    maturity: str
    book: Optional[float]
    fair: Optional[float]
    amount: Optional[float]  # + stille Reserve, − stille Last (Wirkung auf das EK)
    state: str
    note: str = ""
    fields: tuple[str, ...] = ()


def reserve_items(case: AnalysisCase, inp: Inputs, year: int) -> list[ReserveItem]:
    """Pflichtermittlung je Gruppe; fehlende Angaben werden nie als 0 behandelt."""
    out = []
    for key, label, fb, ff, kind, mat in RESERVE_GROUPS:
        b, f = inp.get(fb, year), inp.get(ff, year)
        item = ReserveItem(key, label, year, kind, mat, b.value, f.value, None, RS_OPEN, fields=(fb, ff))
        if b.value is not None and f.value is not None:
            item.amount = (b.value - f.value) if kind == "verbindlichkeit" else (f.value - b.value)
            item.state = RS_DONE
            item.note = ("Buchwert − beizulegender Zeitwert" if kind == "verbindlichkeit"
                         else "beizulegender Zeitwert − Buchwert")
        elif AV_NOT_APPLICABLE in (b.availability, f.availability):
            item.state, item.amount = RS_NONE, 0.0
            src = next((v for v in (case.get(ff, year), case.get(fb, year)) if v is not None and v.correction_reason), None)
            item.note = (src.correction_reason + (f" ({src.correction_ref})" if src.correction_ref else "")) if src else \
                "als nicht anwendbar erfasst (z. B. keine solchen Instrumente oder Buchwert ≈ Zeitwert)"
        elif AV_NOT_SEPARATE in (b.availability, f.availability):
            item.state, item.amount = RS_INCLUDED, 0.0
            item.note = "in einer anderen Angabe enthalten (z. B. Gesamtsumme ohne Fristigkeit)"
        else:
            missing = [r for r in (b, f) if r.value is None]
            item.note = "fehlt: " + describe_missing(missing)
        out.append(item)
    by_key = {i.key: i for i in out}
    sister = {"verb_lang": "verb_kurz", "verb_kurz": "verb_lang"}
    for item in [i for i in out if i.state == RS_INCLUDED]:
        # „enthalten“ gilt nur, wenn die andere Gruppe tatsächlich ermittelt ist – sonst bleibt die Angabe offen (nicht 0)
        other = by_key.get(sister.get(item.key, ""))
        if item.book is not None or item.fair is not None or other is None or other.state != RS_DONE:
            item.state, item.amount = RS_OPEN, None
            item.note = ("nur Buchwert oder nur Zeitwert dieser Gruppe ausgewiesen; Teilpositionen (z. B. Anleihen) im Anhang "
                         "prüfen" if item.book is not None or item.fair is not None
                         else "nicht separat ausgewiesen und in keiner ermittelten Angabe enthalten")
    for hr in case.hidden_reserves:
        if hr.year != year or not hr.active:
            continue
        kind = "vermoegen" if hr.kind == HR_ASSET else "verbindlichkeit"
        amt = hr.amount
        out.append(ReserveItem(hr.rid, f"Zusätzlich erfasst: {hr.label}", year, kind, hr.maturity, hr.book_value,
                               hr.fair_value, amt, RS_DONE if amt is not None else RS_OPEN,
                               hr.evidence or hr.note))
    return out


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
    reserves_long: float = 0.0       # stille Reserven langfristiger Finanzverbindlichkeiten
    reserves_short: float = 0.0      # stille Reserven kurzfristiger Finanzverbindlichkeiten
    reserves_assets: float = 0.0     # stille Reserven finanzieller Vermögenswerte (fortgeführte AK)
    reserve_items: list[ReserveItem] = field(default_factory=list)
    reserves_open: list[str] = field(default_factory=list)  # nicht ermittelbare Gruppen
    reserves_open_kinds: set[str] = field(default_factory=set)  # langfristig / kurzfristig / vermoegen
    goodwill_open: bool = False      # Goodwill nur in einer Sammelposition enthalten (nicht gekürzt)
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
    """Kaufmännische Rundung auf ganze Zahl (wie Excel RUNDEN)."""
    return float(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def dividend_for(inp: Inputs, year: int) -> DividendResult:
    """Ausgewiesene Dividendensumme vorrangig, sonst Σ (Dividende je Aktie × dividendenberechtigte Aktien)."""
    total = inp.get("dividendensumme", year)
    if total.value is not None:
        return DividendResult(total.value, "ausgewiesene Dividendensumme", "", [total])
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
                                            f"Mio. gerundet (ungerundet {raw:.3f})", note, used)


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


def _reserve_line(res: StructureResult, kind: str, amount: float, label: str, fields: tuple[str, ...], note: str,
                  counter: str = "") -> Line:
    """Korrekturzeile; nicht ermittelbare Gruppen zeigen „n. e.“ statt 0."""
    if kind not in res.reserves_open_kinds:
        return Line(label, amount + 0.0, "korrektur", fields, note, counter)
    why = "nicht ermittelbar: Buchwert oder Zeitwert fehlt – nicht berücksichtigt, nicht 0"
    if amount:
        return Line(label, amount, "korrektur", fields, f"{note}; teilweise {why}", counter)
    return Line(label, None, "korrektur", fields, why, counter, NOT_DETERMINED)


def compute_structure(case: AnalysisCase, inp: Inputs, year: int, profile: MethodProfile) -> StructureResult:
    tol = profile.tolerance_balance
    res = StructureResult(year=year)

    # ---------------- Anlagevermögen ----------------
    excl = [inp.get(f, year) for f in AV_EXCLUDED]
    opt = [f for f in AV_OPTIONAL if inp.get(f, year).value is not None]
    av_sum, av_lines, av_missing = _group(inp, year, AV_ITEMS + opt)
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
            if excl_vals[0] and abs(diff + excl_vals[0]) <= tol:
                res.notes.append(f"{year}: Die Einzelposten übersteigen die langfristigen Vermögenswerte genau um den "
                                 "Goodwill – vermutlich enthält „Sonstige immaterielle Vermögenswerte“ den Goodwill noch "
                                 "(Doppelzählung). Bitte die Bilanzzeile als „Immaterielle Vermögenswerte insgesamt“ "
                                 "erfassen.")
            if abs(diff) > tol:
                res.av = av_sum + diff
                av_lines_out.append(Line("Nicht einzeln zugeordnete langfristige Vermögenswerte (Restgröße)", diff,
                                         "rest", ("langfr_aktiva",),
                                         "= Summe langfristige Vermögenswerte − erfasste Einzelposten − Goodwill − "
                                         "aktive latente Steuern (Arbeitsregel, prüfen). Häufige Ursache: eine "
                                         "Bilanzzeile ist keinem Feld zugeordnet oder als „nicht separat“ erfasst "
                                         "(z. B. Equity-Beteiligungen, langfristige Wertpapiere, immaterielle "
                                         "Vermögenswerte)."))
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
    gw = inp.get("goodwill", year)
    if gw.value is None and gw.availability == AV_NOT_SEPARATE:
        res.goodwill_open = True
        res.assumptions.append(
            f"Goodwill {year} ist in der Bilanz nicht separat ausgewiesen (z. B. in „Immaterielle Vermögenswerte“). "
            "Nach Formelblatt wird er vom EK gekürzt – Betrag aus dem Anhang (Buchwerte der immateriellen "
            "Vermögenswerte) in Schritt 1 erfassen. Bis dahin bleibt er im AV und im EK – Ergebnis vorläufig.")

    # ---------------- Stille Reserven/Lasten (Pflicht) ----------------
    res.reserve_items = reserve_items(case, inp, year)
    for it in res.reserve_items:
        if it.amount is None:
            res.reserves_open.append(it.label)
            res.reserves_open_kinds.add("vermoegen" if it.kind == "vermoegen" else it.maturity)
            continue
        if it.kind == "vermoegen":
            res.reserves_assets += it.amount
        elif it.maturity == "kurzfristig":
            res.reserves_short += it.amount
        else:
            res.reserves_long += it.amount
    if res.reserves_open:
        res.assumptions.append(f"Stille Reserven/Lasten {year} nicht vollständig ermittelbar ("
                               + "; ".join(res.reserves_open) + "). Nicht als 0 behandelt – Ergebnis vorläufig.")
    if res.av is not None and (res.reserves_assets or "vermoegen" in res.reserves_open_kinds):
        res.av += res.reserves_assets
        av_lines_out.append(_reserve_line(res, "vermoegen", res.reserves_assets,
                                          "+ stille Reserven / − stille Lasten finanzieller Vermögenswerte",
                                          ("finverm_ac_buchwert", "finverm_ac_zeitwert"),
                                          "beizulegender Zeitwert − Buchwert", "Gegenbuchung: + Eigenkapital"))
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
                                 "bleiben im UV enthalten; nicht Teil des monetären UV der F2"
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
        res.assumptions.append(f"Minderheitenergebnis {year} nicht angegeben: als 0 angesetzt (ausdrückliche Annahme).")
    res.dividend = dividend_for(inp, year)
    gw_v = gw.value if gw.value is not None else (0.0 if gw.counts_as_zero_in_sum else None)
    dta_v = dta.value if dta.value is not None else (0.0 if dta.counts_as_zero_in_sum else None)
    res.ek_reported = ek.value
    needed = {"Eigenkapital": ek.value, "Goodwill": gw_v, "Aktive latente Steuern": dta_v,
              "Dividende": res.dividend.value}
    if all(v is not None for v in needed.values()):
        reserves = res.reserves_long + res.reserves_short + res.reserves_assets
        res.ek = ek.value - gw_v - dta_v - res.minority - res.dividend.value + reserves
    else:
        res.missing["EK"] = "; ".join(f"{k} fehlt" for k, v in needed.items() if v is None) + (
            f" ({res.dividend.note})" if res.dividend.value is None and res.dividend.note else "")
    b = res.bridge_lines
    b.append(Line("Eigenkapital laut Konzernbilanz (inkl. nicht beherrschender Anteile)", ek.value, "bericht",
                  ("eigenkapital",)))
    gw_open = gw_v is None or res.goodwill_open
    b.append(Line("− Geschäfts- oder Firmenwerte", None if gw_open else -gw_v, "korrektur", ("goodwill",),
                  "nicht ermittelbar: Betrag fehlt – nicht berücksichtigt, nicht 0" if gw_open else "",
                  "Gegenbuchung: Kürzung der Aktiva (nicht im AV)", NOT_DETERMINED if gw_open else ""))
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
    b.append(_reserve_line(res, "langfristig", res.reserves_long,
                           "+ stille Reserven / − stille Lasten langfristiger Finanzverbindlichkeiten",
                           ("finverb_lang_buchwert", "finverb_lang_zeitwert"), "Buchwert − beizulegender Zeitwert",
                           "Gegenbuchung: − langfristiges Fremdkapital"))
    b.append(_reserve_line(res, "kurzfristig", res.reserves_short,
                           "+ stille Reserven / − stille Lasten kurzfristiger Finanzverbindlichkeiten",
                           ("finverb_kurz_buchwert", "finverb_kurz_zeitwert"), "Buchwert − beizulegender Zeitwert",
                           "Gegenbuchung: − kurzfristiges Fremdkapital"))
    b.append(_reserve_line(res, "vermoegen", res.reserves_assets,
                           "+ stille Reserven / − stille Lasten finanzieller Vermögenswerte",
                           ("finverm_ac_buchwert", "finverm_ac_zeitwert"), "beizulegender Zeitwert − Buchwert",
                           "Gegenbuchung: + Anlagevermögen"))
    b.append(Line("Eigenkapital bilanzanalytisch", res.ek, "summe", (),
                  "vorläufig – ohne die mit „n. e.“ gekennzeichneten Korrekturen" if res.reserves_open else ""))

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
    p.append(_reserve_line(res, "langfristig", -res.reserves_long,
                           "− stille Reserven / + stille Lasten langfristiger Finanzverbindlichkeiten", (),
                           "Gegenbuchung zur EK-Korrektur"))
    p.append(Line("Kurzfristiges Fremdkapital", res.kurzfr_fk, "summe"))
    p.append(Line("Kurzfristige Schulden laut Bilanz", kp_v, "bericht", ("kurzfr_passiva",),
                  "" if kp.value is not None else "abgeleitet"))
    sv = inp.get("schulden_veraeusserung", year)
    if sv.value:
        p.append(Line("davon Schulden aus Veräußerungsgruppen (IFRS 5)", sv.value, "hinweis",
                      ("schulden_veraeusserung",), "bleiben im kurzfristigen FK enthalten"))
    kr = inp.get("kurzfr_rueckstellungen", year)
    if kr.value is not None:
        p.append(Line("davon kurzfristige Rückstellungen", kr.value, "hinweis", ("kurzfr_rueckstellungen",),
                      "im kurzfristigen FK und damit im Nenner der F2 enthalten (Bundesbank-Definition ohne Rückstellungen)"))
    p.append(Line("+ Ergebnisanteil nicht beherrschender Anteile", res.minority, "korrektur", ("ergebnis_minderheiten",),
                  "Gegenbuchung zur EK-Kürzung"))
    p.append(Line("+ Dividendenvorschlag", None if res.dividend is None else res.dividend.value, "korrektur", (),
                  "Gegenbuchung zur EK-Kürzung"))
    p.append(_reserve_line(res, "kurzfristig", -res.reserves_short,
                           "− stille Reserven / + stille Lasten kurzfristiger Finanzverbindlichkeiten", (),
                           "Gegenbuchung zur EK-Korrektur"))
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
        res.controls.append(Control(f"Bilanzsumme − Goodwill − aktive lat. Steuern + stille Reserven Vermögenswerte = "
                                    f"SBS {year}", res.sbs, bs.value - gw_v - dta_v + res.reserves_assets, tol,
                                    "Gegenbuchung der Aktivkorrekturen"))
    return res
