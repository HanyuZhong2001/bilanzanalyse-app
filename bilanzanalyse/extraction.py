"""KI-Extraktion über die offizielle Anthropic API (serverseitig).

Ablauf:
1. `build_user_content` setzt den Text der ausgewählten Seiten mit Seitenmarken zusammen.
2. `call_model` ruft die API mit strikt strukturierter Ausgabe (Pydantic-Schema) auf.
3. `apply_result` wandelt die Antwort in `ExtractedValue`-Objekte um, parst Zahlen
   regelbasiert und prüft Belegtexte technisch gegen den PDF-Text.

Hinweis: Native Citations und strukturierte Ausgabe sind nicht kombinierbar.
Deshalb gibt das Modell Seite und Beleg selbst aus; diese Angaben werden hier
gegen den Originaltext geprüft (technische Fundstellenprüfung, keine fachliche Prüfung).
Diese Datei enthält keine Kennzahlenberechnung.
"""
from __future__ import annotations

import re
from importlib import resources
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import config
from .models import (
    CHECK_FOUND,
    CHECK_NOT_FOUND,
    CHECK_PARTIAL,
    FIELD_CATALOG,
    STATUS_AUTO,
    STATUS_MISSING,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
)
from .numbers import number_variants, parse_number
from .pdf_reader import PdfDocument

PROMPT_VERSION = "extraction_v1"
FieldId = Literal[tuple(f.field_id for f in FIELD_CATALOG)]  # type: ignore[valid-type]


# --------------------------------------------------------------------------
# Antwortschema
# --------------------------------------------------------------------------
class MetaValue(BaseModel):
    value: Optional[str] = Field(description="Angabe wie im Bericht erkennbar, sonst null")
    confident: bool = Field(description="true nur, wenn eindeutig im Text belegt")


class MetaOut(BaseModel):
    company: MetaValue
    statement_type: MetaValue = Field(description="'Konzernabschluss' oder 'Einzelabschluss'")
    standard: MetaValue = Field(description="'IFRS', 'HGB' oder anderer Standard")
    fiscal_year: Optional[int]
    comparison_years: list[int]
    currency: MetaValue = Field(description="ISO-Code, z. B. EUR")
    unit: MetaValue = Field(description="z. B. 'Mio.', 'Tsd.', 'Einheiten'")
    pl_method: MetaValue = Field(description="'Umsatzkostenverfahren', 'Gesamtkostenverfahren' oder null")


class ItemOut(BaseModel):
    field_id: FieldId  # type: ignore[valid-type]
    fiscal_year: int
    label_original: str
    value_as_printed: str
    unit_as_printed: str
    pdf_page: int
    evidence: str
    note: str


class NotFoundOut(BaseModel):
    field_id: FieldId  # type: ignore[valid-type]
    reason: str


class ExtractionOut(BaseModel):
    meta: MetaOut
    items: list[ItemOut]
    not_found: list[NotFoundOut]
    warnings: list[str]


class ExtractionError(Exception):
    """Verständliche Fehlermeldung für die Oberfläche."""


# --------------------------------------------------------------------------
# Anfrage
# --------------------------------------------------------------------------
def system_prompt() -> str:
    return resources.files("bilanzanalyse.prompts").joinpath(f"{PROMPT_VERSION}.txt").read_text(encoding="utf-8")


def build_user_content(doc: PdfDocument, pages: list[int]) -> str:
    fields = "\n".join(f"- {f.field_id} ({f.statement}): {f.description}" for f in FIELD_CATALOG)
    blocks = []
    for p in pages:
        printed = doc.printed_label(p) or "unbekannt"
        text = doc.page_text(p).replace("</seite>", "")
        blocks.append(f'<seite pdf="{p}" gedruckt="{printed}">\n{text}\n</seite>')
    return (
        f"Dokument: {doc.filename} ({doc.page_count} PDF-Seiten). Die folgenden {len(pages)} Seiten wurden "
        "per Textsuche als mögliche Konzern-Abschlussseiten ausgewählt.\n\n"
        f"Gesuchte Positionen:\n{fields}\n\n" + "\n\n".join(blocks)
    )


