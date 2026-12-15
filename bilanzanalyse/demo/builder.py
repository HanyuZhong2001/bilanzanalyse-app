"""Demofall „Demofall adidas 2024 – hinterlegte Beispieldaten“.

Quelle der Ausgangsdaten: `adidas_2024_rohwerte.csv` (Gruppenunterlage, Stand 15.12.2026; Werte laut
adidas-Geschäftsbericht 2024 mit gedruckten Seitenangaben). Die Datei enthält keine PDF-Seiten, weil
der adidas-Bericht nicht als PDF hinterlegt ist. Der Demofall ersetzt keine PDF-Extraktion.

Dokumentierte Beispielzuordnungen:
- Umbuchungen nach den Standardregeln des Formelblatts (Abschnitt 3) mit Status „übernommen“ als
  Beispielzuordnung (entspricht Emmas Excel-Analyse).
- Anleihen-Buch-/Zeitwerte als stille Reserven erfasst, aber NICHT angesetzt (O-4).
- Branchendatensatz: Textilien, Bundesbank Mai 2025 (Formelblatt Abschnitt 6, O-7-Beispiel).
Soll-Kennzahlen (Referenzwerte) werden hier nicht geladen.
"""
from __future__ import annotations

import csv
import hashlib
import re
from importlib import resources

from ..calc.inputs import Inputs
from ..calc.split import propose_standard_reclasses
from ..fields import FIELD_BY_ID, KIND_COUNT, KIND_PER_SHARE, KIND_STOCK, canonical_id
from ..models import (
    AV_MISSING,
    AV_VALUE,
    MODE_DEMO,
    RC_ACCEPTED,
    STATUS_DEMO,
    STATUS_MISSING,
    AnalysisCase,
    ExtractedValue,
    HiddenReserve,
    SourceDocument,
    empty_meta,
)

DEMO_TITLE = "Demofall adidas 2024 – hinterlegte Beispieldaten"
CSV_NAME = "adidas_2024_rohwerte.csv"
DEMO_DATASET = "bbk-2025-05-textil-ge50"


def _printed_pages(quelle: str, year: int) -> str:
    if year == 2022 and "2022 = GB 2023" in quelle:
        return "GB 2023, Vorjahresspalte"
    m = re.findall(r"S\.\s*([\d]+(?:\s*f\.)?(?:,\s*\d+)*)", quelle)
    return ", ".join(m) if m else ""


