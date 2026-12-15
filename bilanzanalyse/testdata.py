"""Ausdrücklich gekennzeichneter, SIMULIERTER Testdatensatz für technische Tests und Randfälle.

Die Zahlen sind frei gewählte runde Werte eines fiktiven Unternehmens. Sie stammen aus keinem
Geschäftsbericht und ersetzen nie stillschweigend die echte PDF-Extraktion. Einige Felder fehlen
absichtlich, damit „nicht berechenbar“ mit Grund sichtbar wird.
"""
from __future__ import annotations

import uuid

from .fields import FIELD_BY_ID, KIND_COUNT, KIND_PER_SHARE, KIND_STOCK, extraction_fields
from .models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    MODE_TEST,
    STATUS_AUTO,
    STATUS_MISSING,
    AnalysisCase,
    ExtractedValue,
    MetaField,
    empty_meta,
)

TEST_SOURCE = "Testdatensatz (simuliert)"

# fiktiv, Mio. EUR; 2024 = t−1, 2025 = t
VALUES = {
    "fluessige_mittel": {2025: 100, 2024: 80}, "kurzfr_finanzanlagen": {2025: 0, 2024: 0},
    "ford_lul": {2025: 150, 2024: 140}, "sonst_kurzfr_fin_vw": {2025: 20, 2024: 20},
    "ertragsteuerforderungen": {2025: 10, 2024: 10}, "sonst_kurzfr_vw": {2025: 20, 2024: 20},
    "vorraete": {2025: 200, 2024: 190}, "kurzfr_aktiva": {2025: 500, 2024: 460},
    "goodwill": {2025: 100, 2024: 100}, "sonst_immat_vw": {2025: 50, 2024: 55},
    "sachanlagen": {2025: 250, 2024: 240}, "langfr_finanzanlagen": {2025: 30, 2024: 30},
    "sonst_langfr_fin_vw": {2025: 10, 2024: 10}, "sonst_langfr_vw": {2025: 10, 2024: 10},
    "aktive_lat_steuern": {2025: 50, 2024: 45}, "langfr_aktiva": {2025: 500, 2024: 490},
    "bilanzsumme": {2025: 1000, 2024: 950},
    "eigenkapital": {2025: 400, 2024: 380}, "langfr_passiva": {2025: 300, 2024: 290},
    "kurzfr_passiva": {2025: 300, 2024: 280},
    "umsatz": {2025: 1200, 2024: 1100}, "lizenz_provision": {2025: 0, 2024: 0},
    "sonst_betr_ertraege": {2025: 20, 2024: 15}, "betriebsergebnis": {2025: 90, 2024: 80},
    "finanzertraege": {2025: 5, 2024: 4}, "finanzaufwendungen": {2025: 15, 2024: 14},
    "ergebnis_vor_steuern": {2025: 80, 2024: 70}, "jahresergebnis": {2025: 60, 2024: 52},
    "ergebnis_minderheiten": {2025: 2, 2024: 2},
    "zinsaufwand": {2025: 12}, "abschreibungen_netto": {2025: 40, 2024: 38},
    "dividendensumme": {2025: 20, 2024: 18},
}
NOT_SEPARATE = {"nutzungsrechte": "Sachanlagen"}
NOT_APPLICABLE = {"dividende_je_vorzugsaktie", "aktienanzahl_vorzug_mio", "zur_veraeusserung_vw",
                  "schulden_veraeusserung"}


def build_test_case() -> AnalysisCase:
    meta = empty_meta()
    preset = {"company": "Muster AG (fiktiv – Testdatensatz)", "statement_type": "Konzernabschluss", "standard": "IFRS",
              "fiscal_year": "2025", "comparison_years": "2024", "currency": "EUR", "unit": "Mio.",
              "pl_method": "Umsatzkostenverfahren"}
    for k, v in preset.items():
        meta[k] = MetaField(key=k, label=meta[k].label, value=v, source=TEST_SOURCE, uncertain=False,
                            note="Simulierte Angabe.")
    case = AnalysisCase(case_id="test-" + uuid.uuid4().hex[:8], doc_hash=None, filename="(kein PDF – Testdatensatz)",
                        mode=MODE_TEST, meta=meta)
    for f in extraction_fields():
        for year in (2025, 2024):
            val = VALUES.get(f.field_id, {}).get(year)
            unit = "EUR je Aktie" if f.kind == KIND_PER_SHARE else ("Mio. Stück" if f.kind == KIND_COUNT else "Mio.")
            v = ExtractedValue(field_id=f.field_id, fiscal_year=year,
                               stichtag=f"31.12.{year}" if f.kind == KIND_STOCK else None,
                               label_original=f.name + " (Test)", currency="EUR", unit=unit, source=TEST_SOURCE,
                               status=STATUS_AUTO)
            if val is not None:
                v.value_original = float(val)
                v.note = "Simulierter Wert."
            elif f.field_id in NOT_SEPARATE:
                v.availability, v.contained_in = AV_NOT_SEPARATE, NOT_SEPARATE[f.field_id]
                v.note = "Simuliert: nicht separat ausgewiesen."
            elif f.field_id in NOT_APPLICABLE:
                v.availability, v.note = AV_NOT_APPLICABLE, "Simuliert: nicht anwendbar."
            else:
                v.status, v.availability, v.label_original = STATUS_MISSING, AV_MISSING, None
                v.note = "Im Testdatensatz bewusst fehlend."
            case.values.append(v)
    assert all(fid in FIELD_BY_ID for fid in VALUES)
    case.messages.append(("warning", "TESTDATENSATZ geladen: simulierte Werte eines fiktiven Unternehmens."))
    return case
