"""Gesamtauswertung eines Analysefalls.

`analyze(case)` ist rein funktional und deterministisch: gleiche bestätigte Eingaben ->
gleiche Ergebnisse. Oberfläche und PDF-Bericht verwenden dasselbe `AnalysisResult`.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Optional

from ..methods import MethodProfile, get_profile
from ..models import AnalysisCase
from .inputs import Inputs
from .ratios import CORE_METRIC_IDS, METRIC_BY_ID, METRICS, Ctx, MetricResult, compute_metric
from .roi import RoiTree, build_roi
from .split import SplitResult, compute_split
from .structure import Control, StructureResult, compute_structure


@dataclass
class AnalysisResult:
    fingerprint: str
    profile: MethodProfile
    years: list[int]                      # [t−1, t] soweit vorhanden
    structures: dict[int, StructureResult] = field(default_factory=dict)
    splits: dict[int, SplitResult] = field(default_factory=dict)
    metrics: dict[str, dict[int, MetricResult]] = field(default_factory=dict)
    roi: dict[int, RoiTree] = field(default_factory=dict)
    selected: list[str] = field(default_factory=list)

    @property
    def t(self) -> Optional[int]:
        return self.years[-1] if self.years else None

    @property
    def t1(self) -> Optional[int]:
        return self.years[-2] if len(self.years) > 1 else None

    def metric(self, metric_id: str, year: int) -> Optional[MetricResult]:
        return self.metrics.get(metric_id, {}).get(year)

    def all_controls(self) -> list[Control]:
        out = []
        for y in self.years:
            if y in self.structures:
                out += self.structures[y].controls
            if y in self.splits:
                out += self.splits[y].controls
            if y in self.roi:
                out += self.roi[y].controls
        return out

    def open_reclass_count(self) -> int:
        return sum(self.splits[y].n_proposed for y in self.years if y in self.splits)

    def reserves_open(self) -> dict[int, list[str]]:
        """Nicht ermittelbare stille Reserven/Lasten je Jahr (Ergebnis dann vorläufig)."""
        return {y: self.structures[y].reserves_open for y in self.years
                if y in self.structures and self.structures[y].reserves_open}

    def goodwill_open(self) -> list[int]:
        """Jahre, in denen der Goodwill nur in einer Sammelposition enthalten ist (Ergebnis vorläufig)."""
        return [y for y in self.years if y in self.structures and self.structures[y].goodwill_open]

    def assumptions(self) -> list[str]:
        out = []
        for y in self.years:
            if y in self.structures:
                out += self.structures[y].assumptions
        return out


def case_fingerprint(case: AnalysisCase) -> str:
    """Hash über alle rechenrelevanten Eingaben (Werte, Korrekturen, Entscheidungen, Profil)."""
    payload = {
        "values": [(v.field_id, v.fiscal_year, v.value_original, v.corrected_value, v.status, v.availability, v.unit,
                    v.currency) for v in case.values],
        "rc": [asdict(r) for r in case.reclassifications],
        "hr": [asdict(h) for h in case.hidden_reserves],
        "meta": {k: m.value for k, m in case.meta.items()},
        "profile": case.method_profile_id,
        "sel": case.selected_metrics,
        "ind": case.industry_dataset,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def analyze(case: AnalysisCase) -> AnalysisResult:
    profile = get_profile(case.method_profile_id)
    inp = Inputs(case)
    t = case.latest_year()
    years = [y for y in ((t - 1, t) if t else ())]
    res = AnalysisResult(case_fingerprint(case), profile, years,
                         selected=list(case.selected_metrics or CORE_METRIC_IDS))
    for y in years:
        res.structures[y] = compute_structure(case, inp, y, profile)
        res.splits[y] = compute_split(case, inp, y, profile)
    for m in METRICS:
        res.metrics[m.metric_id] = {}
        for y in years:
            ctx = Ctx(inp, y, res.structures, res.splits, profile)
            res.metrics[m.metric_id][y] = compute_metric(m, ctx)
    for y in years:
        res.roi[y] = build_roi(inp, y, res.structures[y], res.splits[y], profile)
    res.selected = [m for m in res.selected if m in METRIC_BY_ID]
    return res
