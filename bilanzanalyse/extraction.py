"""KI-Extraktion (mehrstufig) über den konfigurierten Provider (`llm_providers`: GWDG SAIA oder optional Anthropic).

Stufen (je Dokument):
1. Haupttabellen: Konzernbilanz, Konzern-GuV, Kapitalflussrechnung (Seiten aus `report_frame.select_pages`).
2. Anhang: gezielt gesuchte Anhangseiten (Suchbegriffe je Feld, begrenzte Seitenzahl) für Anhangfelder
   und in Stufe 1 offen gebliebene Felder.

Je Aufruf wird ein Cache-Schlüssel aus Dokument-Hash, Prompt-/Schema-/Formatversion, Provider, Basis-URL,
Modell, Modellparametern, Seiten und Feldliste gebildet. Gleiche Anfragen werden nicht erneut gesendet (auch nicht bei Navigation).

Das Modell gibt Seite und Beleg selbst aus (keine nativen Citations); `evidence_check` prüft diese Angaben technisch gegen den PDF-Text. Diese Prüfung ist keine
fachliche Bestätigung. Diese Datei enthält keine Kennzahlenberechnung und erhält keine Referenzwerte.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from importlib import resources
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import config
from .llm_providers import FORMAT_PROMPT_VERSION, ProviderError, ProviderIdentity, get_provider
from .fields import FIELD_BY_ID, KIND_COUNT, KIND_PER_SHARE, KIND_STOCK, STAGE_MAIN, STAGE_NOTES, FieldDef, \
    extraction_fields, fields_for_stage
from .models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    AV_VALUE,
    CHECK_FOUND,
    CHECK_NONE,
    CHECK_NOT_FOUND,
    CHECK_PARTIAL,
    CHECK_ROW,
    STATUS_AUTO,
    STATUS_MISSING,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    SourceDocument,
)
from .numbers import number_variants, parse_number
from .pdf_reader import PdfDocument
from .units import normalize_unit_text

PROMPT_VERSION = "extraction_v3"
SCHEMA_VERSION = "schema_v4"
MAX_CHARS_PER_CALL = 160_000  # Textmengenbegrenzung je Aufruf

FieldId = Literal[tuple(f.field_id for f in extraction_fields())]  # type: ignore[valid-type]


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
    availability: Literal["wert", "nicht_separat", "nicht_anwendbar"]
    label_original: str
    value_as_printed: str
    unit_as_printed: str
    contained_in: str
    restated: bool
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


ExtractionError = ProviderError  # verständliche Fehlermeldung für die Oberfläche (ohne Schlüssel)


@dataclass
class StageRun:
    stage: str
    doc_role: str
    pages: list[int]
    field_ids: list[str]
    cache_key: str
    cached: bool = False
    info: dict = field(default_factory=dict)
    error: Optional[str] = None
    chars: int = 0


# --------------------------------------------------------------------------
# Anfrage
# --------------------------------------------------------------------------
def system_prompt() -> str:
    return resources.files("bilanzanalyse.prompts").joinpath(f"{PROMPT_VERSION}.txt").read_text(encoding="utf-8")


def build_user_content(doc: PdfDocument, pages: list[int], fields: list[FieldDef], stage: str) -> tuple[str, int]:
    flist = "\n".join(f"- {f.field_id} [{f.statement}]: {f.name}. {f.description}"
                      + (f" Typische Sammelposition, falls nicht separat: {f.contained_in_hint}." if f.contained_in_hint
                         else "")
                      + (" Angabe als Betrag je Aktie." if f.kind == KIND_PER_SHARE else "")
                      + (" Angabe als Stückzahl." if f.kind == KIND_COUNT else "")
                      for f in fields)
    blocks, used = [], 0
    for p in pages:
        printed = doc.printed_label(p) or "unbekannt"
        text = doc.page_text(p).replace("</seite>", "")
        if used + len(text) > MAX_CHARS_PER_CALL:
            break
        used += len(text)
        blocks.append(f'<seite pdf="{p}" gedruckt="{printed}">\n{text}\n</seite>')
    stage_label = "Haupttabellen" if stage == STAGE_MAIN else "Anhang" + (stage[len(STAGE_NOTES):] or "")
    head = (f"Stufe: {stage_label}. Dokument: {doc.filename} ({doc.page_count} PDF-Seiten). Die folgenden "
            f"{len(blocks)} Seiten wurden per Textsuche ausgewählt.\n\nGesuchte Positionen:\n{flist}\n\n")
    return head + "\n\n".join(blocks), used


def cache_key(doc_hash: str, stage: str, pages: list[int], field_ids: list[str], ident: ProviderIdentity) -> str:
    payload = json.dumps([doc_hash, PROMPT_VERSION, SCHEMA_VERSION, FORMAT_PROMPT_VERSION, ident.provider,
                          ident.base_url, ident.model, ident.params, stage, pages, sorted(field_ids)])
    return hashlib.sha256(payload.encode()).hexdigest()


def call_model(user_content: str, client=None, provider=None) -> tuple[ExtractionOut, dict]:
    """Ein Extraktionsaufruf über den konfigurierten Provider (SAIA: plus höchstens ein Formatreparaturversuch).

    Wirft ExtractionError mit verständlicher Meldung; ungültige oder abgeschnittene Antworten werden nie übernommen.
    """
    prov = provider or get_provider(client)
    parsed, info = prov.generate_structured(system_prompt(), user_content, ExtractionOut)
    info = dict(info)
    info["prompt_version"] = PROMPT_VERSION
    info["schema_version"] = SCHEMA_VERSION
    if info.get("provider") == config.PROVIDER_SAIA:
        info["format_version"] = FORMAT_PROMPT_VERSION
    return parsed, info


# --------------------------------------------------------------------------
# Auswertung der Antwort
# --------------------------------------------------------------------------
def _norm(s: str) -> str:
    s = (s or "").replace("−", "-").replace("–", "-").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def evidence_check(doc: PdfDocument, item: ItemOut, sent_pages: list[int]) -> str:
    """Technische Fundstellenprüfung: Betrag und Bezeichnung auf der angegebenen Seite."""
    if item.availability != "wert":
        return CHECK_NONE
    if item.pdf_page not in sent_pages:
        return CHECK_NOT_FOUND
    raw = doc.page_text(item.pdf_page)
    page = _norm(raw)
    variants = [_norm(v) for v in number_variants(item.value_as_printed)]
    number_found = any(v and v in page for v in variants)
    label = _norm(item.label_original)[:25]
    label_found = bool(label) and label in page
    if number_found and label_found:
        for line in raw.splitlines():
            nl = _norm(line)
            if label[:15] in nl and any(v and v in nl for v in variants):
                return CHECK_ROW
        return CHECK_FOUND
    if number_found:
        return CHECK_PARTIAL
    return CHECK_NOT_FOUND


def result_to_values(doc: PdfDocument, src: SourceDocument, result: ExtractionOut, info: dict,
                     sent_pages: list[int], convention: str, case_unit: Optional[str],
                     case_cur: Optional[str]) -> tuple[list[ExtractedValue], list[str]]:
    source = (f"KI ({info.get('provider', '')} {info.get('model')}, Prompt {info.get('prompt_version')}"
              + (" + Formatreparatur" if info.get("format_repair") else "") + ")")
    values: list[ExtractedValue] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for item in result.items:
        key = f"{item.field_id}|{item.fiscal_year}"
        if key in seen:
            warnings.append(f"Doppelte Angabe für {item.field_id} {item.fiscal_year} verworfen.")
            continue
        seen.add(key)
        fdef = FIELD_BY_ID.get(item.field_id)
        unit, cur = normalize_unit_text(item.unit_as_printed)
        notes = [item.note] if item.note else []
        status = STATUS_AUTO
        avail = {"wert": AV_VALUE, "nicht_separat": AV_NOT_SEPARATE, "nicht_anwendbar": AV_NOT_APPLICABLE}[
            item.availability]
        value = None
        if avail == AV_VALUE:
            value = parse_number(item.value_as_printed, convention)
            if value is None:
                status = STATUS_UNCLEAR
                notes.append(f"Betrag '{item.value_as_printed}' nicht eindeutig lesbar.")
        if fdef and fdef.kind == KIND_PER_SHARE:
            unit = f"{cur or case_cur or 'EUR'} je Aktie"
        elif fdef and fdef.kind == KIND_COUNT:
            unit = unit_count(item.unit_as_printed)
        check = evidence_check(doc, item, sent_pages)
        if check == CHECK_NOT_FOUND:
            status = STATUS_UNCLEAR
            notes.append("Betrag nicht auf der angegebenen PDF-Seite gefunden.")
        for problem in instrument_problems(doc, item):
            status = STATUS_UNCLEAR
            notes.append(problem)
        if is_component(item):
            status = STATUS_UNCLEAR
            notes.append("Vermutlich nur ein Teilbetrag (einzelne Einheit bzw. eine von mehreren Wertminderungen), "
                         "nicht der Konzernbetrag. Bitte prüfen.")
        if fdef and fdef.is_amount and cur and case_cur and cur != case_cur:
            status = STATUS_UNCLEAR
            notes.append(f"Abweichende Währung '{item.unit_as_printed}' – keine Umrechnung.")
        values.append(ExtractedValue(
            field_id=item.field_id, fiscal_year=item.fiscal_year,
            stichtag=f"31.12.{item.fiscal_year}" if fdef and fdef.kind == KIND_STOCK else None,
            label_original=item.label_original, value_original=value,
            value_as_printed=item.value_as_printed or None,
            currency=cur or case_cur, unit=unit or case_unit, pdf_page=item.pdf_page,
            printed_page=doc.printed_label(item.pdf_page), evidence=(item.evidence or "")[:300], source=source,
            source_doc_id=src.doc_id, source_doc_hash=src.doc_hash, source_filename=src.filename,
            status=status, availability=avail, contained_in=item.contained_in or "", restated=item.restated,
            evidence_check=check, note=" ".join(notes).strip(),
        ))
    return values, warnings


_ONLY_GOODWILL = re.compile(r"geschäfts- oder firmenwert|goodwill", re.I)
_MORE_AMOUNTS = re.compile(r"\b(zusätzlich|weitere|daneben|außerdem)\b[^.]*wertminderung", re.I)
_COMPONENT = re.compile(r"zahlungsmittelgenerierende\w*\s+einheit|cash[- ]generating unit", re.I)


def is_component(item: ItemOut) -> bool:
    """Teilbetrag statt Konzernbetrag: Goodwill einer einzelnen Einheit bzw. nur eine von mehreren Wertminderungen."""
    if item.availability != "wert":
        return False
    if item.field_id == "goodwill":
        return bool(_COMPONENT.search(f"{item.label_original or ''} {item.evidence or ''}"))
    if item.field_id == "wertminderungen_av":
        return bool(_ONLY_GOODWILL.search(item.label_original or "") or _MORE_AMOUNTS.search(item.note or ""))
    return False


_MIXED_TOTAL = re.compile(r"^\W*(zu fortgeführten anschaffungskosten|andere finanzielle verbindlichkeiten|finanzielle "
                          r"(vermögenswerte|verbindlichkeiten)( \(ac\))?$|summe|gesamt|insgesamt)|lieferungen und leistungen|"
                          r"leasing|zahlungsmittel", re.I)


def instrument_problems(doc: PdfDocument, item: ItemOut) -> list[str]:
    """Jahr und Abgrenzung bei Buchwert/Zeitwert-Angaben technisch prüfen (Hinweis, keine Korrektur)."""
    if not item.field_id.startswith(("finverb_", "finverm_")) or item.availability != "wert":
        return []
    out = []
    lines = [ln for ln in doc.page_text(item.pdf_page).splitlines() if "geschäftsbericht" not in _norm(ln)] \
        if 1 <= item.pdf_page <= doc.page_count else []
    years = {int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", "\n".join(lines))}
    if years and item.fiscal_year not in years:
        out.append(f"Jahr prüfen: Die Tabelle auf PDF-S. {item.pdf_page} nennt {', '.join(map(str, sorted(years)))}, "
                   f"nicht {item.fiscal_year}.")
    if _MIXED_TOTAL.search(_norm(item.label_original)):
        out.append("Abgrenzung prüfen: Die Zeile kann Forderungen, Lieferantenverbindlichkeiten, Zahlungsmittel oder Leasing "
                   "enthalten.")
    return out


def check_instrument_pairs(case: AnalysisCase) -> None:
    """Buchwert und Zeitwert müssen aus derselben Zeile derselben Tabelle stammen."""
    for prefix in ("finverb_lang", "finverb_kurz", "finverm_ac"):
        for y in {v.fiscal_year for v in case.values}:
            b, f = case.get(f"{prefix}_buchwert", y), case.get(f"{prefix}_zeitwert", y)
            if b is None or f is None or b.value_original is None or f.value_original is None:
                continue
            if (b.pdf_page, _norm(b.label_original or "")) != (f.pdf_page, _norm(f.label_original or "")) \
                    or b.unit != f.unit:
                for v in (b, f):
                    if "nicht aus derselben Zeile" not in v.note:
                        v.note = (v.note + " Buchwert und Zeitwert nicht aus derselben Zeile/Seite/Einheit – Paar "
                                           "prüfen.").strip()
                        v.status = STATUS_UNCLEAR


def unit_count(text: str) -> str:
    low = (text or "").lower()
    if "mrd" in low or "billion" in low:
        return "Mrd. Stück"
    if "mio" in low or "million" in low:
        return "Mio. Stück"
    if "tsd" in low or "tausend" in low or "thousand" in low:
        return "Tsd. Stück"
    return "Stück"


def apply_meta(case: AnalysisCase, result: ExtractionOut, info: dict) -> None:
    source = (f"KI ({info.get('provider', '')} {info.get('model')}, Prompt {info.get('prompt_version')}"
              + (" + Formatreparatur" if info.get("format_repair") else "") + ")")
    m = result.meta
    pairs = {
        "company": m.company, "statement_type": m.statement_type, "standard": m.standard,
        "currency": m.currency, "unit": m.unit, "pl_method": m.pl_method,
    }
    for key, mv in pairs.items():
        value = mv.value
        if key == "unit" and value:
            value = normalize_unit_text(value)[0] or value
        elif key == "currency" and value:
            value = normalize_unit_text(value)[1] or value
        _merge_meta(case, key, value, mv.confident, source)
    _merge_meta(case, "fiscal_year", str(m.fiscal_year) if m.fiscal_year else None, m.fiscal_year is not None, source)
    comps = ", ".join(str(y) for y in sorted(set(m.comparison_years), reverse=True)) or None
    _merge_meta(case, "comparison_years", comps, bool(comps), source)


def fill_missing(case: AnalysisCase, years: list[int], reasons: dict[str, str], source: str) -> None:
    """Nicht gefundene Felder als „fehlt“ (nicht 0) führen."""
    have = {(v.field_id, v.fiscal_year) for v in case.values}
    for f in extraction_fields():
        for y in years:
            if (f.field_id, y) not in have:
                case.values.append(ExtractedValue(
                    field_id=f.field_id, fiscal_year=y, source=source, status=STATUS_MISSING, availability=AV_MISSING,
                    currency=case.meta["currency"].value, unit=case.meta["unit"].value,
                    note=reasons.get(f.field_id, "Für dieses Jahr nicht extrahiert.")))
    order = {f.field_id: i for i, f in enumerate(extraction_fields())}
    case.values.sort(key=lambda v: (order.get(v.field_id, 999), -(v.fiscal_year or 0)))


def merge_values(case: AnalysisCase, new: list[ExtractedValue], primary: bool) -> list[str]:
    """Neue Werte übernehmen.

    primary=True (aktueller Bericht): vorhandene „fehlt“-Einträge werden ersetzt, vorhandene Werte bleiben.
    primary=False (Vorjahresbericht): nur Jahre ergänzen, für die der aktuelle Bericht keinen Wert liefert;
    abweichende Werte bei Überschneidung -> Hinweis „mögliches Restatement“, aktueller Wert bleibt.
    """
    msgs = []
    for nv in new:
        cur = case.get(nv.field_id, nv.fiscal_year)
        if cur is None:
            if not primary:
                nv.note = (nv.note + " Aus dem Vorjahresbericht ergänzt.").strip()
            case.values.append(nv)
            continue
        upgrade = (cur.availability == AV_NOT_SEPARATE and nv.availability == AV_VALUE and primary
                   and nv.field_id in ("goodwill", "abschreibungen_netto"))  # Anhang liefert den gesonderten Betrag
        upgrade = upgrade or (cur.field_id == "goodwill" and cur.status == STATUS_UNCLEAR and primary
                              and nv.availability == AV_VALUE and nv.status != STATUS_UNCLEAR)
        if (cur.availability == AV_MISSING or upgrade) and cur.corrected_value is None:
            case.values[case.values.index(cur)] = nv
            if not primary:
                nv.note = (nv.note + " Aus dem Vorjahresbericht ergänzt (im aktuellen Bericht nicht enthalten).").strip()
            continue
        if not primary and nv.value_original is not None and cur.value_original is not None \
                and abs(nv.value_original - cur.value_original) > 0.5:
            hint = (f"Mögliches Restatement: Vorjahresbericht ({nv.source_filename}, PDF-S. {nv.pdf_page}) zeigt "
                    f"{nv.value_as_printed}; maßgeblich bleibt der Wert des aktuellen Berichts.")
            cur.note = (cur.note + " " + hint).strip()
            msgs.append(f"{cur.field_name} {cur.fiscal_year}: {hint}")
    return msgs


def _company(name: str) -> str:
    """Firmenname ohne Schreibvarianten der Rechtsform („Aktiengesellschaft“ = „AG“)."""
    s = _norm(name)
    for long, short in (("aktiengesellschaft", "ag"), ("kommanditgesellschaft auf aktien", "kgaa"),
                        ("societas europaea", "se"), ("und co", "& co")):
        s = s.replace(long, short)
    return re.sub(r"[^\wäöüß&]+", " ", re.sub(r"\b(konzern|group|gruppe)\b", " ", s)).strip()


def _merge_meta(case: AnalysisCase, key: str, value: Optional[str], confident: bool, source: str) -> None:
    mf = case.meta[key]
    if mf.source == "manuell":
        return
    if value is None:
        if mf.value:
            mf.note = (mf.note + " KI-Extraktion: keine Angabe.").strip()
        return
    if key == "company" and mf.value and _company(mf.value) == _company(value):
        mf.value, mf.source, mf.uncertain = value, source + " + Heuristik übereinstimmend", not confident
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


__all__ = ["ExtractionError", "ExtractionOut", "StageRun", "build_user_content", "call_model", "cache_key",
           "result_to_values", "check_instrument_pairs", "apply_meta", "fill_missing", "merge_values", "STAGE_MAIN",
           "STAGE_NOTES", "fields_for_stage", "PROMPT_VERSION"]
