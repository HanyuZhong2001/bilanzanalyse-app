"""Ablaufsteuerung: PDF lesen -> Berichtsrahmen -> Seitenauswahl -> (optional) mehrstufige KI-Extraktion.

Die Extraktion wird nur durch eine ausdrückliche Nutzeraktion ausgelöst und läuft in kleinen Batches
(`batching.py`). Ein Fehlschlag wird gemeldet und nie durch Beispieldaten ersetzt; erfolgreiche Batches bleiben
erhalten und werden beim Fortsetzen aus dem Cache übernommen.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from typing import Callable, Optional

from . import config
from .batching import Batch, answer_budget, plan_main, plan_notes, split_fields, split_pages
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
from .fields import FIELD_BY_ID, STAGE_MAIN, STAGE_NOTES, fields_for_stage
from .llm_providers import (
    K_AUTH,
    K_CONFIG,
    K_CONNECTION,
    K_CONTEXT,
    K_LENGTH,
    K_MODEL,
    K_PARAM,
    K_RATELIMIT,
    K_TIMEOUT,
    KIND_LABELS,
    get_provider,
)
from .models import (
    AV_MISSING,
    AV_VALUE,
    CHECK_FOUND,
    CHECK_NONE,
    CHECK_NOT_FOUND,
    CHECK_PARTIAL,
    CHECK_ROW,
    MODE_AI,
    MODE_FRAME_ONLY,
    STATUS_MANUAL,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    SourceDocument,
)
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




# --------------------------------------------------------------------------
# Batch-Ausführung
# --------------------------------------------------------------------------
SAFE_INFO_KEYS = ("provider", "base_url", "model", "max_tokens", "extra_params", "input_tokens", "output_tokens",
                  "reasoning_tokens", "finish_reason", "http_status", "duration_s", "read_timeout_s", "content_chars",
                  "reasoning_chars", "final_answer_empty", "format_repair", "format_repair_reason", "first_error",
                  "service_message", "dropped_entries", "prompt_version", "schema_version", "format_version")
# Fehlerarten, bei denen weitere Batches sinnlos wären (gleiche Ursache für alle)
MAX_FOLLOWUP_PAGES = 6  # Seitenzahl der Nachsuche für offene Hauptfelder
ABORT_KINDS = (K_CONFIG, K_AUTH, K_MODEL, K_PARAM, K_RATELIMIT, K_CONNECTION)
_CHECK_RANK = {CHECK_ROW: 4, CHECK_FOUND: 3, CHECK_PARTIAL: 2, CHECK_NONE: 1, CHECK_NOT_FOUND: 0}


def _safe(info: dict) -> dict:
    return {k: info[k] for k in SAFE_INFO_KEYS if k in info and info[k] is not None}


@dataclass
class BatchOutcome:
    batch: Batch
    result: Optional[ExtractionOut] = None
    info: dict = dc_field(default_factory=dict)
    error: Optional[str] = None
    kind: str = ""


class _BatchRunner:
    """Führt Batches aus: Cache zuerst, kleine Budgets, begrenztes Teilen bei Abschneiden/Kontextüberschreitung."""

    def __init__(self, provider, cache: dict, log: list[dict], progress: Optional[Callable[[dict], None]],
                 prior_failures: dict[str, str]):
        self.provider = provider
        self.ident = provider.identity()
        self.cache = cache
        self.log = log
        self.progress = progress
        self.prior_failures = prior_failures
        self.reserve = provider.reasoning_reserve() if hasattr(provider, "reasoning_reserve") else 0
        self.cap = getattr(provider, "max_tokens", 16000) or 16000
        self.abort: Optional[tuple[str, str]] = None
        self.t0 = time.monotonic()
        self.done = 0
        self.total = 0
        self.values_found = 0

    def _emit(self, **kw) -> None:
        if self.progress:
            try:
                self.progress({"elapsed_s": round(time.monotonic() - self.t0, 1), "done": self.done,
                               "total": self.total, "values_found": self.values_found, **kw})
            except Exception:  # Anzeige darf die Extraktion nie abbrechen
                pass

    def run(self, doc: PdfDocument, batch: Batch) -> list[BatchOutcome]:
        if self.abort:
            run = StageRun(batch.stage, batch.doc_role, batch.pages, batch.field_ids, "", batch_id=batch.batch_id,
                           group=batch.group, status="übersprungen", kind=self.abort[0],
                           error=f"Nicht gesendet: vorheriger Fehler ({self.abort[0]}).", oversize=batch.oversize)
            self.log.append(run.__dict__)
            self.done += 1
            return [BatchOutcome(batch, error=run.error, kind="übersprungen")]
        fields = [FIELD_BY_ID[f] for f in batch.field_ids]
        key = cache_key(doc.doc_hash, batch.stage, batch.pages, batch.field_ids, self.ident)
        run = StageRun(batch.stage, batch.doc_role, batch.pages, batch.field_ids, key[:16], batch_id=batch.batch_id,
                       group=batch.group, chars=batch.chars, oversize=batch.oversize)
        if key in self.cache:
            result_json, info = self.cache[key]
            result = ExtractionOut.model_validate_json(result_json)
            run.cached, run.info, run.status = True, _safe(info), "cache"
            run.n_items = len(result.items)
            self.log.append(run.__dict__)
            self.done += 1
            self.values_found += sum(1 for it in result.items if it.availability == "wert")
            self._emit(event="batch_done", batch_id=batch.batch_id, group=batch.group, status="cache")
            return [BatchOutcome(batch, result, dict(info))]
        # vorheriger Lauf brach diesen Batch per Zeitüberschreitung ab -> beim Fortsetzen verkleinert senden
        if self.prior_failures.get(batch.batch_id) in (K_TIMEOUT, K_LENGTH):
            subs = split_fields(batch)
            if subs:
                run.status, run.kind = "aufgeteilt", self.prior_failures[batch.batch_id]
                run.error = (f"Im vorherigen Lauf: {self.prior_failures[batch.batch_id]}. Beim Fortsetzen in "
                             f"{len(subs)} kleinere Batches geteilt.")
                self.log.append(run.__dict__)
                self.total += len(subs) - 1
                return [o for sb in subs for o in self.run(doc, sb)]
        content, chars = build_user_content(doc, batch.pages, fields, batch.stage, batch.group)
        run.chars = chars
        budget = answer_budget(len(fields), self.reserve, self.cap)
        run.max_tokens = budget
        self._emit(event="batch_start", batch_id=batch.batch_id, group=batch.group, pages=batch.pages,
                   n_fields=len(fields), chars=chars, max_tokens=budget)
        meta = {"batch_id": batch.batch_id, "pages": batch.pages, "chars": chars, "n_fields": len(fields)}
        try:
            result, info = call_model(content, provider=self.provider, max_tokens=budget, meta=meta)
        except ExtractionError as exc:
            kind = getattr(exc, "kind", "fehler")
            run.info, run.kind = _safe(getattr(exc, "meta", {}) or {}), kind
            subs: list[Batch] = []
            if kind == K_LENGTH:
                subs = split_fields(batch)
            elif kind == K_CONTEXT:
                subs = split_pages(batch, lambda p: len(doc.page_text(p))) or split_fields(batch)
            if subs:
                run.status, run.error = "aufgeteilt", f"{exc} → in {len(subs)} kleinere Batches geteilt."
                self.log.append(run.__dict__)
                self.total += len(subs) - 1
                self._emit(event="batch_split", batch_id=batch.batch_id, group=batch.group, status="aufgeteilt",
                           kind=kind)
                return [o for sb in subs for o in self.run(doc, sb)]
            run.status, run.error = "fehler", str(exc)
            self.log.append(run.__dict__)
            self.done += 1
            if kind in ABORT_KINDS:
                self.abort = (kind, str(exc))
            self._emit(event="batch_done", batch_id=batch.batch_id, group=batch.group, status="fehler", kind=kind,
                       error=str(exc))
            return [BatchOutcome(batch, error=str(exc), kind=kind)]
        # nur angefragte Felder übernehmen
        allowed = set(batch.field_ids)
        dropped = [it.field_id for it in result.items if it.field_id not in allowed]
        result = result.model_copy(update={
            "items": [it for it in result.items if it.field_id in allowed],
            "not_found": [nf for nf in result.not_found if nf.field_id in allowed],
            "warnings": result.warnings + ([f"Batch {batch.batch_id}: {len(dropped)} Einträge zu nicht angefragten "
                                            "Feldern verworfen."] if dropped else [])
            + ([f"Batch {batch.batch_id}: Einträge mit unbekannter Feld-ID verworfen: "
                + ", ".join(info["dropped_entries"])] if info.get("dropped_entries") else [])})
        self.cache[key] = (result.model_dump_json(), info)
        run.info, run.status, run.n_items = _safe(info), "ok", len(result.items)
        self.log.append(run.__dict__)
        self.done += 1
        self.values_found += sum(1 for it in result.items if it.availability == "wert")
        self._emit(event="batch_done", batch_id=batch.batch_id, group=batch.group, status="ok",
                   duration_s=info.get("duration_s"))
        return [BatchOutcome(batch, result, info)]


def _with_batch(values: list[ExtractedValue], batch_id: str) -> list[ExtractedValue]:
    for v in values:
        v.source = (v.source[:-1] + f", Batch {batch_id})") if v.source.endswith(")") else f"{v.source} (Batch {batch_id})"
    return values


def combine_batch_values(values: list[ExtractedValue]) -> tuple[list[ExtractedValue], list[str]]:
    """Zusammenführung über (Dokument, Feld-ID, Geschäftsjahr). Widersprüche bleiben sichtbar (Status unklar)."""
    out: dict[tuple, ExtractedValue] = {}
    order: list[tuple] = []
    msgs: list[str] = []
    for v in values:
        k = (v.source_doc_id, v.field_id, v.fiscal_year)
        cur = out.get(k)
        if cur is None:
            out[k] = v
            order.append(k)
            continue
        if cur.availability == AV_VALUE and v.availability == AV_VALUE:
            same_unit = (cur.unit or "") == (v.unit or "")
            same = (cur.value_original is not None and v.value_original is not None and same_unit
                    and abs(cur.value_original - v.value_original) <= 0.5)
            if same:
                if _CHECK_RANK.get(v.evidence_check, 0) > _CHECK_RANK.get(cur.evidence_check, 0):
                    v.note = (v.note + f" Übereinstimmend auch: {cur.source}.").strip()
                    out[k] = v
                continue
            keep, other = (v, cur) if _CHECK_RANK.get(v.evidence_check, 0) > _CHECK_RANK.get(cur.evidence_check, 0) \
                else (cur, v)
            hint = (f"Widersprüchliche Angaben: {keep.value_as_printed} {keep.unit or ''} (PDF-S. {keep.pdf_page}, "
                    f"{keep.source}) gegenüber {other.value_as_printed} {other.unit or ''} (PDF-S. {other.pdf_page}, "
                    f"{other.source}). Bitte prüfen.")
            keep.status = STATUS_UNCLEAR
            keep.note = (keep.note + " " + hint).strip()
            out[k] = keep
            msgs.append(f"{keep.field_name} {keep.fiscal_year}: {hint}")
        elif v.availability == AV_VALUE and cur.availability != AV_VALUE:
            v.note = (v.note + f" Anderer Batch meldete „{cur.availability}“ ({cur.source}).").strip()
            out[k] = v
        elif cur.availability == AV_VALUE:
            cur.note = (cur.note + f" Anderer Batch meldete „{v.availability}“ ({v.source}).").strip()
    return [out[k] for k in order], msgs


def _values_from(outcomes: list[BatchOutcome], doc: PdfDocument, src: SourceDocument, case: AnalysisCase,
                 reasons: dict[str, str]) -> tuple[list[ExtractedValue], list[str]]:
    vals: list[ExtractedValue] = []
    warns: list[str] = []
    for o in outcomes:
        if o.result is None:
            continue
        conv = detect_decimal_convention([doc.page_text(p) for p in o.batch.pages])
        v, w = result_to_values(doc, src, o.result, o.info, o.batch.pages, conv, case.meta["unit"].value,
                                case.meta["currency"].value)
        vals += _with_batch(v, o.batch.batch_id)
        warns += w + list(o.result.warnings)
        for nf in o.result.not_found:
            reasons.setdefault(nf.field_id, nf.reason)
    return vals, warns


def _failed_fields(outcomes: list[BatchOutcome]) -> dict[str, str]:
    """Feld -> Fehlerbeschreibung für Felder, deren Batch fehlschlug."""
    out: dict[str, str] = {}
    for o in outcomes:
        if o.result is None:
            for f in o.batch.field_ids:
                out.setdefault(f, f"Batch {o.batch.batch_id} ({KIND_LABELS.get(o.kind, o.kind)})")
    return out


def run_ai_extraction(case: AnalysisCase, doc: PdfDocument, client=None, cache: Optional[dict] = None,
                      prev_doc: Optional[PdfDocument] = None,
                      progress: Optional[Callable[[dict], None]] = None) -> bool:
    """Batchweise Extraktion; True, wenn mindestens ein Haupttabellen-Batch erfolgreich war.

    Erfolgreiche Batches liegen im Cache und werden beim erneuten Aufruf (Fortsetzen) nicht erneut gesendet.
    Fehlgeschlagene Batches löschen keine erfolgreichen Werte; Felder gelten erst nach Bearbeitung aller
    relevanten Batches als nicht gefunden. Manuelle Korrekturen bleiben erhalten.
    """
    ok, msg = can_extract(case)
    if not ok:
        case.messages.append(("error", msg))
        return False
    problem = config.config_problem() if client is None else None
    if problem:
        case.messages.append(("error", f"KI-Extraktion nicht möglich. {problem} Es werden keine Beispieldaten "
                                       "eingesetzt."))
        return False
    try:
        provider = get_provider(client)
    except ExtractionError as exc:
        case.messages.append(("error", f"KI-Extraktion nicht möglich: {exc}"))
        return False
    cache = cache if cache is not None else {}
    src = next((d for d in case.documents if d.role == ROLE_CURRENT), None) or SourceDocument(
        "D1", case.filename, case.doc_hash, ROLE_CURRENT, case.page_count)
    prior = {b: k for b, k in (case.extraction_state.get("failed") or {}).items()}
    case.extraction_runs += 1
    log: list[dict] = []
    runner = _BatchRunner(provider, cache, log, progress, prior)
    max_fields = config.saia_batch_fields()
    max_chars = config.saia_batch_chars()
    chars_of = lambda p: len(doc.page_text(p))  # noqa: E731

    # Stufe 1: Haupttabellen in Batches
    main_fields = fields_for_stage(STAGE_MAIN)
    main_batches = plan_main(case.selected_pages, case.page_selection_info, main_fields, chars_of, max_fields,
                             max_chars, src.role)
    runner.total = len(main_batches)
    runner._emit(event="plan", stage=STAGE_MAIN, n_batches=len(main_batches))
    main_out: list[BatchOutcome] = []
    for b in main_batches:
        main_out += runner.run(doc, b)
    ok_main = [o for o in main_out if o.result is not None]
    if not ok_main:
        case.extraction_log += log
        first = next((o for o in main_out if o.error), None)
        case.extraction_state = _state("fehlgeschlagen", main_out, [], runner)
        case.messages.append(("error", "KI-Extraktion (Haupttabellen) fehlgeschlagen: "
                                       + (first.error if first else "kein Batch erfolgreich")
                                       + " Bisherige Werte bleiben unverändert; es werden keine Beispieldaten eingesetzt."))
        return False

    old_values = case.values
    case.values = []
    apply_meta(case, ok_main[0].result, ok_main[0].info)
    reasons: dict[str, str] = {}
    vals, warns = _values_from(main_out, doc, src, case, reasons)
    merged, conflict_msgs = combine_batch_values(vals)
    merge_values(case, merged, primary=True)

    # Stufe 2a: gezielte Anhangseiten für Anhangfelder (Planung unabhängig vom Ergebnis der Stufe 1 -> stabil beim
    # Fortsetzen); 2b: Nachsuche für in Stufe 1 offen gebliebene Hauptfelder auf eigenen Seiten
    failed_main = _failed_fields(main_out)
    open_main = [f for f in main_fields if f.field_id not in failed_main and not any(
        v.field_id == f.field_id and v.availability != AV_MISSING for v in case.values)]
    note_pages, scores = select_note_pages(doc, fields_for_stage(STAGE_NOTES), exclude=case.selected_pages)
    note_batches = plan_notes(note_pages, scores, fields_for_stage(STAGE_NOTES), chars_of, max_fields, max_chars,
                              src.role)
    extra_pages: list[int] = []
    if open_main:
        extra_pages, extra_scores = select_note_pages(doc, open_main, exclude=case.selected_pages,
                                                      max_pages=MAX_FOLLOWUP_PAGES)
        note_batches += plan_notes(extra_pages, extra_scores, open_main, chars_of, max_fields, max_chars, src.role,
                                   prefix="N", label="Nachsuche Hauptfelder")
    case.note_pages = sorted(set(note_pages) | set(extra_pages))
    notes_out: list[BatchOutcome] = []
    if note_batches:
        runner.total += len(note_batches)
        runner._emit(event="plan", stage=STAGE_NOTES, n_batches=len(note_batches))
        for b in note_batches:
            notes_out += runner.run(doc, b)
        vals2, w2 = _values_from(notes_out, doc, src, case, reasons)
        merged2, c2 = combine_batch_values(vals2)
        conflict_msgs += c2
        conflict_msgs += merge_values(case, merged2, primary=True)
        warns += w2
    else:
        case.messages.append(("warning", "Keine passenden Anhangseiten gefunden; Anhangfelder bleiben offen."))

    # Optional: Vorjahresbericht (nur Haupttabellen; ergänzt fehlende Jahre)
    prev_out: list[BatchOutcome] = []
    if prev_doc is not None:
        psrc = next((d for d in case.documents if d.role == ROLE_PREVIOUS), None)
        psel, pinfo = select_pages(prev_doc.pages)
        pb = plan_main(psel, pinfo, main_fields, lambda p: len(prev_doc.page_text(p)), max_fields, max_chars,
                       ROLE_PREVIOUS, prefix="V")
        runner.total += len(pb)
        for b in pb:
            prev_out += runner.run(prev_doc, b)
        valsp, _ = _values_from(prev_out, prev_doc, psrc, case, {})
        mergedp, cp = combine_batch_values(valsp)
        conflict_msgs += cp
        for m in merge_values(case, mergedp, primary=False):
            case.messages.append(("warning", m))
        if any(o.result is None for o in prev_out):
            case.messages.append(("warning", "Vorjahresbericht nur teilweise extrahiert (siehe Extraktionsprotokoll)."))

    # Fehlend erst nach allen relevanten Batches; fehlgeschlagene Batches -> „unvollständig“, nicht „nicht gefunden“
    failed = {**_failed_fields(notes_out), **failed_main}
    for fid, why in failed.items():
        if not any(v.field_id == fid and v.availability != AV_MISSING for v in case.values):
            reasons[fid] = f"Nicht extrahiert: {why} fehlgeschlagen – Extraktion unvollständig, Fortsetzen möglich."
    t = case.latest_year()
    model = getattr(provider, "model", None) or ok_main[0].info.get("model")
    fill_missing(case, [y for y in (t, t - 1) if y] if t else [], reasons, f"KI ({model})")

    # Manuelle Korrekturen und Eingaben aus dem bisherigen Stand erhalten
    kept = 0
    for ov in old_values:
        if ov.status == STATUS_MANUAL or ov.corrected_value is not None:
            cur = case.get(ov.field_id, ov.fiscal_year)
            if cur is not None:
                case.values[case.values.index(cur)] = ov
            else:
                case.values.append(ov)
            kept += 1

    all_out = main_out + notes_out + prev_out
    status = "vollständig" if all(o.result is not None for o in all_out) else "unvollständig"
    case.extraction_state = _state(status, all_out, conflict_msgs, runner)
    case.extraction_log += log
    case.mode = MODE_AI
    case.model_used = model
    fresh = [r for r in log if r.get("status") == "ok"]
    case.usage = {**_safe(ok_main[0].info),
                  "input_tokens": sum((r.get("info") or {}).get("input_tokens") or 0 for r in fresh),
                  "output_tokens": sum((r.get("info") or {}).get("output_tokens") or 0 for r in fresh),
                  "calls": len(fresh) + sum(1 for r in log if r.get("status") in ("fehler",)),
                  "cached_calls": sum(1 for r in log if r.get("status") == "cache")}
    for w in warns:
        case.messages.append(("info", f"Hinweis der Extraktion: {w}"))
    for m in conflict_msgs:
        case.messages.append(("warning", m))
    if kept:
        case.messages.append(("info", f"{kept} manuell bearbeitete Werte aus dem bisherigen Stand beibehalten."))
    if t:
        case.reclassifications = [r for r in case.reclassifications if r.origin != "Standardregel"]
        n = propose_standard_reclasses(case, Inputs(case), [y for y in (t - 1, t)], origin="Standardregel")
        if n:
            case.messages.append(("info", f"{n} Umbuchungsvorschläge nach den Standardregeln erzeugt (Status "
                                          "„vorgeschlagen“). Bitte in der Erfolgsspaltung entscheiden."))
    st = case.extraction_state
    summary = (f"{model}; {st['n_ok']} von {st['n_batches']} Batches erfolgreich ({st['n_cached']} aus dem Cache), "
               f"Haupttabellen {len(case.selected_pages)} Seiten, Anhang {len(case.note_pages)} Seiten, "
               f"Laufzeit {st['elapsed_s']} s")
    if status == "vollständig":
        case.messages.append(("success", f"KI-Extraktion abgeschlossen ({summary})."))
    else:
        case.messages.append(("warning", f"KI-Extraktion UNVOLLSTÄNDIG ({summary}). {st['n_failed']} Batch(es) "
                                         "fehlgeschlagen; betroffene Felder sind als fehlend mit Hinweis markiert. "
                                         "„Extraktion fortsetzen“ sendet nur die fehlgeschlagenen Batches erneut."))
    return True


def _state(status: str, outcomes: list[BatchOutcome], conflicts: list[str], runner: _BatchRunner) -> dict:
    failed = {o.batch.batch_id: o.kind for o in outcomes if o.result is None}
    return {"status": status, "n_batches": len(outcomes), "n_ok": sum(1 for o in outcomes if o.result is not None),
            "n_cached": sum(1 for r in runner.log if r.get("status") == "cache"), "n_failed": len(failed),
            "failed": failed, "conflicts": len(conflicts), "elapsed_s": round(time.monotonic() - runner.t0, 1),
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "model": getattr(runner.provider, "model", None)}
