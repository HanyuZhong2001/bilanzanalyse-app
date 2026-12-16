"""Ablaufsteuerung: PDF lesen -> Berichtsrahmen -> Seitenauswahl -> (optional) mehrstufige KI-Extraktion.

Die Extraktion wird nur durch eine ausdrückliche Nutzeraktion ausgelöst. Ein Fehlschlag wird gemeldet und
nie durch Beispieldaten ersetzt.
"""
from __future__ import annotations

import uuid
from typing import Optional

from . import config
from .calc.inputs import Inputs
from .calc.split import propose_standard_reclasses
from .extraction import (
    ExtractionError,
    ExtractionOut,
    StageRun,
    apply_meta,
    build_user_content,
    cache_key,
    call_model,
    fill_missing,
    merge_values,
    result_to_values,
    select_note_pages,
)
from .llm_providers import get_provider
from .fields import STAGE_MAIN, STAGE_NOTES, fields_for_stage
from .models import AV_MISSING, MODE_AI, MODE_FRAME_ONLY, AnalysisCase, SourceDocument
from .numbers import detect_decimal_convention
from .pdf_reader import PdfDocument, read_pdf
from .report_frame import detect_frame, is_supported, select_pages

ROLE_CURRENT = "aktueller Bericht"
ROLE_PREVIOUS = "Vorjahresbericht"


def new_case_from_pdf(data: bytes, filename: str) -> tuple[AnalysisCase, PdfDocument]:
    """Liest das gesamte PDF und erkennt den Berichtsrahmen. Kein API-Aufruf."""
    doc = read_pdf(data, filename)  # wirft PdfProblem
    selected, info = select_pages(doc.pages)
    meta = detect_frame(doc.pages, selected)
    case = AnalysisCase(
        case_id=uuid.uuid4().hex[:12], doc_hash=doc.doc_hash, filename=filename, mode=MODE_FRAME_ONLY,
        page_count=doc.page_count, printed_page_offset=doc.printed_offset, meta=meta, selected_pages=selected,
        page_selection_info=info,
    )
    case.documents.append(SourceDocument("D1", filename, doc.doc_hash, ROLE_CURRENT, doc.page_count))
    case.messages.append(("info", f"{doc.page_count} PDF-Seiten gelesen ({doc.text_pages} mit Text). "
                                  f"Alle Seiten wurden per Textsuche bewertet; {len(selected)} Seiten mit "
                                  "Haupttabellen ausgewählt."))
    return case, doc


def add_previous_report(case: AnalysisCase, data: bytes, filename: str) -> tuple[Optional[PdfDocument], str]:
    """Optionaler Vorjahresbericht (für t−2-Bestände, z. B. F4-Durchschnitt des Vorjahres)."""
    doc = read_pdf(data, filename)
    if doc.doc_hash == case.doc_hash:
        return None, "Der Vorjahresbericht ist dieselbe Datei wie der aktuelle Bericht."
    selected, _ = select_pages(doc.pages)
    meta = detect_frame(doc.pages, selected)
    ok, msg = is_supported(meta)
    if not ok:
        return None, f"Vorjahresbericht nicht verwendbar: {msg}"
    fy = meta["fiscal_year"].value
    case.documents = [d for d in case.documents if d.role != ROLE_PREVIOUS]
    case.documents.append(SourceDocument("D2", filename, doc.doc_hash, ROLE_PREVIOUS, doc.page_count,
                                         int(fy) if fy and fy.isdigit() else None))
    return doc, (f"Vorjahresbericht {filename} gelesen ({doc.page_count} Seiten, erkanntes Geschäftsjahr "
                 f"{fy or 'unbekannt'}). Er ergänzt nur Jahre ohne Wert im aktuellen Bericht.")


def can_extract(case: AnalysisCase) -> tuple[bool, Optional[str]]:
    ok, msg = is_supported(case.meta)
    if not ok:
        return False, msg
    if not case.selected_pages:
        return False, ("Es wurden keine Seiten mit Konzernbilanz, Konzern-GuV oder Konzernkapitalflussrechnung "
                       "gefunden. Eine Wertextraktion ist daher nicht möglich.")
    return True, None


def _run_stage(doc: PdfDocument, src: SourceDocument, stage: str, pages: list[int], fields, client, cache: dict,
               log: list[dict]) -> tuple[Optional[ExtractionOut], dict, Optional[str]]:
    try:
        provider = get_provider(client)
    except ExtractionError as exc:
        return None, {}, str(exc)
    key = cache_key(doc.doc_hash, stage, pages, [f.field_id for f in fields], provider.identity())
    run = StageRun(stage, src.role, pages, [f.field_id for f in fields], key[:16])
    if key in cache:
        result_json, info = cache[key]
        run.cached, run.info = True, dict(info)
        log.append(run.__dict__)
        return ExtractionOut.model_validate_json(result_json), dict(info), None
    content, chars = build_user_content(doc, pages, fields, stage)
    run.chars = chars
    try:
        result, info = call_model(content, provider=provider)
    except ExtractionError as exc:
        run.error = str(exc)
        log.append(run.__dict__)
        return None, {}, str(exc)
    cache[key] = (result.model_dump_json(), info)
    run.info = info
    log.append(run.__dict__)
    return result, info, None


