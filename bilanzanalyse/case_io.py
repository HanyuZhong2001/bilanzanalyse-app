"""Versionierter JSON-Export/-Import eines Analysefalls (ohne Schlüssel, ohne PDF-Inhalt).

Schema „bilanzanalyse-fall/1“. Enthält Rohwerte mit Belegen und Prüfstatus, Korrekturen, Umbuchungsregister,
stille Reserven, Branchenwahl, Kennzahlenauswahl, Bewertungen und den Freigabestatus (Übergabe an die prüfende
Person nach dem Vier-Augen-Prinzip). Ergebnisse werden beim
Import neu berechnet (nicht aus der Datei übernommen).
"""
from __future__ import annotations

import json
from dataclasses import asdict, fields
from datetime import datetime

from .models import (
    MODE_IMPORT,
    MODE_LABELS,
    AnalysisCase,
    ExtractedValue,
    HiddenReserve,
    MetaField,
    Reclassification,
    SourceDocument,
    Workflow,
    empty_meta,
)

SCHEMA = "bilanzanalyse-fall/1"
FORBIDDEN_KEYS = ("api_key", "anthropic_api_key", "token", "secret")


def _pick(cls, data: dict):
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


def export_case(case: AnalysisCase) -> bytes:
    d = {
        "schema": SCHEMA,
        "exportiert_am": datetime.now().isoformat(timespec="seconds"),
        "hinweis": "Analysevorschlag zur fachlichen Prüfung; enthält keine API-Schlüssel und keinen PDF-Inhalt.",
        "fall": {
            "case_id": case.case_id, "filename": case.filename, "doc_hash": case.doc_hash, "mode": case.mode,
            "origin_mode": case.origin_mode or case.mode,
            "created_at": case.created_at, "page_count": case.page_count,
            "meta": {k: asdict(m) for k, m in case.meta.items()},
            "documents": [asdict(x) for x in case.documents],
            "selected_pages": case.selected_pages, "note_pages": case.note_pages,
            "values": [asdict(v) for v in case.values],
            "reclassifications": [asdict(r) for r in case.reclassifications],
            "hidden_reserves": [asdict(h) for h in case.hidden_reserves],
            "method_profile_id": case.method_profile_id, "industry_dataset": case.industry_dataset,
            "selected_metrics": case.selected_metrics, "qualitative": case.qualitative,
            "prep_notes": case.prep_notes, "change_log": case.change_log, "extraction_log": case.extraction_log,
            "model_used": case.model_used, "demo_info": case.demo_info,
            "search_hints": case.search_hints, "import_mapping": case.import_mapping,
            "page_selection_info": case.page_selection_info, "extraction_runs": case.extraction_runs,
            "industry_confirmed": case.industry_confirmed, "workflow": asdict(case.workflow),
        },
    }
    return json.dumps(d, ensure_ascii=False, indent=1, default=str).encode("utf-8")


class ImportProblem(Exception):
    pass


def import_case(data: bytes) -> AnalysisCase:
    try:
        d = json.loads(data.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ImportProblem("Die Datei ist kein lesbares JSON. Bitte den Analysefall in der App erneut exportieren "
                            "(Seite „PDF-Bericht“, „Analysefall als JSON“).") from exc
    if not isinstance(d, dict) or d.get("schema") != SCHEMA:
        version = str(d.get("schema", "")) if isinstance(d, dict) else ""
        if version.startswith("bilanzanalyse-fall"):
            raise ImportProblem("Dieser Analysefall stammt aus einer anderen App-Version und kann hier nicht geladen werden. "
                                "Bitte mit derselben App-Version exportieren und erneut laden.")
        raise ImportProblem("Diese JSON-Datei ist kein von der App exportierter Analysefall. Rohdaten-JSON (Positionen mit "
                            "Jahren und Beträgen) laden Sie über dasselbe Upload-Feld; die App führt Sie dann zur Zuordnung.")
    raw = json.dumps(d).lower()
    if any(f'"{k}"' in raw for k in FORBIDDEN_KEYS):
        raise ImportProblem("Die Datei enthält ein Schlüssel-/Token-Feld und wird nicht importiert.")
    f = d.get("fall") or {}
    meta = empty_meta()
    for k, m in (f.get("meta") or {}).items():
        if k in meta:
            meta[k] = _pick(MetaField, m)
    case = AnalysisCase(case_id=str(f.get("case_id", "import")), doc_hash=f.get("doc_hash"),
                        filename=str(f.get("filename", "(Import)")), mode=MODE_IMPORT, meta=meta,
                        page_count=int(f.get("page_count") or 0))
    case.documents = [_pick(SourceDocument, x) for x in f.get("documents", [])]
    case.selected_pages = list(f.get("selected_pages", []))
    case.note_pages = list(f.get("note_pages", []))
    case.values = [_pick(ExtractedValue, x) for x in f.get("values", [])]
    case.reclassifications = [_pick(Reclassification, x) for x in f.get("reclassifications", [])]
    case.hidden_reserves = [_pick(HiddenReserve, x) for x in f.get("hidden_reserves", [])]
    case.method_profile_id = f.get("method_profile_id", case.method_profile_id)
    case.industry_dataset = f.get("industry_dataset")
    case.selected_metrics = list(f.get("selected_metrics", []))
    case.qualitative = dict(f.get("qualitative", {}))
    case.prep_notes = f.get("prep_notes", "")
    case.change_log = list(f.get("change_log", []))
    case.extraction_log = list(f.get("extraction_log", []))
    case.model_used = f.get("model_used")
    case.search_hints = dict(f.get("search_hints") or {})
    case.import_mapping = dict(f.get("import_mapping") or {})
    case.page_selection_info = list(f.get("page_selection_info") or [])
    case.extraction_runs = int(f.get("extraction_runs") or 0)
    case.demo_info = dict(f.get("demo_info", {}))
    case.industry_confirmed = bool(f.get("industry_confirmed", False))
    if isinstance(f.get("workflow"), dict):
        case.workflow = _pick(Workflow, f["workflow"])
    case.origin_mode = str(f.get("origin_mode") or f.get("mode") or "")
    case.messages.append(("info", f"Analysefall aus JSON geladen (ursprüngliche Quelle: "
                                  f"{MODE_LABELS.get(case.origin_mode, case.origin_mode or 'unbekannt')}). Ergebnisse "
                                  "wurden neu berechnet."))
    from .workflow import validate_import

    for text in validate_import(case):
        case.messages.append(("warning", text))
    return case
