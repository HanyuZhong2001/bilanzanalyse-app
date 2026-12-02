"""Ablaufsteuerung: PDF lesen -> Berichtsrahmen -> Seitenauswahl -> (optional) KI-Extraktion."""
from __future__ import annotations

import uuid
from typing import Optional

from . import config
from .extraction import ExtractionError, apply_result, build_user_content, call_model
from .models import MODE_AI, MODE_FRAME_ONLY, AnalysisCase
from .numbers import detect_decimal_convention
from .pdf_reader import PdfDocument, read_pdf
from .report_frame import detect_frame, is_supported, select_pages


def new_case_from_pdf(data: bytes, filename: str) -> tuple[AnalysisCase, PdfDocument]:
    """Liest das gesamte PDF und erkennt den Berichtsrahmen. Kein API-Aufruf."""
    doc = read_pdf(data, filename)  # wirft PdfProblem
    selected, info = select_pages(doc.pages)
    meta = detect_frame(doc.pages, selected)
    case = AnalysisCase(
        case_id=uuid.uuid4().hex[:12],
        doc_hash=doc.doc_hash,
        filename=filename,
        mode=MODE_FRAME_ONLY,
        page_count=doc.page_count,
        printed_page_offset=doc.printed_offset,
        meta=meta,
        selected_pages=selected,
        page_selection_info=info,
    )
    case.messages.append(("info", f"{doc.page_count} PDF-Seiten gelesen ({doc.text_pages} mit Text). "
                                  f"Alle Seiten wurden per Textsuche bewertet; {len(selected)} Seiten ausgewählt."))
    return case, doc


def can_extract(case: AnalysisCase) -> tuple[bool, Optional[str]]:
    ok, msg = is_supported(case.meta)
    if not ok:
        return False, msg
    if not case.selected_pages:
        return False, ("Es wurden keine Seiten mit Konzernbilanz, Konzern-GuV oder Konzernkapitalflussrechnung "
                       "gefunden. Eine Wertextraktion ist daher nicht möglich.")
    return True, None


def run_ai_extraction(case: AnalysisCase, doc: PdfDocument, client=None) -> bool:
    """Genau ein KI-Aufruf für den Analysefall. Gibt True bei Erfolg zurück.

    Wird nur durch eine ausdrückliche Nutzeraktion ausgelöst (Schaltfläche), nie durch Reruns.
    """
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("error", msg))
        return False
    if client is None and not config.api_key():
        case.messages.append(("error", "KI-Extraktion nicht möglich: ANTHROPIC_API_KEY ist nicht konfiguriert."))
        return False
    content = build_user_content(doc, case.selected_pages)
    convention = detect_decimal_convention([doc.page_text(p) for p in case.selected_pages])
    case.extraction_runs += 1
    try:
        result, info = call_model(content, client=client)
    except ExtractionError as exc:
        case.messages.append(("error", f"KI-Extraktion fehlgeschlagen: {exc}"))
        return False
    apply_result(case, doc, result, info, case.selected_pages, convention)
    case.mode = MODE_AI
    case.model_used = info.get("model")
    case.usage = info
    case.messages.append(("success", f"KI-Extraktion abgeschlossen ({info.get('model')}, "
                                     f"Zahlenformat '{convention}', {len(case.selected_pages)} Seiten übertragen)."))
    return True