def run_ai_extraction(case: AnalysisCase, doc: PdfDocument, client=None, cache: Optional[dict] = None,
                      prev_doc: Optional[PdfDocument] = None) -> bool:
    """Mehrstufige Extraktion; gibt True zurück, wenn mindestens die Haupttabellen erfolgreich waren."""
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("error", msg))
        return False
    problem = config.config_problem() if client is None else None
    if problem:
        case.messages.append(("error", f"KI-Extraktion nicht möglich. {problem} Es werden keine Beispieldaten "
                                       "eingesetzt."))
        return False
    cache = cache if cache is not None else {}
    src = next((d for d in case.documents if d.role == ROLE_CURRENT), None) or SourceDocument(
        "D1", case.filename, case.doc_hash, ROLE_CURRENT, case.page_count)
    convention = detect_decimal_convention([doc.page_text(p) for p in case.selected_pages])
    case.extraction_runs += 1
    log: list[dict] = []
    case.values = []

    # Stufe 1: Haupttabellen
    main_fields = fields_for_stage(STAGE_MAIN)
    res1, info1, err = _run_stage(doc, src, STAGE_MAIN, case.selected_pages, main_fields, client, cache, log)
    if res1 is None:
        case.extraction_log += log
        case.messages.append(("error", f"KI-Extraktion (Haupttabellen) fehlgeschlagen: {err}"))
        return False
    apply_meta(case, res1, info1)
    vals, warns = result_to_values(doc, src, res1, info1, case.selected_pages, convention,
                                   case.meta["unit"].value, case.meta["currency"].value)
    merge_values(case, vals, primary=True)
    reasons = {nf.field_id: nf.reason for nf in res1.not_found}

    # Stufe 2: gezielte Anhangseiten (Anhangfelder + offene Hauptfelder)
    open_main = [f for f in main_fields if not any(v.field_id == f.field_id and v.availability != AV_MISSING
                                                   for v in case.values)]
    note_fields = fields_for_stage(STAGE_NOTES) + open_main
    note_pages, _scores = select_note_pages(doc, note_fields, exclude=case.selected_pages)
    case.note_pages = note_pages
    if note_pages:
        res2, info2, err2 = _run_stage(doc, src, STAGE_NOTES, note_pages, note_fields, client, cache, log)
        if res2 is None:
            case.messages.append(("warning", f"Anhang-Extraktion fehlgeschlagen ({err2}). Anhangfelder bleiben offen; "
                                             "bitte manuell ergänzen."))
        else:
            conv2 = detect_decimal_convention([doc.page_text(p) for p in note_pages])
            vals2, w2 = result_to_values(doc, src, res2, info2, note_pages, conv2, case.meta["unit"].value,
                                         case.meta["currency"].value)
            merge_values(case, vals2, primary=True)
            warns += w2
            for nf in res2.not_found:
                reasons.setdefault(nf.field_id, nf.reason)
            warns += res2.warnings
    else:
        case.messages.append(("warning", "Keine passenden Anhangseiten gefunden; Anhangfelder bleiben offen."))

    # Optional: Vorjahresbericht (nur Haupttabellen; ergänzt fehlende Jahre)
    if prev_doc is not None:
        psrc = next((d for d in case.documents if d.role == ROLE_PREVIOUS), None)
        psel, _ = select_pages(prev_doc.pages)
        resp, infop, errp = _run_stage(prev_doc, psrc, STAGE_MAIN, psel, main_fields, client, cache, log)
        if resp is None:
            case.messages.append(("warning", f"Vorjahresbericht nicht extrahiert: {errp}"))
        else:
            convp = detect_decimal_convention([prev_doc.page_text(p) for p in psel])
            valsp, _ = result_to_values(prev_doc, psrc, resp, infop, psel, convp, case.meta["unit"].value,
                                        case.meta["currency"].value)
            for m in merge_values(case, valsp, primary=False):
                case.messages.append(("warning", m))

    t = case.latest_year()
    fill_missing(case, [y for y in (t, t - 1) if y] if t else [], reasons, f"KI ({info1.get('model')})")
    case.extraction_log += log
    case.mode = MODE_AI
    case.model_used = info1.get("model")
    tokens_in = sum((r.get("info") or {}).get("input_tokens") or 0 for r in log if not r.get("cached"))
    tokens_out = sum((r.get("info") or {}).get("output_tokens") or 0 for r in log if not r.get("cached"))
    case.usage = {**info1, "input_tokens": tokens_in, "output_tokens": tokens_out,
                  "calls": sum(1 for r in log if not r.get("cached") and not r.get("error")),
                  "cached_calls": sum(1 for r in log if r.get("cached"))}
    for w in warns:
        case.messages.append(("info", f"Hinweis der Extraktion: {w}"))
    if t:
        case.reclassifications = []
        n = propose_standard_reclasses(case, Inputs(case), [y for y in (t - 1, t)], origin="Standardregel")
        if n:
            case.messages.append(("info", f"{n} Umbuchungsvorschläge nach den Standardregeln erzeugt (Status "
                                          "„vorgeschlagen“). Bitte in der Erfolgsspaltung entscheiden."))
    case.messages.append(("success", f"KI-Extraktion abgeschlossen ({info1.get('model')}; Haupttabellen "
                                     f"{len(case.selected_pages)} Seiten, Anhang {len(case.note_pages)} Seiten; "
                                     f"{case.usage['calls']} API-Aufruf(e), {case.usage['cached_calls']} aus dem Cache)."))
    return True
