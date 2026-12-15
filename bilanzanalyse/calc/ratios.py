"""Kennzahlenkatalog und deterministische Berechnung (Formelblatt Abschnitt 4).

Stabile Kennzahl-IDs (z. B. `eigenkapitalquote_bereinigt`); „F1“ usw. sind nur Anzeigekennungen
des Formelblatts. Quoten werden intern als Dezimalzahl gespeichert (0,1599 = 15,99 %).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from ..methods import MethodProfile
from .inputs import InputRef, Inputs
from .split import SplitResult
from .structure import StructureResult

UNIT_QUOTE = "quote"     # Anzeige in %, Veränderung in Prozentpunkten
UNIT_FACTOR = "faktor"   # Anzeige als Faktor (z. B. 1,1053) und Wachstum in %
UNIT_DAYS = "tage"
UNIT_YEARS = "jahre"

IMPL_DONE = "umgesetzt"
IMPL_PLANNED = "geplant (Erweiterung, nicht umgesetzt)"


@dataclass
class Operand:
    label: str
    value: Optional[float]
    source: str = ""     # Feld-IDs bzw. Strukturbilanz/Erfolgsspaltung
    note: str = ""


@dataclass
class MetricResult:
    metric_id: str
    code: str
    year: int
    value: Optional[float]
    unit: str
    formula: str
    basis: str
    formula_version: str
    profile_id: str
    operands: list[Operand] = field(default_factory=list)
    available: bool = False
    reason: str = ""                 # Verfügbarkeitsgrund bei „nicht berechenbar“
    interpretable: bool = True
    interpretation_note: str = ""
    variant: str = ""                # z. B. "Durchschnitt" / "Stichtag (Ersatz)"
    warnings: list[str] = field(default_factory=list)
    growth: Optional[float] = None   # nur E1: Faktor − 1


@dataclass(frozen=True)
class MetricDef:
    metric_id: str
    code: str                 # Anzeigekennung laut Formelblatt
    name: str
    group: str                # Finanzwirtschaft / Erfolgswirtschaft / ROI
    formula: str
    basis: str
    unit: str
    hypothesis: str           # ↑ / ↓ / ○
    core: bool
    implementation: str
    explanation: str
    source: str = "Formelblatt 10.12.2026, Abschnitt 4"
    bbk_key: Optional[str] = None  # Schlüssel in den Branchen-Referenzdaten
    compute: Optional[Callable] = None


def _div(num: Optional[float], den: Optional[float]):
    if num is None or den is None:
        return None, "Eingang fehlt"
    if den == 0:
        return None, "Nenner ist 0"
    return num / den, ""


def _ref_op(r: InputRef) -> Operand:
    return Operand(r.label, r.value, r.field_id, r.reason if r.value is None else ("unklar" if r.unclear else ""))


@dataclass
class Ctx:
    inp: Inputs
    year: int
    structures: dict[int, StructureResult]
    splits: dict[int, SplitResult]
    profile: MethodProfile

    def s(self, y: Optional[int] = None) -> StructureResult:
        return self.structures.get(y or self.year) or StructureResult(year=y or self.year)

    def sp(self, y: Optional[int] = None) -> SplitResult:
        return self.splits.get(y or self.year) or SplitResult(year=y or self.year)


def _finish(m: MetricDef, ctx: Ctx, num, den, ops: list[Operand], den_label: str = "Nenner",
            positive_den: bool = True, variant: str = "", warnings=None) -> MetricResult:
    r = MetricResult(m.metric_id, m.code, ctx.year, None, m.unit, m.formula, m.basis, ctx.profile.formula_version,
                     ctx.profile.profile_id, ops, variant=variant, warnings=list(warnings or []))
    missing = [o for o in ops if o.value is None]
    if missing:
        r.reason = "nicht berechenbar: fehlende Eingänge – " + "; ".join(
            f"{o.label}" + (f" ({o.note})" if o.note else "") for o in missing)
        return r
    value, why = _div(num, den)
    if value is None:
        r.reason = f"nicht berechenbar: {why} ({den_label})"
        return r
    r.value, r.available = value, True
    if positive_den and den < 0:
        r.interpretable = False
        r.interpretation_note = (f"{den_label} ist negativ ({den:,.0f}). Der Rechenwert ist nicht wie üblich "
                                 "interpretierbar; keine Bewertung aus dem Vorzeichen ableiten.")
    if any(o.note == "unklar" for o in ops):
        r.warnings.append("Mindestens ein Eingang ist als unklar markiert.")
    return r


# ---------------------------------------------------------------- Kernformeln
def f1(m, c: Ctx):
    s = c.s()
    ops = [Operand("EK bilanzanalytisch", s.ek, "Strukturbilanz", s.missing.get("EK", "")),
           Operand("Strukturbilanzsumme", s.sbs, "Strukturbilanz", s.missing.get("AV", "") or s.missing.get("UV", ""))]
    r = _finish(m, c, s.ek, s.sbs, ops, "Strukturbilanzsumme")
    if r.available and s.ek is not None and s.ek < 0:
        r.interpretation_note = "Bilanzanalytisches EK ist negativ (Q&A Nr. 10/14: rechnerisch möglich)."
    return r


def f2(m, c: Ctx):
    s = c.s()
    ops = [Operand("Monetäres UV (Formelblatt)", s.monetaeres_uv, "Strukturbilanz", s.missing.get("UV", "")),
           Operand("Kurzfristiges FK bilanzanalytisch", s.kurzfr_fk, "Strukturbilanz", s.missing.get("kurzfr. FK", ""))]
    w = []
    if s.ifrs5_vw:
        w.append(f"IFRS-5-Vermögenswerte ({s.ifrs5_vw:,.0f}) sind im UV, aber nicht im Zähler enthalten.")
    if s.uv_rest:
        w.append("UV enthält eine Restgröße, die nicht im Zähler steht.")
    return _finish(m, c, s.monetaeres_uv, s.kurzfr_fk, ops, "kurzfristiges FK", warnings=w)


def f2_bbk(m, c: Ctx):
    s = c.s()
    kp, kr = c.inp.get("kurzfr_passiva", c.year), c.inp.get("kurzfr_rueckstellungen", c.year)
    den = None if kp.value is None or kr.value is None else kp.value - kr.value
    ops = [Operand("Monetäres UV (Formelblatt)", s.monetaeres_uv, "Strukturbilanz", s.missing.get("UV", "")),
           _ref_op(kp), _ref_op(kr)]
    return _finish(m, c, s.monetaeres_uv, den, ops, "kurzfristige Schulden ohne kurzfristige Rückstellungen",
                   warnings=["Näherung an die Bundesbank-Definition; HGB-Steuerrückstellungen u. a. bleiben unterschiedlich."])


def f3(m, c: Ctx):
    s = c.s()
    je, ab, fm = (c.inp.get(f, c.year) for f in ("jahresergebnis", "abschreibungen_netto", "fluessige_mittel"))
    ops = [_ref_op(je), _ref_op(ab), Operand("FK bilanzanalytisch", s.fk, "Strukturbilanz",
                                             s.missing.get("kurzfr. FK", "") or s.missing.get("langfr. FK", "")),
           _ref_op(fm)]
    num = None if je.value is None or ab.value is None else je.value + ab.value
    den = None if s.fk is None or fm.value is None else s.fk - fm.value
    return _finish(m, c, num, den, ops, "FK − flüssige Mittel")


def _f4(m, c: Ctx, average: bool):
    y = c.year
    cur, prev, u = c.inp.get("ford_lul", y), c.inp.get("ford_lul", y - 1), c.inp.get("umsatz", y)
    if average:
        ops = [_ref_op(cur), _ref_op(prev), _ref_op(u)]
        num = None if cur.value is None or prev.value is None else (cur.value + prev.value) / 2
        r = _finish(m, c, num, u.value, ops, "Umsatz", variant="Durchschnitt (t−1 und t)")
        if not r.available and prev.value is None:
            r.reason += f". Für den Durchschnitt {y} wird der Bestand 31.12.{y - 1} benötigt (Vorjahresbericht)."
        return r
    ops = [_ref_op(cur), _ref_op(u)]
    return _finish(m, c, cur.value, u.value, ops, "Umsatz", variant="Stichtag 31.12.")


def f4_avg(m, c):
    return _f4(m, c, True)


def f4_eod(m, c):
    return _f4(m, c, False)


def f5(m, c: Ctx):
    s = c.s()
    ops = [Operand("EK bilanzanalytisch", s.ek, "Strukturbilanz", s.missing.get("EK", "")),
           Operand("Langfristiges FK bilanzanalytisch", s.langfr_fk, "Strukturbilanz", s.missing.get("langfr. FK", "")),
           Operand("AV bilanzanalytisch", s.av, "Strukturbilanz", s.missing.get("AV", ""))]
    num = None if s.ek is None or s.langfr_fk is None else s.ek + s.langfr_fk
    return _finish(m, c, num, s.av, ops, "Anlagevermögen")


def e1(m, c: Ctx):
    u, uv = c.inp.get("umsatz", c.year), c.inp.get("umsatz", c.year - 1)
    r = _finish(m, c, u.value, uv.value, [_ref_op(u), _ref_op(uv)], "Umsatz Vorjahr")
    if r.available:
        r.growth = r.value - 1
    return r


def e2(m, c: Ctx):
    z, u = c.inp.get("zinsaufwand", c.year), c.inp.get("umsatz", c.year)
    r = _finish(m, c, None if z.value is None else abs(z.value), u.value, [_ref_op(z), _ref_op(u)], "Umsatz")
    if not r.available and z.value is None:
        r.reason += " Finanzaufwand insgesamt wird nicht als Ersatz verwendet (O-6)."
    return r


def e3(m, c: Ctx):
    s = c.s()
    je, z = c.inp.get("jahresergebnis", c.year), c.inp.get("zinsaufwand", c.year)
    ops = [_ref_op(je), _ref_op(z), Operand("Strukturbilanzsumme", s.sbs, "Strukturbilanz")]
    num = None if je.value is None or z.value is None else je.value + abs(z.value)
    return _finish(m, c, num, s.sbs, ops, "Strukturbilanzsumme")


def e4(m, c: Ctx):
    ebt, u = c.inp.get("ergebnis_vor_steuern", c.year), c.inp.get("umsatz", c.year)
    return _finish(m, c, ebt.value, u.value, [_ref_op(ebt), _ref_op(u)], "Umsatz")


def _a_operand(c: Ctx) -> Operand:
    sp = c.sp()
    note = sp.missing.get("A", "")
    if sp.n_proposed and not note:
        note = ""
    return Operand("Topf A (ordentlicher Betriebserfolg)", sp.a, "Erfolgsspaltung", note)


def _split_warnings(c: Ctx) -> list[str]:
    sp = c.sp()
    w = []
    if sp.n_proposed:
        w.append(f"Bereinigungsstand vorläufig: {sp.n_proposed} Umbuchungsvorschlag/-vorschläge noch nicht entschieden.")
    if sp.deviations:
        w.append("Enthält dokumentierte Methodenabweichung(en) in der Erfolgsspaltung.")
    return w


def e5(m, c: Ctx):
    u = c.inp.get("umsatz", c.year)
    return _finish(m, c, c.sp().a, u.value, [_a_operand(c), _ref_op(u)], "Umsatz", warnings=_split_warnings(c))


def roi(m, c: Ctx):
    s = c.s()
    return _finish(m, c, c.sp().a, s.sbs, [_a_operand(c), Operand("Strukturbilanzsumme", s.sbs, "Strukturbilanz")],
                   "Strukturbilanzsumme", warnings=_split_warnings(c))


# ---------------------------------------------------------------- Katalog
METRICS: list[MetricDef] = [
    MetricDef("eigenkapitalquote_bereinigt", "F1", "Eigenkapitalquote (bereinigt)", "Finanzwirtschaft",
              "EK bilanzanalytisch / Strukturbilanzsumme", "bereinigt", UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Anteil des bilanzanalytischen Eigenkapitals am Gesamtkapital (F. 90).", bbk_key="F1", compute=f1),
    MetricDef("liquiditaet_2_formelblatt", "F2", "Liquiditätsgrad 2 (Formelblatt)", "Finanzwirtschaft",
              "Monetäres UV (Formelblatt) / kurzfristiges FK bilanzanalytisch", "bereinigt", UNIT_QUOTE, "↑", True,
              IMPL_DONE, "Definition des Formelblatts: Zähler einschließlich kurzfristiger Finanzanlagen und sonstiger "
                         "kurzfristiger Vermögenswerte; Nenner einschließlich kurzfristiger Rückstellungen, Minderheiten"
                         "ergebnis und Dividende (F. 102).", bbk_key="F2", compute=f2),
    MetricDef("schuldentilgungsfaehigkeit", "F3", "Schuldentilgungsfähigkeit", "Finanzwirtschaft",
              "(Jahresergebnis + Abschreibungen netto) / (FK bilanzanalytisch − flüssige Mittel)", "gemischt (O-2)",
              UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Cashflow-Näherung im Verhältnis zur Nettoverschuldung (F. 96); Jahresergebnis laut GuV (O-1).",
              bbk_key="F3", compute=f3),
    MetricDef("kundenziel_durchschnitt", "F4", "Kundenziel in % (Durchschnitt)", "Finanzwirtschaft",
              "((Forderungen LuL 31.12. t−1 + 31.12. t) / 2) / Umsatz t", "unbereinigt, Durchschnitt (O-3)", UNIT_QUOTE,
              "↓", True, IMPL_DONE, "Durchschnittlicher Forderungsbestand im Verhältnis zum Umsatz (F. 82).",
              bbk_key=None, compute=f4_avg),
    MetricDef("kundenziel_stichtag", "F4-S", "Kundenziel in % (Stichtag)", "Finanzwirtschaft",
              "Forderungen LuL 31.12. t / Umsatz t", "unbereinigt, Stichtag (O-3 Ersatz/Branchenvergleich)", UNIT_QUOTE,
              "↓", True, IMPL_DONE, "Stichtagsvariante; Bundesbank rechnet mit dem Stichtag.", bbk_key="F4",
              compute=f4_eod),
    MetricDef("anlagedeckung", "F5", "Anlagedeckung", "Finanzwirtschaft",
              "(EK bilanzanalytisch + langfristiges FK) / AV bilanzanalytisch", "bereinigt", UNIT_QUOTE, "↑", True,
              IMPL_DONE, "Deckung des Anlagevermögens durch langfristiges Kapital (F. 73).", bbk_key="F5", compute=f5),
    MetricDef("umsatzveraenderung", "E1", "Umsatzveränderung", "Erfolgswirtschaft", "Umsatz t / Umsatz t−1",
              "unbereinigt", UNIT_FACTOR, "↑", True, IMPL_DONE,
              "Faktor; Wachstum in % = Faktor − 1 (F. 117).", bbk_key="E1", compute=e1),
    MetricDef("zinsaufwandsquote", "E2", "Zinsaufwandsquote", "Erfolgswirtschaft",
              "Zinsaufwand (inkl. Leasingzinsen) / Umsatz", "unbereinigt", UNIT_QUOTE, "↓", True, IMPL_DONE,
              "UKV: Gesamtleistung = Umsatz (F. 158); kein Finanzaufwand insgesamt (O-6).", bbk_key="E2", compute=e2),
    MetricDef("gesamtkapitalrentabilitaet", "E3", "Gesamtkapitalrentabilität", "Erfolgswirtschaft",
              "(Jahresergebnis + Zinsaufwand) / Strukturbilanzsumme", "gemischt", UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Verzinsung des Gesamtkapitals (F. 152).", bbk_key="E3", compute=e3),
    MetricDef("umsatzrentabilitaet_vereinfacht", "E4", "Vereinfachte Umsatzrentabilität", "Erfolgswirtschaft",
              "Ergebnis vor Steuern / Umsatz", "unbereinigt", UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Ergebnis vor Ertragsteuern im Verhältnis zum Umsatz (F. 156).", bbk_key="E4", compute=e4),
    MetricDef("umsatzrentabilitaet_bereinigt", "E5", "Bereinigte Umsatzrentabilität", "Erfolgswirtschaft",
              "Topf A / Umsatz", "bereinigt (Erfolgsspaltung)", UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Ordentlicher Betriebserfolg je Umsatzeinheit (Kap. 31/35); zugleich rechter Ast des ROI-Baums.",
              compute=e5),
    MetricDef("roi", "ROI", "Return on Investment (ROI)", "ROI-Kennzahlensystem", "Topf A / Strukturbilanzsumme",
              "bereinigt, Jahresendwerte", UNIT_QUOTE, "↑", True, IMPL_DONE,
              "Spitzenkennzahl des ROI-Baums (Folie 180).", compute=roi),
    MetricDef("liquiditaet_2_bbk_naehe", "F2-BBk", "Liquiditätsgrad 2 – BBk-nahe Variante", "Finanzwirtschaft",
              "Monetäres UV (Formelblatt) / (kurzfristige Schulden laut Bilanz − kurzfristige Rückstellungen)",
              "Variante (Arbeitsvorschlag, proposed)", UNIT_QUOTE, "↑", False, IMPL_DONE,
              "Zusatzvariante für den Branchenvergleich: Nenner ohne kurzfristige Rückstellungen wie bei der "
              "Bundesbank. Benötigt das Feld „kurzfristige Rückstellungen“.", bbk_key="F2", compute=f2_bbk),
]

# Erweiterungen laut Formelblatt 4.2/4.3 – im Katalog geführt, nicht umgesetzt
PLANNED: list[tuple[str, str, str]] = [
    ("F6", "Anlagenintensität", "AV / SBS"), ("F7", "Vorratsintensität", "Vorräte / SBS"),
    ("F8", "Anlagenabnutzungsgrad", "kum. AfA / AK/HK Sachanlagen"), ("F9", "Kurzfristige FK-Quote", "kurzfr. FK / SBS"),
    ("F10", "Dynamischer Verschuldungsgrad", "(FK − flüssig) / operativer Cashflow"),
    ("E6", "Materialaufwandsquote", "Materialaufwand / Umsatz"), ("E7", "Personalaufwandsquote", "Personalaufwand / Umsatz"),
    ("E8", "EK-Rentabilität bereinigt vor Steuern", "(A + B) / EK"),
] + [(f"Z{i}", n, f) for i, (n, f) in enumerate([
    ("Sachanlagenintensität", "(Sachanlagen + Nutzungsrechte) / SBS"), ("Kundenziel (DSO, Stichtag)", "Ford. LuL / Umsatz × 360"),
    ("Lagerdauer (DIH)", "Vorräte / Umsatz × 360"), ("Lieferantenziel (DPO)", "Ø Verb. LuL / Materialaufwand × 360"),
    ("Nettokapitalbindungsdauer", "DSO + DIH − DPO"), ("Investitionsquote", "Nettozugänge / AK/HK t−1"),
    ("Wachstumsquote", "Nettozugänge / AfA"), ("Kapitalumschlagshäufigkeit (Kennzahl)", "Umsatz / SBS"),
    ("Statischer Verschuldungsgrad", "FK / EK"), ("Deckungsgrad I", "EK / AV"), ("Liquidität 1. Grades", "flüssig / kurzfr. FK"),
    ("Liquidität 3. Grades", "UV / kurzfr. FK")], start=1)]

METRIC_BY_ID = {m.metric_id: m for m in METRICS}
CORE_METRIC_IDS = [m.metric_id for m in METRICS if m.core]
SELECTABLE_METRIC_IDS = [m.metric_id for m in METRICS]


def compute_metric(m: MetricDef, ctx: Ctx) -> MetricResult:
    return m.compute(m, ctx)


def f4_primary(avg: MetricResult, eod: MetricResult) -> MetricResult:
    """O-3: Durchschnitt, sonst gekennzeichneter Stichtagsersatz (Formel wechselt nicht unbemerkt)."""
    if avg.available:
        return avg
    if eod.available:
        r = MetricResult(**{**eod.__dict__})
        r.metric_id, r.code = avg.metric_id, avg.code
        r.variant = "Stichtag statt Ø (Ersatz nach O-3)"
        r.warnings = list(eod.warnings) + [f"Stichtag statt Ø, da Bestand 31.12.{avg.year - 1} fehlt "
                                           "(Vorjahresbericht nicht hochgeladen)."]
        r.formula = eod.formula + "  [Ersatz für Ø nach O-3]"
        return r
    return avg
