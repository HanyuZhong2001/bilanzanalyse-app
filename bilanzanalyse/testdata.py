"""Ausdrücklich gekennzeichneter, SIMULIERTER Testdatensatz für technische Tests.

Die Zahlen sind frei gewählte runde Beispielwerte eines fiktiven Unternehmens.
Sie stammen weder aus einem Geschäftsbericht noch aus den Referenz-Screenshots
und ersetzen nie stillschweigend die echte PDF-Extraktion.
"""
from __future__ import annotations

import uuid

from .models import (
    CHECK_NONE,
    FIELD_CATALOG,
    MODE_TEST,
    STATUS_AUTO,
    STATUS_MISSING,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    MetaField,
    empty_meta,
)

TEST_SOURCE = "Testdatensatz (simuliert)"

_VALUES = {  # field_id: {jahr: wert}  (fiktiv, Mio. EUR)
    "bilanzsumme": {2025: 1000.0, 2024: 900.0},
    "eigenkapital": {2025: 400.0, 2024: 380.0},
    "kurzfristige_vermoegenswerte": {2025: 350.0, 2024: 300.0},
    "kurzfristige_schulden": {2025: 250.0, 2024: 240.0},
    "umsatzerloese": {2025: 1200.0, 2024: 1100.0},
    "operatives_ergebnis": {2025: 90.0, 2024: 80.0},
    "operativer_cashflow": {2025: 110.0},  # Vorjahr absichtlich fehlend
}


def build_test_case() -> AnalysisCase:
    meta = empty_meta()
    preset = {
        "company": "Muster AG (fiktiv – Testdatensatz)",
        "statement_type": "Konzernabschluss",
        "standard": "IFRS",
        "fiscal_year": "2025",
        "comparison_years": "2024",
        "currency": "EUR",
        "unit": "Mio.",
        "pl_method": None,
    }
    for k, v in preset.items():
        meta[k] = MetaField(key=k, label=meta[k].label, value=v, source=TEST_SOURCE, uncertain=v is None,
                            note="Simulierte Angabe." if v else "Im Testdatensatz bewusst offen gelassen.")
    case = AnalysisCase(case_id="test-" + uuid.uuid4().hex[:8], doc_hash=None,
                        filename="(kein PDF – Testdatensatz)", mode=MODE_TEST, meta=meta)
    for f in FIELD_CATALOG:
        for year in (2025, 2024):
            val = _VALUES.get(f.field_id, {}).get(year)
            status = STATUS_AUTO if val is not None else STATUS_MISSING
            note = "Simulierter Wert." if val is not None else "Im Testdatensatz bewusst fehlend (Lückendarstellung)."
            if f.field_id == "operatives_ergebnis" and year == 2024:
                status, note = STATUS_UNCLEAR, "Simuliert als 'unklar' zur Darstellung des Status."
            case.values.append(ExtractedValue(
                field_id=f.field_id, fiscal_year=year, label_original=f.name + " (Test)" if val is not None else None,
                value_original=val, value_as_printed=None, currency="EUR", unit="Mio.", pdf_page=None,
                evidence=None, source=TEST_SOURCE, status=status, evidence_check=CHECK_NONE, note=note,
            ))
    case.messages.append(("warning", "TESTDATENSATZ geladen: simulierte Werte eines fiktiven Unternehmens, "
                                     "keine Extraktion aus einem PDF."))
    return case
