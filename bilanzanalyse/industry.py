"""Branchenvergleich mit versionierten Bundesbank-Referenzdaten.

Die Werte stehen in `referenzdaten/branchen_bundesbank_v1.csv` (mit Quelle, Ausgabe, Seite,
Bezugsjahr, Branche, Größenklasse, Rechtsform, Statistik, Definition, Einheit, Prüfstatus).
Sie werden nie durch ein Sprachmodell geschätzt. Die Nutzerin wählt den Datensatz (O-7).
Der Vergleich zeigt einen neutralen Abstand und die Einschränkungen – kein Bonitätsurteil.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from typing import Optional

from .calc.engine import AnalysisResult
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
    "F2": ["Formelblatt-Nenner enthält kurzfristige Rückstellungen, Minderheitenergebnis und Dividende; die Bundesbank "
           "rechnet mit kurzfristigen Verbindlichkeiten ohne Rückstellungen.",
           "Zähler: Bundesbank zählt Wertpapiere des UV zu den liquiden Mitteln; Q&A Nr. 22c (Kurs) schließt sie aus; "
           "das Formelblatt enthält kurzfristige Finanzanlagen."],
    "F3": ["Fremdmittel der Bundesbank: Verbindlichkeiten + Rückstellungen + passive RAP, abzüglich Kasse und Bankguthaben; "
           "Kurs: bilanzanalytisches FK einschließlich Dividende/Minderheitenergebnis."],
    "F4": ["Bundesbank: Stichtagswert. Der Kurs-Hauptwert ist der Durchschnitt (O-3); verglichen wird die Stichtagsvariante."],
    "F5": ["Langfristig verfügbares Kapital der Bundesbank: Eigenmittel + Pensionsrückstellungen + langfristige "
           "Verbindlichkeiten (ohne sonstige langfristige Rückstellungen); Kurs: EK + gesamtes langfristiges FK.",
           "Anlagevermögen der Bundesbank enthält Beteiligungen einschließlich Goodwill; Kurs-AV ohne Goodwill."],
    "E1": ["Branchenfaktor aus den Umsatzaggregaten des vergleichbaren Kreises (keine Kombination von Quartilen)."],
    "E2": ["Bundesbank: Zinsaufwendungen in % der Gesamtleistung; Kurs (UKV): Umsatz als Näherung der Gesamtleistung."],
    "E3": ["Kurs-Nenner: Strukturbilanzsumme; Bundesbank: berichtigte Bilanzsumme."],
    "E4": ["Weitgehend gleiche Abgrenzung (Ergebnis vor Gewinnsteuern / Umsatz)."],
}
GENERAL_LIMITS = [
    "Bundesbank-Werte beruhen auf HGB-Einzelabschlüssen deutscher Unternehmen; das Unternehmen berichtet einen "
    "IFRS-Konzernabschluss (u. a. Leasing nach IFRS 16, Konsolidierung, Auslandsgeschäft).",
    "Gewogene Durchschnitte werden von großen Unternehmen der Gruppe geprägt.",
]

# Kurskennzahl -> Vergleichsergebnis
COMPARE_METRICS = [
    ("eigenkapitalquote_bereinigt", "F1"), ("liquiditaet_2_formelblatt", "F2"), ("liquiditaet_2_bbk_naehe", "F2"),
    ("schuldentilgungsfaehigkeit", "F3"), ("kundenziel_stichtag", "F4"), ("kundenziel_durchschnitt", "F4"),
    ("anlagedeckung", "F5"), ("umsatzveraenderung", "E1"), ("zinsaufwandsquote", "E2"),
    ("gesamtkapitalrentabilitaet", "E3"), ("umsatzrentabilitaet_vereinfacht", "E4"),
]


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


def compare(result: AnalysisResult, dataset_id: Optional[str]) -> list[Comparison]:
    datasets = load_datasets()
    ds = datasets.get(dataset_id or "")
    out = []
    for metric_id, key in COMPARE_METRICS:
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
                limits = [f"Unternehmensjahr {y} gegen Branchenjahr {ref.year} (Abstand {gap} Jahr(e))."] + limits
            if metric_id == "kundenziel_durchschnitt":
                limits = ["Kurs-Durchschnittswert gegen Bundesbank-Stichtagswert: nur eingeschränkt vergleichbar; "
                          "maßgeblich ist die Stichtagsvariante."] + limits
            if metric_id == "liquiditaet_2_formelblatt":
                limits = ["Formelblatt-F2 und Bundesbank-Definition unterscheiden sich im Nenner deutlich."] + limits
            dist = None
            if mr is not None and mr.available:
                dist = mr.value - ref.value
            out.append(Comparison(metric_id, key, y, mr, ref, dist, "eingeschränkt", limits, gap))
    return out


def distance_text(c: Comparison) -> str:
    if c.distance is None:
        return "–"
    m = METRIC_BY_ID.get(c.metric_id)
    if m is not None and m.unit == UNIT_FACTOR:
        return f"{c.distance:+.4f}".replace(".", ",") + " (Faktor)"
    return f"{c.distance * 100:+.1f}".replace(".", ",") + " PP"


def industry_hint(meta_company: Optional[str]) -> str:
    return ("Hinweis zur Wahl (O-7): Ordnen Sie das Unternehmen nach dem umsatzstärksten Segment der passenden "
            "Bundesbank-Branche zu (Q&A Nr. 18) und prüfen Sie die Wahl fachlich. Die App ordnet nicht automatisch zu.")
