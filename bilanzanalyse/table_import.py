"""Optionaler Import von Rohwerten aus einer Excel- oder CSV-Vorlage (Alternative zur PDF-Extraktion).

Nur das eigene Vorlagenformat wird unterstützt (keine beliebigen Tabellenlayouts):

    feld_id | bezeichnung | <Jahr t−1> | <Jahr t> | einheit | fundstelle

- Jahresspalten sind vierstellige Jahreszahlen; Geschäftsjahr t = größte Jahreszahl.
- Leere Zelle = fehlt (nicht 0). „nicht anwendbar“ bzw. „nicht separat“ als Text sind erlaubt.
- Importierte Werte haben keine PDF-Seite und keinen Originalbeleg; Status „aus Tabelle importiert“.
- Berichtsrahmen (Unternehmen, Standard, Abschlussart, GuV-Verfahren) wird nicht aus der Tabelle übernommen,
  sondern vom Menschen auf der Startseite eingetragen und bestätigt.
Der PDF-Weg (Upload, Extraktion) bleibt unverändert.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd

from .calc.inputs import Inputs
from .calc.split import propose_standard_reclasses
from .fields import (
    FIELD_BY_ID,
    FIELD_CATALOG,
    KIND_COUNT,
    KIND_PER_SHARE,
    KIND_STOCK,
    SCOPE_CORE,
    SCOPE_EXTENSION,
    canonical_id,
)
from .models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    AV_VALUE,
    MODE_TABLE,
    STATUS_MISSING,
    STATUS_TABLE,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    SourceDocument,
    empty_meta,
)
from .numbers import detect_decimal_convention, parse_number
from .units import normalize_unit_text

TEMPLATE_NAME = "bilanzanalyse_vorlage_rohwerte"
NOT_APPLICABLE_WORDS = ("nicht anwendbar", "n/a", "n.a.", "entfällt")
NOT_SEPARATE_WORDS = ("nicht separat", "enthalten in", "nicht gesondert")


class TableProblem(Exception):
    """Tabelle entspricht nicht der Vorlage (verständliche Meldung)."""


@dataclass
class TableImport:
    case: AnalysisCase
    warnings: list[str]


def template_frame(years: tuple[int, int]) -> pd.DataFrame:
    rows = []
    for f in FIELD_CATALOG:
        if f.scope == SCOPE_EXTENSION:
            continue
        unit = ("EUR je Aktie" if f.kind == KIND_PER_SHARE else "Mio. Stück" if f.kind == KIND_COUNT else "Mio. EUR")
        rows.append({"feld_id": f.field_id, "bezeichnung": f.name, str(years[0]): "", str(years[1]): "",
                     "einheit": unit, "fundstelle": "",
                     "pflicht": "ja" if f.scope == SCOPE_CORE else "optional", "erläuterung": f.description})
    return pd.DataFrame(rows)


def template_csv(years: tuple[int, int]) -> bytes:
    return template_frame(years).to_csv(sep=";", index=False).encode("utf-8-sig")


def template_xlsx(years: tuple[int, int]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        template_frame(years).to_excel(xw, sheet_name="Werte", index=False)
    return buf.getvalue()


def _read(data: bytes, filename: str) -> pd.DataFrame:
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        try:
            sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=object, engine="openpyxl")
        except Exception as exc:  # noqa: BLE001 – Datei ist keine lesbare Excel-Datei
            raise TableProblem(f"Excel-Datei nicht lesbar ({exc.__class__.__name__}).") from exc
        return sheets.get("Werte", next(iter(sheets.values())))
    if not name.endswith((".csv", ".txt")):
        raise TableProblem("Bitte eine Datei im Format .xlsx oder .csv hochladen.")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise TableProblem("Zeichenkodierung der CSV-Datei nicht erkannt (bitte UTF-8 verwenden).")
    try:
        sep = csv.Sniffer().sniff(text.splitlines()[0], delimiters=";,\t").delimiter
    except (csv.Error, IndexError):
        sep = ";"
    return pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False)


def _cell_text(x) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x).strip()


def import_table(data: bytes, filename: str) -> TableImport:
    df = _read(data, filename)
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "feld_id" not in df.columns:
        raise TableProblem("Spalte „feld_id“ fehlt – bitte die Vorlage der App verwenden.")
    year_cols = sorted((c for c in df.columns if re.fullmatch(r"(19|20)\d{2}", c)), key=int)
    if not year_cols:
        raise TableProblem("Keine Jahresspalten gefunden (Spaltenüberschrift = vierstellige Jahreszahl, z. B. 2025).")
    years = [int(c) for c in year_cols]
    t = years[-1]
    text_cells = [_cell_text(x) for c in year_cols for x in df[c] if isinstance(x, str)]
    conv = detect_decimal_convention(text_cells)
    doc_hash = hashlib.sha256(data).hexdigest()
    doc = SourceDocument("tabelle", filename, doc_hash, "importierte Tabelle (Excel/CSV)")
    meta = empty_meta()
    case = AnalysisCase(case_id=f"tab-{doc_hash[:10]}", doc_hash=doc_hash, filename=filename, mode=MODE_TABLE,
                        meta=meta, documents=[doc])
    warnings, units, seen = [], Counter(), set()
    for _, row in df.iterrows():
        raw_id = _cell_text(row.get("feld_id"))
        if not raw_id:
            continue
        fid = canonical_id(raw_id)
        fdef = FIELD_BY_ID.get(fid)
        if fdef is None:
            warnings.append(f"Unbekannte feld_id „{raw_id}“ – Zeile ignoriert.")
            continue
        unit_txt = _cell_text(row.get("einheit"))
        unit, cur = normalize_unit_text(unit_txt)
        if fdef.kind == KIND_PER_SHARE:
            unit = "EUR je Aktie" if cur in (None, "EUR") else "Einheiten"
        elif fdef.kind == KIND_COUNT:
            unit = next((u for u in ("Mrd. Stück", "Tsd. Stück", "Mio. Stück") if u.split()[0].lower() in
                         unit_txt.lower()), "Stück" if "stück" in unit_txt.lower() else "Mio. Stück")
        else:
            units[(unit or "?", cur or "?")] += 1
        label = _cell_text(row.get("bezeichnung")) or fdef.name
        ref = _cell_text(row.get("fundstelle"))
        for col, year in zip(year_cols, years):
            if (fid, year) in seen:
                warnings.append(f"{fid} {year} mehrfach angegeben – erste Angabe verwendet.")
                continue
            raw = row.get(col)
            txt = _cell_text(raw)
            v = ExtractedValue(field_id=fid, fiscal_year=year,
                               stichtag=f"31.12.{year}" if fdef.kind == KIND_STOCK else None,
                               label_original=label, currency=cur, unit=unit or "Mio.",
                               printed_page=ref or None,
                               evidence=f"Fundstelle laut Tabelle: {ref}" if ref else "keine Fundstelle in der Tabelle",
                               source=f"Tabellenimport: {filename}", source_doc_id=doc.doc_id, source_doc_hash=doc_hash,
                               source_filename=filename, status=STATUS_TABLE, availability=AV_VALUE)
            low = txt.lower()
            if not txt:
                v.status, v.availability, v.note = STATUS_MISSING, AV_MISSING, "leere Zelle (fehlt, nicht 0)"
            elif any(w in low for w in NOT_APPLICABLE_WORDS):
                v.availability, v.value_as_printed = AV_NOT_APPLICABLE, txt
            elif any(w in low for w in NOT_SEPARATE_WORDS):
                v.availability, v.value_as_printed = AV_NOT_SEPARATE, txt
            else:
                num = float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else \
                    parse_number(txt, conv)
                if num is None:
                    v.status, v.availability, v.value_as_printed = STATUS_UNCLEAR, AV_MISSING, txt
                    v.note = f"Zelleninhalt „{txt}“ nicht als Zahl lesbar"
                    warnings.append(f"{fdef.name} {year}: „{txt}“ nicht als Zahl lesbar.")
                else:
                    v.value_original, v.value_as_printed = num, txt
            seen.add((fid, year))
            case.values.append(v)
    if not case.values:
        raise TableProblem("Die Tabelle enthält keine verwertbaren Zeilen.")
    for f in FIELD_CATALOG:
        if f.scope != SCOPE_CORE:
            continue
        for year in years:
            if (f.field_id, year) not in seen:
                case.values.append(ExtractedValue(field_id=f.field_id, fiscal_year=year, source=f"Tabellenimport: "
                                                  f"{filename}", status=STATUS_MISSING, availability=AV_MISSING,
                                                  note="nicht in der Tabelle enthalten (fehlt, nicht 0)"))
    order = {f.field_id: i for i, f in enumerate(FIELD_CATALOG)}
    case.values.sort(key=lambda v: (order.get(v.field_id, 999), -(v.fiscal_year or 0)))
    # Berichtsrahmen: nur aus den Spalten ableitbare Angaben, als unsicher (Mensch bestätigt)
    src = "aus der Tabelle abgeleitet"
    meta["fiscal_year"].value, meta["fiscal_year"].source = str(t), src
    meta["fiscal_year"].note = "größte Jahresspalte"
    if len(years) > 1:
        meta["comparison_years"].value = ", ".join(str(y) for y in years[:-1])
        meta["comparison_years"].source = src
    if units:
        (unit, cur), _ = units.most_common(1)[0]
        if unit != "?":
            meta["unit"].value, meta["unit"].source = unit, src
        if cur != "?":
            meta["currency"].value, meta["currency"].source = cur, src
        if len(units) > 1:
            warnings.append("Uneinheitliche Einheiten in der Tabelle: " +
                            ", ".join(f"{u} {c}" for (u, c) in units) + " – Werte werden je Zeile umgerechnet.")
    n = propose_standard_reclasses(case, Inputs(case), [y for y in (t - 1, t) if y in years], origin="Standardregel")
    case.messages.append(("info", f"Tabelle „{filename}“ importiert: {len(seen)} Angaben, {len(years)} Jahre; "
                                  f"{n} Umbuchungsvorschläge. Bitte Berichtsrahmen ergänzen und bestätigen."))
    return TableImport(case, warnings)


def first_year_guess(case: Optional[AnalysisCase]) -> tuple[int, int]:
    t = case.latest_year() if case else None
    t = t or date.today().year - 1   # nur Spaltenköpfe der leeren Vorlage
    return (t - 1, t)
