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
    check_instrument_pairs,
    result_to_values,
)
from .llm_providers import get_provider
from .fields import FIELD_BY_ID, SCOPE_CORE, STAGE_MAIN, STAGE_NOTES, fields_for_stage
from .models import AV_MISSING, AV_NOT_SEPARATE, MODE_AI, MODE_FRAME_ONLY, STATUS_UNCLEAR, AnalysisCase, SourceDocument
from .note_search import TOPIC_BY_FIELD, TOPICS, main_pages, rank_pages, search_hint, topic_pages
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
    store_search_hints(case, doc)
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


FOLLOW_UP_FIELDS = ("abschreibungen_netto", "zinsaufwand", "goodwill", "finverb_lang_buchwert", "finverb_lang_zeitwert",
                    "finverb_kurz_buchwert", "finverb_kurz_zeitwert", "finverm_ac_buchwert", "finverm_ac_zeitwert")
MAX_FOLLOW_UPS = 2


def _still_open(case: AnalysisCase, field_id: str, year: Optional[int]) -> bool:
    """Feld im Geschäftsjahr oder Vorjahr noch ohne Angabe (Goodwill „nicht separat“ wird im Anhang weiter gesucht)."""
    for y in ((year, year - 1) if year else ()):
        v = case.get(field_id, y)
        if v is None or v.availability == AV_MISSING or (
                field_id == "goodwill" and (v.availability == AV_NOT_SEPARATE or v.status == STATUS_UNCLEAR)):
            return True
    return not year


def store_search_hints(case: AnalysisCase, doc: PdfDocument) -> None:
    """Suchhilfen mit Seiten aus der hochgeladenen Datei – bleiben nach Export/Import erhalten."""
    for topic in TOPICS:
        ranked = main_pages(doc.pages, topic) + [p for p, _ in rank_pages(doc.pages, topic)]
        pages = list(dict.fromkeys(ranked))[:5]
        for f in topic.fields:
            case.search_hints[f] = search_hint(f, pages, doc.printed_label)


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

    # Stufe 2: je Thema ein kleiner Aufruf mit den passenden Seiten (Seiten dürfen mehrfach vorkommen),
    # danach höchstens MAX_FOLLOW_UPS Nachsuchen auf den nächstbesten Seiten.
    t0 = case.latest_year()
    case.note_pages = []
    sent: dict[str, set[int]] = {}

    def run_topic(topic, pages: list[int], ids: list[str], label: str) -> None:
        nonlocal warns
        fields = [FIELD_BY_ID[i] for i in ids]
        stage = f"{STAGE_NOTES}: {label}"
        res, info, err2 = _run_stage(doc, src, stage, pages, fields, client, cache, log)
        sent.setdefault(topic.key, set()).update(pages)
        case.note_pages = sorted({*case.note_pages, *pages})
        if res is None:
            case.messages.append(("warning", f"Anhang-Extraktion „{topic.label}“ fehlgeschlagen ({err2}). Diese Felder "
                                             "bleiben offen; bitte manuell ergänzen."))
            return
        conv2 = detect_decimal_convention(doc.pages)
        vals2, w2 = result_to_values(doc, src, res, info, pages, conv2, case.meta["unit"].value,
                                     case.meta["currency"].value)
        merge_values(case, vals2, primary=True)
        for nf in res.not_found:
            reasons[nf.field_id] = nf.reason
        warns += w2 + res.warnings

    for topic in TOPICS:
        ids = [f for f in topic.fields if _still_open(case, f, t0)]
        if topic.key == "immaterielle":   # weitere offene Bilanz-/GuV-Posten mitsuchen
            ids += [f.field_id for f in main_fields if f.scope == SCOPE_CORE and f.field_id not in ids
                    and f.field_id not in TOPIC_BY_FIELD and case.get(f.field_id, t0) is None]
            if not _still_open(case, "goodwill", t0) and len(ids) <= 1:
                continue
        pages = topic_pages(doc.pages, topic) if ids else []
        if pages:
            run_topic(topic, pages, ids, topic.label)
        elif ids:
            case.messages.append(("warning", f"Keine passenden Anhangseiten für „{topic.label}“ gefunden; Felder bleiben "
                                             "offen."))
    follow = 0
    for topic in TOPICS:
        need = [f for f in FOLLOW_UP_FIELDS if TOPIC_BY_FIELD[f].key == topic.key and _still_open(case, f, t0)]
        if topic.key == "ergebnis" and not _still_open(case, "abschreibungen_brutto", t0):
            need = [f for f in need if f != "abschreibungen_netto"]
        pages = topic_pages(doc.pages, topic, limit=4, skip=tuple(sent.get(topic.key, ()))) if need else []
        if pages and follow < MAX_FOLLOW_UPS and topic.key in sent:
            follow += 1
            run_topic(topic, pages, need, topic.label + " – Nachsuche")
    check_instrument_pairs(case)

    # Optional: Vorjahresbericht (nur Haupttabellen; ergänzt fehlende Jahre)
    if prev_doc is not None:
        psrc = next((d for d in case.documents if d.role == ROLE_PREVIOUS), None)
        psel, _ = select_pages(prev_doc.pages)
        resp, infop, errp = _run_stage(prev_doc, psrc, STAGE_MAIN, psel, main_fields, client, cache, log)
        if resp is None:
            case.messages.append(("warning", f"Vorjahresbericht nicht extrahiert: {errp}"))
        else:
            convp = detect_decimal_convention(prev_doc.pages)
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
