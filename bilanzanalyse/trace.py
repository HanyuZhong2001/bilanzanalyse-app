"""Nachvollziehbarkeit: Kennzahl -> abgeleitete Größe -> Rohwert -> Beleg (nur Anzeige, keine Berechnung).

Liest die fertigen Ergebnisobjekte (`AnalysisResult`) und die Rohwerte des Falls. Gleiche Grundlage für die
Kennzahlen-Expander der Oberfläche und den PDF-Bericht.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .calc.engine import AnalysisResult
from .calc.inputs import Inputs
from .calc.ratios import METRIC_BY_ID
from .definitions import FIELD_NOTES, OPEN_POINTS, TERMS, OpenPoint, TermDef, trace_for
from .fields import FIELD_BY_ID
from .fmt import amount
from .models import AVAILABILITY_LABELS, STATUS_SHORT, AnalysisCase


@dataclass
class ComponentRow:
    sign: str
    ref: str
    label: str
    kind: str                    # Rohwert / abgeleitete Größe / Umbuchung / Hinweis
    values: dict[int, str]       # Jahr -> Anzeige (verwendeter Wert bzw. Status)
    note: str = ""


@dataclass
class TermTrace:
    term: TermDef
    values: dict[int, str]
    components: list[ComponentRow]


@dataclass
class RawRow:
    field_id: str
    field_name: str
    year: int
    label_original: str
    printed: str
    unit: str
    used: str
    status: str
    document: str
    pdf_page: str
    printed_page: str
    evidence: str
    check: str
    correction: str
    field_note: str = ""


@dataclass
class MetricTraceView:
    metric_id: str
    header: dict[str, str]
    terms: list[TermTrace]
    raw: list[RawRow]
    open_points: list[OpenPoint]
    limits: dict[int, list[str]] = field(default_factory=dict)


def _fmt_ref(inp: Inputs, fid: str, y: int) -> str:
    r = inp.get(fid, y)
    if r.value is not None:
        fdef = FIELD_BY_ID.get(fid)
        dec = 3 if fdef is not None and not fdef.is_amount else 0
        return amount(r.value, dec) + (" (unklar)" if r.unclear else "")
    label = AVAILABILITY_LABELS.get(r.availability, r.availability)
    if r.reason and r.reason.lower().startswith(label.lower()):
        return r.reason
    return label + (f" ({r.reason})" if r.reason else "")


def _term_value(res: AnalysisResult, term: TermDef, y: int) -> str:
    if term.structure_attr:
        v = getattr(res.structures[y], term.structure_attr, None)
        return "nicht berechenbar" if v is None else amount(v)
    if term.split_attr:
        v = getattr(res.splits[y], term.split_attr, None)
        return "nicht berechenbar" if v is None else amount(v)
    if term.term_id == "dividende":
        d = res.structures[y].dividend
        if d is None or d.value is None:
            return "nicht ermittelbar"
        return f"{amount(d.value)} ({d.method})"
    return ""


def _raw_fields(term_ids, seen=None) -> list[str]:
    """Alle Rohwert-Felder, die (auch indirekt) in die Größen eingehen."""
    seen = seen if seen is not None else set()
    out: list[str] = []
    for ref in term_ids:
        if ref in seen:
            continue
        seen.add(ref)
        if ref in FIELD_BY_ID:
            out.append(ref)
        elif ref in TERMS:
            out += _raw_fields([c.ref for c in TERMS[ref].components], seen)
    return out


def build_trace(case: AnalysisCase, res: AnalysisResult, metric_id: str) -> MetricTraceView:
    md = METRIC_BY_ID[metric_id]
    tr = trace_for(metric_id)
    inp = Inputs(case)
    years = res.years
    variants = {y: res.metric(metric_id, y).variant for y in years}
    header = {
        "Kennzahl": f"{md.code} {md.name}",
        "Formel": md.formula,
        "Einheit": {"quote": "Quote in % (Veränderung in Prozentpunkten)", "faktor": "Faktor (Wachstum in %)"}
        .get(md.unit, md.unit),
        "Berechnungsvariante": "; ".join(f"{y}: {v}" for y, v in variants.items() if v) or md.basis,
        "Basis": md.basis,
        "Methodenprofil": f"{res.profile.name} ({res.profile.profile_id})",
        "Formelversion": res.profile.formula_version,
        "Definitionsquelle": tr.definition_source if tr else md.source,
        "Bestätigungsstatus": tr.status if tr else "nicht hinterlegt",
    }
    terms: list[TermTrace] = []
    term_ids = list(tr.terms) if tr else []
    # abgeleitete Größen (einschließlich verschachtelter wie Dividende)
    queue = [t for t in term_ids if t in TERMS]
    shown: list[str] = []
    while queue:
        tid = queue.pop(0)
        if tid in shown:
            continue
        shown.append(tid)
        term = TERMS[tid]
        comps: list[ComponentRow] = []
        for c in term.components:
            if c.ref in FIELD_BY_ID:
                comps.append(ComponentRow(c.sign, c.ref, FIELD_BY_ID[c.ref].name, "Rohwert",
                                          {y: _fmt_ref(inp, c.ref, y) for y in years}, c.note))
            elif c.ref in TERMS:
                comps.append(ComponentRow(c.sign, c.ref, TERMS[c.ref].name, "abgeleitete Größe",
                                          {y: _term_value(res, TERMS[c.ref], y) for y in years}, c.note))
                queue.append(c.ref)  # verschachtelte Größe ebenfalls aufschlüsseln
            elif c.ref == "umbuchungen":
                vals = {}
                for y in years:
                    applied = [e for e in res.splits[y].entries if e.applied]
                    vals[y] = ("; ".join(f"{e.rc.rid} {e.rc.from_pot}->{e.to_pot} {amount(e.amount, 1)}"
                                         for e in applied) or "keine wirksame Umbuchung")
                    if res.splits[y].n_proposed:
                        vals[y] += f" · {res.splits[y].n_proposed} offen (vorgeschlagen, ohne Wirkung)"
                comps.append(ComponentRow(c.sign, c.ref, "Übernommene Umbuchungen (Register)", "Umbuchung", vals,
                                          c.note))
        terms.append(TermTrace(term, {y: _term_value(res, term, y) for y in years}, comps))
    # Rohwerte mit Beleg
    raw_ids = _raw_fields(term_ids)
    raw: list[RawRow] = []
    docs = {d.doc_id: d for d in case.documents}
    for fid in raw_ids:
        for y in years:
            v = case.get(fid, y)
            r = inp.get(fid, y)
            fdef = FIELD_BY_ID[fid]
            note = FIELD_NOTES.get(fid)
            if v is None:
                raw.append(RawRow(fid, fdef.name, y, "", "", "", "fehlt", "nicht erfasst", "", "", "", "", "", "",
                                  f"{note[0]} ({note[1]})" if note else ""))
                continue
            doc = docs.get(v.source_doc_id or "")
            raw.append(RawRow(
                fid, fdef.name, y, v.label_original or "", v.value_as_printed or "", v.unit or "",
                _fmt_ref(inp, fid, y),
                f"{STATUS_SHORT.get(v.status, v.status)} · {AVAILABILITY_LABELS.get(v.availability, v.availability)}"
                + (f" ({v.contained_in})" if v.contained_in else ""),
                (doc.filename + f" ({doc.role})") if doc else (v.source_filename or v.source or ""),
                str(v.pdf_page or ""), v.printed_page or "", v.evidence or "", v.evidence_check or "",
                (f"{amount(v.value_original, 3)} → {amount(v.corrected_value, 3)}: {v.correction_reason}"
                 if v.corrected_value is not None else ""),
                f"{note[0]} ({note[1]})" if note else ""))
    # offene Punkte und Einschränkungen
    ops: list[str] = list(tr.open_points) if tr else []
    for t in terms:
        for p in t.term.open_points:
            if p not in ops:
                ops.append(p)
    limits: dict[int, list[str]] = {}
    for y in years:
        r = res.metric(metric_id, y)
        items = []
        if not r.available:
            items.append(r.reason)
        if r.interpretation_note:
            items.append(r.interpretation_note)
        items += r.warnings
        s = res.structures[y]
        uses_structure = any(TERMS[t].structure_attr or t == "dividende" for t in shown)
        if uses_structure:
            items += [f"Annahme: {a}" for a in s.assumptions]
        if any(TERMS[t].split_attr for t in shown):
            items += res.splits[y].deviations
        limits[y] = items
    return MetricTraceView(metric_id, header, terms, raw, [OPEN_POINTS[p] for p in ops if p in OPEN_POINTS], limits)