def build_demo_case() -> AnalysisCase:
    raw = resources.files("bilanzanalyse.demo").joinpath(CSV_NAME).read_bytes()
    doc_hash = hashlib.sha256(raw).hexdigest()
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines(), delimiter=";"))
    meta = empty_meta()
    for key, val in (("company", "adidas AG"), ("statement_type", "Konzernabschluss"), ("standard", "IFRS"),
                     ("fiscal_year", "2024"), ("comparison_years", "2023"), ("currency", "EUR"), ("unit", "Mio."),
                     ("pl_method", "Umsatzkostenverfahren")):
        meta[key].value, meta[key].source, meta[key].uncertain = val, "Demofall (hinterlegt)", False
    doc = SourceDocument("demo-csv", CSV_NAME, doc_hash, "hinterlegte Beispieldaten")
    case = AnalysisCase(case_id="demo-adidas-2024", doc_hash=doc_hash, filename=CSV_NAME, mode=MODE_DEMO, meta=meta,
                        documents=[doc], industry_dataset=DEMO_DATASET)
    reserves: dict[tuple[int, str], dict] = {}
    for row in rows:
        src_id = row["feld_id"]
        for year in (2022, 2023, 2024):
            cell = (row.get(str(year)) or "").strip()
            quelle = row["quelle"]
            if src_id.startswith("eurobond_"):
                if cell:
                    mat = "langfristig" if "_lang_" in src_id else "kurzfristig"
                    d = reserves.setdefault((year, mat), {})
                    d["book" if src_id.endswith("buchwert") else "fair"] = float(cell)
                    d["src"] = quelle
                continue
            if src_id == "umsatz_vorjahr":
                fid, fy = "umsatz", year - 1
            else:
                fid, fy = canonical_id(src_id), year
            fdef = FIELD_BY_ID.get(fid)
            if fdef is None:
                continue  # z. B. Erweiterungsfelder Z6/Z7 außerhalb des Katalogs
            existing = case.get(fid, fy)
            not_collected = year == 2022 and "2022 nicht erhoben" in quelle
            if existing is not None:
                if cell and existing.value_original is not None and float(cell) != existing.value_original:
                    existing.note += f" Abweichende Angabe in Zeile '{row['bezeichnung_excel']}': {cell}."
                continue
            if not cell and fid == "umsatz":
                continue  # Umsatz des Vorjahres wird über umsatz_vorjahr geführt
            unit = "Mio."
            if fdef.kind == KIND_PER_SHARE:
                unit = "EUR je Aktie"
            elif fdef.kind == KIND_COUNT:
                unit = "Mio. Stück"
            v = ExtractedValue(
                field_id=fid, fiscal_year=fy, stichtag=f"31.12.{fy}" if fdef.kind == KIND_STOCK else None,
                label_original=row["bezeichnung_excel"], currency="EUR", unit=unit,
                printed_page=_printed_pages(quelle, year) or None, evidence=f"Quelle laut Rohdaten-CSV: {quelle}",
                source="Demofall: adidas_2024_rohwerte.csv", source_doc_id=doc.doc_id, source_doc_hash=doc_hash,
                source_filename=CSV_NAME, status=STATUS_DEMO, availability=AV_VALUE,
            )
            if src_id == "umsatz_vorjahr":
                v.label_original = "Umsatzerlöse (Vorjahr, Zehnjahresübersicht)"
                v.note = "aus Spalte umsatz_vorjahr des Jahres " + str(year)
            if cell and not not_collected:
                v.value_original = float(cell)
                v.value_as_printed = cell.replace(".", ",")
            else:
                v.status, v.availability = STATUS_MISSING, AV_MISSING
                v.note = "in den hinterlegten Daten nicht erhoben" if not_collected else "kein Wert in den Rohdaten"
            case.values.append(v)
    for (year, mat), d in sorted(reserves.items()):
        if "book" in d and "fair" in d:
            case.hidden_reserves.append(HiddenReserve(
                rid=f"SR-{year}-{'L' if mat == 'langfristig' else 'K'}", year=year,
                label=f"Eurobond {mat} (Buchwert − beizulegender Zeitwert)", book_value=d["book"], fair_value=d["fair"],
                maturity=mat, evidence=d["src"], active=False,
                note="Erfasst, aber im Standardprofil nicht angesetzt (O-4). Ansetzen nur als bewusste Nutzerentscheidung."))
    order = {f.field_id: i for i, f in enumerate(FIELD_BY_ID.values())}
    case.values.sort(key=lambda v: (order.get(v.field_id, 999), -(v.fiscal_year or 0)))
    propose_standard_reclasses(case, Inputs(case), [2023, 2024], origin="Beispielzuordnung Demofall (Formelblatt/Excel)",
                               status=RC_ACCEPTED)
    for rc in case.reclassifications:
        rc.decision_note = "dokumentierte Beispielzuordnung des Demofalls"
    case.demo_info = {
        "titel": DEMO_TITLE,
        "rohdaten": f"{CSV_NAME} (SHA-256 {doc_hash[:16]}…)",
        "hinweis": "Werte mit gedruckten Seitenangaben des adidas-Geschäftsberichts 2024; keine PDF-Extraktion. "
                   "Umbuchungen und Branchenwahl sind dokumentierte Beispielzuordnungen; stille Reserven nicht angesetzt.",
    }
    case.messages.append(("info", f"{DEMO_TITLE} geladen – ohne API-Aufruf."))
    return case
