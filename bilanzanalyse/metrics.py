"""Kennzahlen-Registry (Erweiterungspunkt).

In dieser Iteration sind KEINE Berechnungsregeln festgelegt. Jede Kennzahl ist
ein Platzhalter mit Name und Erklärungsfeld. Später beschlossene Definitionen
werden hier ergänzt, ohne die Oberfläche umzubauen:

    1. In `METRICS` beim betreffenden Eintrag `formula_text`, `required_fields`
       und `compute` setzen (compute erhält ein Dict {field_id: wert} eines Jahres).
    2. Die Oberfläche und der PDF-Export zeigen dann automatisch den Wert, die
       Formel und die verwendeten Eingangsgrößen an.

Rechenfunktionen dürfen keine Modellaufrufe enthalten und müssen deterministisch sein.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from .models import AnalysisCase

NOT_DEFINED = "Berechnungsregel noch nicht festgelegt"
EXPLANATION_PLACEHOLDER = "Erklärung folgt, sobald die Definition im Team beschlossen ist."


@dataclass(frozen=True)
class MetricDef:
    metric_id: str
    name: str
    area: str
    explanation: str = EXPLANATION_PLACEHOLDER
    formula_text: Optional[str] = None
    required_fields: tuple[str, ...] = ()
    compute: Optional[Callable[[dict[str, float]], Optional[float]]] = None
    unit: str = ""
    is_example_name: bool = False  # vorläufiger UI-Beispielname, kein verbindlicher Katalog


@dataclass
class MetricResult:
    metric: MetricDef
    year: Optional[int]
    value: Optional[float] = None
    status: str = NOT_DEFINED
    inputs: dict[str, Optional[float]] = field(default_factory=dict)


AREAS = ["Kapitalstruktur", "Liquidität", "Ertragslage", "Rentabilität"]

# Pro Bereich ein vorläufig benanntes Beispiel; weitere Plätze heißen "Kennzahl n".
METRICS: list[MetricDef] = [
    MetricDef("kapitalstruktur_beispiel", "Eigenkapitalquote", "Kapitalstruktur", is_example_name=True),
    MetricDef("kennzahl_1", "Kennzahl 1", "Kapitalstruktur"),
    MetricDef("liquiditaet_beispiel", "Liquidität 3. Grades", "Liquidität", is_example_name=True),
    MetricDef("kennzahl_2", "Kennzahl 2", "Liquidität"),
    MetricDef("ertragslage_beispiel", "EBIT-Marge", "Ertragslage", is_example_name=True),
    MetricDef("kennzahl_3", "Kennzahl 3", "Ertragslage"),
    MetricDef("rentabilitaet_beispiel", "ROI", "Rentabilität", is_example_name=True),
    MetricDef("kennzahl_4", "Kennzahl 4", "Rentabilität"),
]

# Rohpositionen, die je Bereich im Zeitvergleich gezeigt werden (keine Kennzahlenformel).
AREA_RAW_FIELDS = {
    "Kapitalstruktur": ["eigenkapital", "bilanzsumme"],
    "Liquidität": ["kurzfristige_vermoegenswerte", "kurzfristige_schulden", "operativer_cashflow"],
    "Ertragslage": ["umsatzerloese", "operatives_ergebnis"],
    "Rentabilität": ["operatives_ergebnis", "bilanzsumme"],
}


def metrics_for_area(area: str) -> list[MetricDef]:
    return [m for m in METRICS if m.area == area]


def evaluate(metric: MetricDef, case: AnalysisCase, year: Optional[int]) -> MetricResult:
    """Berechnet nur, wenn eine Regel hinterlegt ist; sonst Platzhalter ohne Zahlenwert."""
    if metric.compute is None or year is None:
        return MetricResult(metric=metric, year=year)
    inputs: dict[str, Optional[float]] = {}
    for fid in metric.required_fields:
        v = case.get(fid, year)
        inputs[fid] = v.effective_value if v else None
    if any(v is None for v in inputs.values()):
        return MetricResult(metric=metric, year=year, status="nicht berechenbar (Eingangsgröße fehlt)", inputs=inputs)
    try:
        value = metric.compute({k: float(v) for k, v in inputs.items()})  # type: ignore[arg-type]
    except ZeroDivisionError:
        return MetricResult(metric=metric, year=year, status="nicht berechenbar (Nenner null)", inputs=inputs)
    return MetricResult(metric=metric, year=year, value=value, status="berechnet", inputs=inputs)


# ROI-Baum als beschrifteter Platzhalter (Knoten ohne Werte)
ROI_TREE_DOT = """
digraph ROI {
  graph [rankdir=LR, bgcolor="transparent", fontname="Helvetica"];
  node  [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#1f3fbf", fontname="Helvetica", fontsize=11];
  edge  [color="#8a94a6"];
  roi   [label="ROI\\n(Berechnungsregel noch nicht festgelegt)", fillcolor="#eef2ff"];
  a     [label="Teilgröße A\\n(Platzhalter)"];
  b     [label="Teilgröße B\\n(Platzhalter)"];
  a1    [label="Element A1\\n(Platzhalter)"];
  a2    [label="Element A2\\n(Platzhalter)"];
  b1    [label="Element B1\\n(Platzhalter)"];
  b2    [label="Element B2\\n(Platzhalter)"];
  roi -> a; roi -> b; a -> a1; a -> a2; b -> b1; b -> b2;
}
"""