def call_model(user_content: str, client=None, model: Optional[str] = None) -> tuple[ExtractionOut, dict]:
    """Genau ein API-Aufruf. Wirft ExtractionError mit verständlicher Meldung."""
    import anthropic

    model = model or config.model_id()
    if client is None:
        key = config.api_key()
        if not key:
            raise ExtractionError("Kein API-Schlüssel konfiguriert (ANTHROPIC_API_KEY).")
        client = anthropic.Anthropic(api_key=key, timeout=300.0, max_retries=2)

    kwargs = dict(
        model=model,
        max_tokens=16000,
        system=system_prompt(),
        messages=[{"role": "user", "content": user_content}],
        output_format=ExtractionOut,
        output_config={"effort": config.effort()},
    )
    try:
        if model in config.FALLBACK_CAPABLE_MODELS:
            # Serverseitige Ausweichlösung, falls ein Sicherheitsfilter die Anfrage ablehnt.
            response = client.beta.messages.parse(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            response = client.messages.parse(**kwargs)
    except anthropic.AuthenticationError as exc:
        raise ExtractionError("Der API-Schlüssel wurde abgelehnt (Authentifizierung fehlgeschlagen).") from exc
    except anthropic.PermissionDeniedError as exc:
        raise ExtractionError("Der API-Zugang hat keine Berechtigung für dieses Modell bzw. diese Funktion.") from exc
    except anthropic.NotFoundError as exc:
        raise ExtractionError(f"Modell '{model}' nicht gefunden. Bitte ANTHROPIC_MODEL prüfen.") from exc
    except anthropic.RateLimitError as exc:
        raise ExtractionError("Rate-Limit bzw. Kontingent erreicht. Bitte später erneut versuchen.") from exc
    except anthropic.BadRequestError as exc:
        raise ExtractionError(f"Die API hat die Anfrage abgelehnt: {getattr(exc, 'message', exc)}") from exc
    except anthropic.APIStatusError as exc:
        raise ExtractionError(f"API-Fehler (HTTP {exc.status_code}). Bitte später erneut versuchen.") from exc
    except anthropic.APIConnectionError as exc:
        raise ExtractionError("Keine Verbindung zur API. Netzwerk prüfen.") from exc

    stop = getattr(response, "stop_reason", None)
    if stop == "refusal":
        raise ExtractionError("Die Anfrage wurde vom Modell abgelehnt (stop_reason=refusal).")
    if stop == "max_tokens":
        raise ExtractionError("Die Antwort wurde wegen der Längenbegrenzung abgeschnitten.")
    parsed = getattr(response, "parsed_output", None)
    if parsed is None:
        raise ExtractionError("Die API-Antwort enthielt kein gültiges strukturiertes Ergebnis.")
    usage = getattr(response, "usage", None)
    info = {
        "model": getattr(response, "model", model),
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "prompt_version": PROMPT_VERSION,
    }
    return parsed, info


# --------------------------------------------------------------------------
# Auswertung der Antwort
# --------------------------------------------------------------------------
def _norm(s: str) -> str:
    s = s.replace("−", "-").replace("–", "-").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


UNIT_MAP = [
    (r"mrd|billion", "Mrd."),
    (r"mio|million|\bm\b|€m|eur ?m", "Mio."),
    (r"tsd|tausend|teur|thousand|t€|k€", "Tsd."),
]
CURRENCY_MAP = [(r"eur|€|euro", "EUR"), (r"usd|\$|dollar", "USD"), (r"chf|franken", "CHF"), (r"gbp|£", "GBP")]


def normalize_unit(text: str) -> tuple[Optional[str], Optional[str]]:
    low = (text or "").lower()
    unit = next((u for p, u in UNIT_MAP if re.search(p, low)), None)
    cur = next((c for p, c in CURRENCY_MAP if re.search(p, low)), None)
    if unit is None and cur is not None:
        unit = "Einheiten"
    return unit, cur


def evidence_check(doc: PdfDocument, item: ItemOut, sent_pages: list[int]) -> str:
    if item.pdf_page not in sent_pages:
        return CHECK_NOT_FOUND
    page = _norm(doc.page_text(item.pdf_page))
    number_found = any(_norm(v) in page for v in number_variants(item.value_as_printed))
    label = _norm(item.label_original)[:25]
    label_found = bool(label) and label in page
    if number_found and label_found:
        return CHECK_FOUND
    if number_found:
        return CHECK_PARTIAL
    return CHECK_NOT_FOUND


def apply_result(case: AnalysisCase, doc: PdfDocument, result: ExtractionOut, info: dict,
                 sent_pages: list[int], convention: str) -> None:
    """Antwort in den Analysefall übernehmen (überschreibt vorhandene Werte des Falls)."""
    source = f"KI ({info.get('model')}, Prompt {info.get('prompt_version')})"

    # Berichtsrahmen: KI-Angabe mit Heuristik abgleichen
    m = result.meta
    pairs = {
        "company": m.company, "statement_type": m.statement_type, "standard": m.standard,
        "currency": m.currency, "unit": m.unit, "pl_method": m.pl_method,
    }
    for key, mv in pairs.items():
        value = mv.value
        if key == "unit" and value:
            value = normalize_unit(value)[0] or value
        elif key == "currency" and value:
            value = normalize_unit(value)[1] or value
        _merge_meta(case, key, value, mv.confident, source)
    _merge_meta(case, "fiscal_year", str(m.fiscal_year) if m.fiscal_year else None, m.fiscal_year is not None, source)
    comps = ", ".join(str(y) for y in sorted(set(m.comparison_years), reverse=True)) or None
    _merge_meta(case, "comparison_years", comps, bool(comps), source)

    case_unit = case.meta["unit"].value
    case_cur = case.meta["currency"].value

    values: list[ExtractedValue] = []
    seen: set[str] = set()
    for item in result.items:
        key = f"{item.field_id}|{item.fiscal_year}"
        if key in seen:
            case.messages.append(("warning", f"Doppelte Angabe für {item.field_id} {item.fiscal_year} verworfen."))
            continue
        seen.add(key)
        unit, cur = normalize_unit(item.unit_as_printed)
        value = parse_number(item.value_as_printed, convention)
        check = evidence_check(doc, item, sent_pages)
        status = STATUS_AUTO
        notes = [item.note] if item.note else []
        if value is None:
            status = STATUS_UNCLEAR
            notes.append(f"Betrag '{item.value_as_printed}' nicht eindeutig lesbar.")
        if check == CHECK_NOT_FOUND:
            status = STATUS_UNCLEAR
            notes.append("Betrag nicht auf der angegebenen PDF-Seite gefunden.")
        if (unit and case_unit and unit != case_unit) or (cur and case_cur and cur != case_cur):
            status = STATUS_UNCLEAR
            notes.append(f"Abweichende Einheit '{item.unit_as_printed}' – nicht mit anderen Werten vermischen.")
        values.append(ExtractedValue(
            field_id=item.field_id,
            fiscal_year=item.fiscal_year,
            label_original=item.label_original,
            value_original=value,
            value_as_printed=item.value_as_printed,
            currency=cur or case_cur,
            unit=unit or case_unit,
            pdf_page=item.pdf_page,
            printed_page=doc.printed_label(item.pdf_page),
            evidence=item.evidence[:300],
            source=source,
            status=status,
            evidence_check=check,
            note=" ".join(notes).strip(),
        ))

    reasons = {nf.field_id: nf.reason for nf in result.not_found}
    years = sorted({v.fiscal_year for v in values} | ({m.fiscal_year} if m.fiscal_year else set())
                   | set(m.comparison_years))
    for f in FIELD_CATALOG:
        for y in years:
            if f"{f.field_id}|{y}" not in seen:
                values.append(ExtractedValue(
                    field_id=f.field_id, fiscal_year=y, source=source, status=STATUS_MISSING,
                    currency=case_cur, unit=case_unit,
                    note=reasons.get(f.field_id, "Für dieses Jahr nicht extrahiert."),
                ))
    order = {f.field_id: i for i, f in enumerate(FIELD_CATALOG)}
    values.sort(key=lambda v: (order.get(v.field_id, 99), -(v.fiscal_year or 0)))
    case.values = values
    for w in result.warnings:
        case.messages.append(("info", f"Hinweis der Extraktion: {w}"))


def _merge_meta(case: AnalysisCase, key: str, value: Optional[str], confident: bool, source: str) -> None:
    mf = case.meta[key]
    if mf.source == "manuell":
        return
    if value is None:
        if mf.value:
            mf.note = (mf.note + " KI-Extraktion: keine Angabe.").strip()
        return
    if mf.value and _norm(mf.value) != _norm(value):
        mf.note = f"Heuristik: '{mf.value}', KI: '{value}'. Bitte prüfen."
        mf.value = value
        mf.uncertain = True
        mf.source = source
        return
    agreed = bool(mf.value)
    mf.value = value
    mf.source = source + (" + Heuristik übereinstimmend" if agreed else "")
    mf.uncertain = not confident
