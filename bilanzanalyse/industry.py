"""Branchenvergleich mit versionierten Bundesbank-Referenzdaten.

Die Werte stehen in `referenzdaten/branchen_bundesbank_v1.csv` (mit Quelle, Ausgabe, Seite,
Bezugsjahr, Branche, Größenklasse, Rechtsform, Statistik, Definition, Einheit, Prüfstatus).
Sie werden nie durch ein Sprachmodell geschätzt. Die App schlägt einen Datensatz vor (feste Stichwortregel),
der Mensch wählt. Der Vergleich zeigt Abstand, „besser/schlechter“ nach der Arbeitshypothese (Formelblatt
Abschnitt 0, Vorgabe „Aufbau Seminararbeit“ Anlage 4) und die Einschränkungen – kein Bonitätsurteil.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from typing import Optional

from .calc.engine import AnalysisResult
import re

from .calc.ratios import METRIC_BY_ID, UNIT_FACTOR, MetricResult

DATA_FILE = "branchen_bundesbank_v1.csv"
DATA_VERSION = "branchen_bundesbank_v1"


@dataclass(frozen=True)
class RefValue:
    dataset_id: str
    kennzahl: str
    year: int
    value: float            # intern als Dezimalzahl (Quote) bzw. Faktor
    printed: str
    unit: str
    definition: str
    row: tuple              # vollständige Metadaten (sortierte Schlüssel/Werte)

    @property
    def meta(self) -> dict:
        return dict(self.row)


@dataclass
class Dataset:
    dataset_id: str
    label: str
    meta: dict
    values: list[RefValue] = field(default_factory=list)

    def years(self) -> list[int]:
        return sorted({v.year for v in self.values})

    def get(self, kennzahl: str, year: int) -> Optional[RefValue]:
        return next((v for v in self.values if v.kennzahl == kennzahl and v.year == year), None)


@lru_cache(maxsize=1)
def load_datasets() -> dict[str, Dataset]:
    text = resources.files("bilanzanalyse.referenzdaten").joinpath(DATA_FILE).read_text(encoding="utf-8")
    out: dict[str, Dataset] = {}
    for row in csv.DictReader(text.splitlines(), delimiter=";"):
        ds = out.get(row["datensatz_id"])
        if ds is None:
            label = (f"{row['branche']} · {row['groessenklasse']} · {row['rechtsform']} – Bundesbank, Ausgabe "
                     f"{row['ausgabe']}")
            meta = {k: row[k] for k in ("herausgeber", "publikation", "ausgabe", "quelle_url", "seite_tabelle", "branche",
                                        "wz_code", "groessenklasse", "rechtsform", "statistik", "vergleichbarer_kreis",
                                        "datenbasis", "pruefstatus", "pruefnotiz", "anzahl_unternehmen")}
            ds = out[row["datensatz_id"]] = Dataset(row["datensatz_id"], label, meta)
        raw = float(row["wert"])
        value = raw / 100 if row["einheit"] == "%" else raw
        ds.values.append(RefValue(row["datensatz_id"], row["kennzahl"], int(row["bezugsjahr"]), value,
                                  row["wert"].replace(".", ","), row["einheit"], row["bbk_definition"],
                                  tuple(sorted(row.items()))))
    return out


# Verbleibende Definitionsunterschiede je Kennzahl (Kurskennzahl vs. Bundesbank)
DIFFERENCES: dict[str, list[str]] = {
    "F1": ["Kurs: EK nach Abzug von Goodwill, aktiven latenten Steuern, Minderheitenergebnis und Dividende; Bundesbank-"
           "Eigenmittel (berichtigt) ziehen u. a. latente Steuern ab, Goodwill bleibt dort in den Beteiligungen.",
           "Nenner: Kurs-Strukturbilanzsumme vs. berichtigte Bilanzsumme der Bundesbank."],
    "F2": ["Nenner der App enthält kurzfristige Rückstellungen, Minderheitenergebnis und Dividende; die Bundesbank "
           "rechnet mit kurzfristigen Verbindlichkeiten ohne Rückstellungen. Der App-Wert fällt dadurch tendenziell "
           "niedriger aus.",
           "Zähler: beide Definitionen enthalten Wertpapiere bzw. kurzfristige Finanzanlagen."],
    "F3": ["Fremdmittel der Bundesbank: Verbindlichkeiten + Rückstellungen + passive RAP, abzüglich Kasse und Bankguthaben; "
           "Kurs: bilanzanalytisches FK einschließlich Dividende/Minderheitenergebnis."],
    "F4": ["Beide mit Jahresendwert (Stichtag) der Forderungen aus Lieferungen und Leistungen."],
    "F5": ["Langfristig verfügbares Kapital der Bundesbank: Eigenmittel + Pensionsrückstellungen + langfristige "
           "Verbindlichkeiten (ohne sonstige langfristige Rückstellungen); Kurs: EK + gesamtes langfristiges FK.",
           "Anlagevermögen der Bundesbank enthält Beteiligungen einschließlich Goodwill; Kurs-AV ohne Goodwill."],
    "E1": ["Branchenveränderung aus den Umsatzaggregaten des vergleichbaren Kreises (keine Kombination von Quartilen)."],
    "E2": ["Bundesbank: Zinsaufwendungen in % der Gesamtleistung; Kurs (UKV): Umsatz als Näherung der Gesamtleistung."],
    "E3": ["Kurs-Nenner: Strukturbilanzsumme; Bundesbank: berichtigte Bilanzsumme."],
    "E4": ["Weitgehend gleiche Abgrenzung (Ergebnis vor Gewinnsteuern / Umsatz)."],
}
GENERAL_LIMITS = [
    "Bundesbank-Werte beruhen auf HGB-Einzelabschlüssen deutscher Unternehmen; das Unternehmen berichtet einen "
    "IFRS-Konzernabschluss (u. a. Leasing nach IFRS 16, Konsolidierung, Auslandsgeschäft).",
    "Gewogene Durchschnitte werden von großen Unternehmen der Gruppe geprägt.",
]

# Kurskennzahl -> Vergleichsergebnis (je Kennzahl genau eine Definition)
# Kennzahlen, deren Bundesbank-Definition wesentlich abweicht (siehe DIFFERENCES): nur eingeschränkt vergleichbar
MATERIAL_DIFFERENCE = {"F1", "F2", "F3", "F5", "E3"}
LIMITED_NOTE = "eingeschränkt vergleichbar"
COMPARE_METRICS = [
    ("eigenkapitalquote_bereinigt", "F1"), ("liquiditaet_2_formelblatt", "F2"), ("schuldentilgungsfaehigkeit", "F3"),
    ("kundenziel", "F4"), ("anlagedeckung", "F5"), ("umsatzveraenderung", "E1"), ("zinsaufwandsquote", "E2"),
    ("gesamtkapitalrentabilitaet", "E3"), ("umsatzrentabilitaet_vereinfacht", "E4"),
]

J_BETTER = "besser als die Branche"
J_WORSE = "schlechter als die Branche"


@dataclass
class Comparison:
    metric_id: str
    kennzahl: str
    year: int
    company: Optional[MetricResult]
    ref: Optional[RefValue]
    distance: Optional[float]      # Unternehmen − Branche (Quote: Dezimal, Anzeige in PP; Faktor: absolut)
    comparability: str             # "eingeschränkt" / "nicht verfügbar"
    limits: list[str]
    year_gap: Optional[int] = None
    limited: bool = False            # Definition weicht wesentlich ab
    judgement: Optional[str] = None  # besser/schlechter als die Branche (Arbeitshypothese), sonst None


def judge(company: Optional[MetricResult], ref: Optional[RefValue], hypothesis: str) -> Optional[str]:
    """Formelblatt Abschn. 0: ↑ Wert ≥ Branche -> besser; ↓ Wert ≤ Branche -> besser; sonst schlechter."""
    if company is None or ref is None or not company.available or not company.interpretable or hypothesis == "○":
        return None
    if hypothesis == "↑":
        return J_BETTER if company.value >= ref.value else J_WORSE
    if hypothesis == "↓":
        return J_BETTER if company.value <= ref.value else J_WORSE
    return None


def active_dataset(case) -> Optional[str]:
    """Der vom Menschen bestätigte Datensatz – einzige Quelle für Oberfläche, Texte und PDF. Sonst None."""
    return case.industry_dataset if case.industry_confirmed and case.industry_dataset in load_datasets() else None


def compare(result: AnalysisResult, dataset_id: Optional[str]) -> list[Comparison]:
    datasets = load_datasets()
    ds = datasets.get(dataset_id or "")
    out = []
    for metric_id, key in COMPARE_METRICS:
        md = METRIC_BY_ID[metric_id]
        for y in result.years:
            mr = result.metric(metric_id, y)
            if ds is None:
                out.append(Comparison(metric_id, key, y, mr, None, None, "nicht verfügbar",
                                      ["Kein Branchendatensatz gewählt bzw. für diese Branche nicht vorhanden."]))
                continue
            cands = [v for v in ds.values if v.kennzahl == key and v.year <= y]
            ref = max(cands, key=lambda v: v.year) if cands else None
            limits = list(DIFFERENCES.get(key, [])) + GENERAL_LIMITS
            if ref is None:
                out.append(Comparison(metric_id, key, y, mr, None, None, "nicht verfügbar",
                                      [f"Datensatz enthält keinen Wert für {key} bis Bezugsjahr {y}."]))
                continue
            gap = y - ref.year
            if gap:
                limits = [f"Unternehmen Geschäftsjahr {y}, Branchenwert Bezugsjahr {ref.year}: Daten eines anderen "
                          f"Geschäftsjahres (Abstand {gap} Jahr(e))."] + limits
            dist = None
            if mr is not None and mr.available:
                dist = mr.value - ref.value
            out.append(Comparison(metric_id, key, y, mr, ref, dist, "eingeschränkt", limits, gap,
                                  key in MATERIAL_DIFFERENCE, judge(mr, ref, md.hypothesis)))
    return out


def year_note(result: AnalysisResult, dataset_id: Optional[str]) -> str:
    """Pflichthinweis (Vorgabe Dozent 18.12.2026): Branchenwerte stammen aus anderen Geschäftsjahren."""
    ds = load_datasets().get(dataset_id or "")
    if ds is None or result.t is None:
        return ""
    yrs = ds.years()
    used = max((y for y in yrs if y <= result.t), default=None)
    if used is None:
        return ""
    return (f"Hinweis: Die Branchenwerte stammen aus einem anderen Geschäftsjahr als die Unternehmenswerte. "
            f"Unternehmen: Geschäftsjahr {result.t}" + (f" (Vorjahr {result.t1})" if result.t1 else "")
            + f"; Branche: Bezugsjahr {used} (neuester verfügbarer Stand, {ds.meta['herausgeber']}, Ausgabe "
            f"{ds.meta['ausgabe']}). Der Vergleich ist deshalb nur eingeschränkt aussagekräftig.")


def distance_text(c: Comparison) -> str:
    if c.distance is None:
        return "–"
    m = METRIC_BY_ID.get(c.metric_id)
    if m is not None and m.unit == UNIT_FACTOR:
        return f"{c.distance * 100:+.1f}".replace(".", ",") + " PP"
    return f"{c.distance * 100:+.1f}".replace(".", ",") + " PP"


# Vorschlag der Vergleichsbranche: feste Stichwortregel (kein Sprachmodell); der Mensch bestätigt
BRANCH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "textil": ("sportartikel", "sportschuh", "schuhe", "bekleidung", "textil", "footwear", "apparel", "adidas", "puma"),
    "chemie": ("chemie", "chemisch", "kosmetik", "hautpflege", "klebstoff", "klebstoffe", "waschmittel",
               "consumer brands", "adhesive", "beiersdorf", "henkel", "nivea", "basf", "covestro", "wacker"),
}


def _branch_key(dataset_id: str) -> str:
    m = re.match(r"bbk-\d{4}-\d{2}-([a-z]+)-", dataset_id)
    return m.group(1) if m else dataset_id


def suggest_dataset(company: Optional[str], texts: list[str]) -> tuple[Optional[str], str]:
    """Vorschlag nach Stichworten in Firmenname und Berichtstext; neueste gegen das Original geprüfte Ausgabe."""
    datasets = load_datasets()
    low = " ".join([company or ""] + texts).lower()
    scores = {b: sum(low.count(k) for k in kws) for b, kws in BRANCH_KEYWORDS.items()}
    best = max(scores, key=lambda b: scores[b])
    if scores[best] == 0:
        return None, ("Kein passender hinterlegter Bundesbank-Datensatz erkannt. Vorhanden sind nur Textilien und "
                      "chemische Erzeugnisse; ohne passende Branche bleibt der Vergleich „nicht verfügbar“.")
    cands = [d for d in datasets.values() if _branch_key(d.dataset_id) == best]
    cands.sort(key=lambda d: ("geprüft" in d.meta["pruefstatus"] and "nicht" not in d.meta["pruefstatus"],
                              d.dataset_id))
    if not cands:
        return None, "Für die erkannte Branche ist kein Datensatz hinterlegt."
    hits = [k for k in BRANCH_KEYWORDS[best] if k in low][:5]
    return cands[-1].dataset_id, (f"Vorschlag nach Stichwörtern im Firmennamen bzw. Bericht ({', '.join(hits)}). "
                                  "Maßgeblich ist das umsatzstärkste Segment – bitte fachlich prüfen und bestätigen.")


def industry_hint(meta_company: Optional[str]) -> str:
    return ("Wählen Sie die Bundesbank-Branche nach dem umsatzstärksten Segment des Unternehmens. Der Vorschlag der App "
            "beruht nur auf Stichwörtern und ersetzt keine fachliche Prüfung.")
