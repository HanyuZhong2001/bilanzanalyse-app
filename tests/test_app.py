"""Gezielte Prüfungen (Start: .venv/bin/python -m unittest discover -s tests -v).

Drei Testarten (siehe docs/validierung.md):
1. Rechenkern: deterministische Randfälle (Nenner 0, negativer Nenner, fehlende Werte, Überlappung, Dividende).
2. Referenzvergleich: adidas 2024 gegen tests/fixtures/adidas_2024_referenzwerte.csv (Spalte
   „mit_stillen_reserven_wie_excel“, weil stille Reserven/Lasten seit der Vorgabe vom 18.12.2026 Pflicht sind; F4 als
   Jahresendwert) und Henkel 2024 nur für Kennzahlen mit gleicher Definition wie die Gruppen-Excel.
3. Extraktion: nur SIMULIERT (FakeClient) – prüft die Verarbeitung der API-Antwort, nicht die Qualität einer echten
   Live-Extraktion. Die Henkel-PDFs liegen außerhalb des Repositorys; Tests, die sie benötigen, werden übersprungen,
   wenn BILANZ_TEST_PDF_DIR nicht darauf zeigt.
"""
from __future__ import annotations

import csv
import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

from bilanzanalyse import pipeline
from bilanzanalyse.calc.engine import analyze, case_fingerprint
from bilanzanalyse.calc.inputs import Inputs
from bilanzanalyse.calc.structure import dividend_for, excel_round
from bilanzanalyse.case_io import ImportProblem, export_case, import_case
from bilanzanalyse.demo.builder import build_demo_case
from bilanzanalyse.extraction import ExtractionOut, merge_values
from bilanzanalyse.models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    CHECK_NOT_FOUND,
    CHECK_ROW,
    MODE_AI,
    MODE_DEMO,
    MODE_FRAME_ONLY,
    RC_ACCEPTED,
    RC_PROPOSED,
    STATUS_AUTO,
    STATUS_MANUAL,
    STATUS_MISSING,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    Reclassification,
)
from bilanzanalyse.numbers import parse_number
from bilanzanalyse.pdf_export import build_pdf
from bilanzanalyse.pdf_reader import PdfProblem, read_pdf
from bilanzanalyse.state import apply_correction
from bilanzanalyse.testdata import build_test_case

ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = Path(os.environ.get("BILANZ_TEST_PDF_DIR", ROOT.parents[1] / "Henkel"))
GB = PDF_DIR / "2024-geschaeftsbericht.pdf"
JA = PDF_DIR / "2024-jahresabschluss-henkel-ag-co-kgaa.pdf"
REF_CSV = ROOT / "tests" / "fixtures" / "adidas_2024_referenzwerte.csv"
REF_COL = "mit_stillen_reserven_wie_excel"

# Zuordnung Referenz-CSV -> App-Ergebnis
STRUCT_KEYS = {"av": "av", "uv": "uv", "summe_aktiva": "sbs", "ek": "ek", "langfr_fk": "langfr_fk",
               "kurzfr_fk": "kurzfr_fk", "fk": "fk", "summe_passiva": "sbs_passiva"}
METRIC_KEYS = {"F1": "eigenkapitalquote_bereinigt", "F2": "liquiditaet_2_formelblatt",
               "F3": "schuldentilgungsfaehigkeit", "F4": "kundenziel", "F5": "anlagedeckung",
               "E1": "umsatzveraenderung", "E2": "zinsaufwandsquote", "E3": "gesamtkapitalrentabilitaet",
               "E4": "umsatzrentabilitaet_vereinfacht", "E5": "umsatzrentabilitaet_bereinigt", "ROI": "roi"}


def load_reference() -> list[dict]:
    with REF_CSV.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


# --------------------------------------------------------------------------- Hilfen für synthetische Fälle
def make_case(values: dict, case_id="synth", company="Synthetik AG", na=(), not_sep=()) -> AnalysisCase:
    """values: {(field_id, jahr): betrag}. na/not_sep: Felder, die in allen Jahren nicht anwendbar/nicht separat sind."""
    case = AnalysisCase(case_id=case_id, doc_hash=None, filename=f"{case_id}.csv", mode="test")
    for k, v in (("company", company), ("statement_type", "Konzernabschluss"), ("standard", "IFRS"),
                 ("currency", "EUR"), ("unit", "Mio."), ("pl_method", "Umsatzkostenverfahren")):
        case.meta[k].value = v
    years = sorted({y for _, y in values})
    case.meta["fiscal_year"].value = str(years[-1])
    for (fid, y), amount in values.items():
        case.values.append(ExtractedValue(fid, y, value_original=float(amount), value_as_printed=str(amount),
                                          currency="EUR", unit="Mio.", status=STATUS_MANUAL, source="Testfall"))
    for fid in na:
        for y in years:
            case.values.append(ExtractedValue(fid, y, availability=AV_NOT_APPLICABLE, status=STATUS_MANUAL))
    for fid in not_sep:
        for y in years:
            case.values.append(ExtractedValue(fid, y, availability=AV_NOT_SEPARATE, status=STATUS_MANUAL,
                                              contained_in="Sammelposition"))
    return case


def henkel_case() -> AnalysisCase:
    """Henkel-Konzern 2023/2024, berichtete IFRS-Werte (Mio. EUR) aus GB 2024 S. 209–211 (gedruckt),
    übernommen aus der Gruppen-Excel „Henkel_Bilanzanalyse_2024.xlsx“ (Blätter Bilanz/GuV, Ausschüttung S. 346).
    Synthetischer Testfall ohne PDF-Extraktion."""
    raw = {
        "goodwill": (13602, 14992), "sonst_immat_vw": (3381, 3789), "sachanlagen": (3736, 3802),
        "sonst_langfr_fin_vw": (275, 232), "aktive_lat_steuern": (1178, 1115), "sonst_langfr_vw": (272, 305),
        "langfr_aktiva": (22443, 24235), "vorraete": (2445, 2568), "ford_lul": (3470, 3530),
        "sonst_kurzfr_fin_vw": (552, 1138), "ertragsteuerforderungen": (266, 287), "sonst_kurzfr_vw": (500, 451),
        "fluessige_mittel": (1951, 2889), "zur_veraeusserung_vw": (100, 168), "kurzfr_aktiva": (9285, 11031),
        "bilanzsumme": (31727, 35267), "eigenkapital": (19999, 21822), "langfr_passiva": (3972, 4356),
        "pensionsrueckstellungen": (535, 569), "kurzfr_passiva": (7756, 9089), "kurzfr_rueckstellungen": (2230, 2165),
        "verb_lul": (4075, 4241), "umsatz": (21514, 21586), "sonst_betr_ertraege": (127, 111),
        "umsatzkosten": (-11853, -10765), "vertriebskosten": (-5764, -6132), "fue_kosten": (-587, -634),
        "verwaltungskosten": (-1102, -1176), "sonst_betr_aufwendungen": (-324, -159), "betriebsergebnis": (2011, 2831),
        "finanzergebnis": (-122, -108), "zinsaufwand": (106, 113), "ergebnis_vor_steuern": (1888, 2723),
        "ertragsteuern": (-549, -691), "jahresergebnis": (1340, 2032), "ergebnis_minderheiten": (22, 25),
        "dividendensumme": (771, 850),
    }
    vals = {}
    for fid, (v23, v24) in raw.items():
        vals[(fid, 2023)], vals[(fid, 2024)] = v23, v24
    return make_case(vals, "henkel-synth", "Henkel AG & Co. KGaA",
                     na=("langfr_finanzanlagen", "kurzfr_finanzanlagen", "ergebnis_aufgegeben"),
                     not_sep=("nutzungsrechte", "lizenz_provision"))


# --------------------------------------------------------------------------- 2. Referenzvergleich adidas
class AdidasReferenceTests(unittest.TestCase):
    """Demofall adidas über denselben Rechenkern gegen die Referenz-CSV (mit stillen Reserven wie die Excel)."""

    @classmethod
    def setUpClass(cls):
        cls.case = build_demo_case()
        cls.res = analyze(cls.case)
        cls.rows = load_reference()

    def test_structure_balance(self):
        n = 0
        for row in self.rows:
            if not row["id"].startswith("SB_"):
                continue
            y, exp = int(row["jahr"]), float(row[REF_COL])
            got = getattr(self.res.structures[y], STRUCT_KEYS[row["kennzahl"]])
            self.assertIsNotNone(got, row)
            self.assertLessEqual(abs(got - exp), 1.0, f"{row['kennzahl']} {y}: {got} vs {exp}")
            n += 1
        self.assertEqual(n, 16)

    def test_split_pots(self):
        n = 0
        for row in self.rows:
            y = int(row["jahr"])
            exp = float(row[REF_COL])
            if row["id"] in ("GuV_A", "GuV_B", "GuV_C", "GuV_D"):
                self.assertLessEqual(abs(self.res.splits[y].pots[row["kennzahl"]] - exp), 1.0, row)
                n += 1
            if row["id"] in ("GuV_betriebsleistung", "GuV_betriebsaufwand"):
                self.assertLessEqual(abs(getattr(self.res.splits[y], row["kennzahl"]) - exp), 1.0, row)
                n += 1
        self.assertEqual(n, 12)

    def test_core_metrics(self):
        n = 0
        for row in self.rows:
            if row["id"] not in METRIC_KEYS or row["id"] == "F4":  # F4 der Referenz ist ein Durchschnittswert
                continue
            y, exp = int(row["jahr"]), float(row[REF_COL])
            m = self.res.metric(METRIC_KEYS[row["id"]], y)
            self.assertTrue(m.available, f"{row['id']} {y}: {m.reason}")
            self.assertAlmostEqual(m.value, exp, delta=5e-6, msg=f"{row['id']} {y}")
            n += 1
        self.assertEqual(n, 20)

    def test_f4_year_end_value(self):
        """Vorgabe 18.12.2026: Kundenziel mit Jahresendwert, kein Durchschnitt."""
        for y, ford, ums in ((2023, 1906, 21427), (2024, 2413, 23683)):
            m = self.res.metric("kundenziel", y)
            self.assertTrue(m.available, m.reason)
            self.assertAlmostEqual(m.value, ford / ums, delta=1e-9)
        self.assertEqual(round(self.res.metric("kundenziel", 2024).value * 100, 2), 10.19)
        from bilanzanalyse.calc.ratios import METRIC_BY_ID

        self.assertNotIn("kundenziel_durchschnitt", METRIC_BY_ID)
        self.assertNotIn("liquiditaet_2_bbk_naehe", METRIC_BY_ID)
        self.assertEqual([m.code for m in METRIC_BY_ID.values()].count("F2"), 1)

    def test_hidden_reserves_mandatory(self):
        s = self.res.structures[2024]
        self.assertEqual(s.reserves_long, 147.0)   # 1889 − 1742
        self.assertEqual(s.reserves_short, -3.0)   # 499 − 502 (stille Last)
        self.assertIn("Finanzielle Vermögenswerte (fortgeführte AK)", s.reserves_open)  # keine Angaben -> vorläufig

    def test_all_controls_fulfilled(self):
        bad = [c.name for c in self.res.all_controls() if c.state == "nicht erfüllt"]
        self.assertEqual(bad, [])

    def test_targets_from_assignment(self):
        s, sp = self.res.structures[2024], self.res.splits[2024]
        self.assertEqual(round(s.sbs), 18108)
        self.assertEqual(round(s.ek), 3039)        # 2895 + stille Reserven Anleihen 147 − 3
        self.assertEqual([round(sp.pots[p]) for p in "ABCD"], [1124, -216, -52, 265])
        self.assertEqual(round(self.res.metric("eigenkapitalquote_bereinigt", 2024).value * 100, 2), 16.78)
        self.assertEqual(round(self.res.metric("roi", 2024).value * 100, 2), 6.21)

    def test_planned_metrics_only_in_catalog(self):
        from bilanzanalyse.calc.ratios import METRIC_BY_ID, PLANNED

        codes = [c for c, _, _ in PLANNED]
        for c in ("F6", "F10", "E6", "E8", "Z1", "Z12"):
            self.assertIn(c, codes)
            self.assertFalse(any(m.code == c for m in METRIC_BY_ID.values()))

    def test_deterministic(self):
        r2 = analyze(build_demo_case())
        for mid in METRIC_KEYS.values():
            self.assertEqual(self.res.metric(mid, 2024).value, r2.metric(mid, 2024).value)


# --------------------------------------------------------------------------- 2. Referenzvergleich Henkel
class HenkelReferenceTests(unittest.TestCase):
    """Henkel 2024 – nur Größen mit gleicher Definition wie die Gruppen-Excel werden verglichen."""

    @classmethod
    def setUpClass(cls):
        cls.res = analyze(henkel_case())

    def test_structure(self):
        s = self.res.structures[2024]
        self.assertEqual(round(s.av), 8128)           # Excel 8129: +1 Rundungsausgleich auf Sachanlagen
        self.assertEqual(round(s.uv), 11031)
        self.assertEqual(round(s.sbs), 19159)
        self.assertEqual(round(s.ek), 4840)           # Excel 4954 = 4840 + stille Reserven Anleihen 114 (hier nicht erfasst)
        self.assertTrue(s.reserves_open)              # fehlende Angaben -> nicht ermittelbar, nicht 0
        self.assertEqual(round(s.langfr_fk), 4356)
        self.assertEqual(round(s.kurzfr_fk), 9964)
        self.assertEqual(round(s.sbs_passiva), 19160)

    def test_same_definition_metrics(self):
        excel = {"umsatzveraenderung": 1.003346657990146, "zinsaufwandsquote": 0.00523487445566571,
                 "umsatzrentabilitaet_vereinfacht": 0.12614657648475863, "kundenziel": 0.16353191883628276}
        for mid, exp in excel.items():
            m = self.res.metric(mid, 2024)
            self.assertTrue(m.available, f"{mid}: {m.reason}")
            self.assertAlmostEqual(m.value, exp, delta=1e-6, msg=mid)
        # E3: Excel-Nenner 19160 (Rundungsausgleich), App-Nenner 19159 -> Differenz < 0,01 PP
        self.assertAlmostEqual(self.res.metric("gesamtkapitalrentabilitaet", 2024).value, 0.11195198329853862,
                               delta=1e-4)

    def test_missing_input_is_reported(self):
        f3 = self.res.metric("schuldentilgungsfaehigkeit", 2024)
        self.assertFalse(f3.available)
        self.assertIn("nicht berechenbar", f3.reason)
        e1 = self.res.metric("umsatzveraenderung", 2023)  # Umsatz 2022 nicht erfasst
        self.assertFalse(e1.available)

    def test_split_control(self):
        sp = self.res.splits[2024]
        self.assertEqual(sp.pots["A"], 2831)
        self.assertEqual(sp.pots["B"], -108)
        ctrl = [c for c in sp.controls if c.name.startswith("A + B + C + D")]
        self.assertTrue(ctrl and ctrl[0].ok)


# --------------------------------------------------------------------------- 1. Rechenkern: Randfälle
def _set(case: AnalysisCase, fid: str, year: int, value):
    v = case.get(fid, year)
    if v is None:
        case.values.append(ExtractedValue(fid, year, value_original=value, status=STATUS_MANUAL))
        return
    v.value_original = value
    if value is None:
        v.availability, v.status = AV_MISSING, STATUS_MISSING


class EdgeCaseTests(unittest.TestCase):
    def test_zero_denominator(self):
        case = henkel_case()
        _set(case, "umsatz", 2024, 0.0)
        m = analyze(case).metric("zinsaufwandsquote", 2024)
        self.assertFalse(m.available)
        self.assertIsNone(m.value)
        self.assertIn("nicht berechenbar", m.reason)

    def test_negative_denominator_not_interpretable(self):
        case = henkel_case()
        _set(case, "abschreibungen_netto", 2024, 800.0)
        _set(case, "fluessige_mittel", 2024, 20000.0)  # Cash > FK -> Nenner (FK − flüssige Mittel) negativ
        _set(case, "kurzfr_aktiva", 2024, 11031 - 2889 + 20000.0)
        _set(case, "bilanzsumme", 2024, 35267 - 2889 + 20000.0)
        m = analyze(case).metric("schuldentilgungsfaehigkeit", 2024)
        self.assertTrue(m.available, m.reason)
        self.assertFalse(m.interpretable)
        self.assertIn("negativ", m.interpretation_note)

    def test_missing_is_not_zero(self):
        case = henkel_case()
        _set(case, "zinsaufwand", 2024, None)
        m = analyze(case).metric("zinsaufwandsquote", 2024)
        self.assertFalse(m.available)
        self.assertIn("fehlende Eingänge", m.reason)

    def test_overlap_group_counts_once(self):
        case = henkel_case()
        for rid in ("U-1", "U-2"):
            case.reclassifications.append(Reclassification(rid, 2024, "Restrukturierung", "A", "C", "aufwand",
                                                           amount=-50.0, status=RC_ACCEPTED, overlap_group="G1"))
        sp = analyze(case).splits[2024]
        self.assertEqual(sp.pots["C"], -50.0)
        self.assertEqual(sp.pots["A"], 2881.0)
        self.assertEqual(sum(sp.pots.values()), 2723.0)  # Summe A+B+C+D unverändert
        self.assertEqual(sum(1 for e in sp.entries if e.applied), 1)

    def test_proposed_reclass_has_no_effect_and_marks_provisional(self):
        case = henkel_case()
        case.reclassifications.append(Reclassification("U-9", 2024, "Abgangsgewinn", "A", "C", "ertrag", amount=11.0,
                                                       status=RC_PROPOSED))
        res = analyze(case)
        self.assertEqual(res.splits[2024].pots["A"], 2831)
        self.assertEqual(res.open_reclass_count(), 1)
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(build_pdf(case, res))).pages).split())
        self.assertIn("VORLÄUFIG", text)

    def test_reclass_from_b_is_method_deviation(self):
        case = henkel_case()
        case.reclassifications.append(Reclassification("U-B", 2024, "IAS 29", "B", "D", "finanz", amount=-46.0,
                                                       status=RC_ACCEPTED))
        sp = analyze(case).splits[2024]
        self.assertTrue(any("Methodenabweichung" in d for d in sp.deviations))
        self.assertEqual(sum(sp.pots.values()), 2723.0)

    def test_dividend_fallback_rounding(self):
        case = make_case({("dividende_je_aktie", 2024): 2.0, ("aktienanzahl_mio", 2024): 178.55})
        case.get("dividende_je_aktie", 2024).unit = "EUR je Aktie"
        case.get("aktienanzahl_mio", 2024).unit = "Mio. Stück"
        self.assertIsNone(dividend_for(Inputs(make_case({("dividende_je_aktie", 2024): 2.0,
                                                         ("aktienanzahl_mio", 2024): 178.55})), 2024).value)
        case.values.append(ExtractedValue("dividendensumme", 2024, availability=AV_MISSING, status=STATUS_MISSING))
        d = dividend_for(Inputs(case), 2024)
        self.assertEqual(d.value, 357.0)  # 357,1 -> 357
        self.assertEqual(excel_round(2.5), 3)
        self.assertEqual(excel_round(-2.5), -3)

    def test_restatement_merge_keeps_current_value(self):
        case = henkel_case()
        prev = ExtractedValue("umsatz", 2023, value_original=21000.0, value_as_printed="21.000", pdf_page=5,
                              source_filename="gb2023.pdf")
        msgs = merge_values(case, [prev], primary=False)
        self.assertEqual(case.get("umsatz", 2023).value_original, 21514)
        self.assertTrue(msgs and "Restatement" in msgs[0])

    def test_correction_keeps_original_and_changes_result(self):
        case = henkel_case()
        fp = case_fingerprint(case)
        v = case.get("umsatz", 2024)
        self.assertTrue(apply_correction(case, v, 21000.0, "Test"))
        self.assertEqual(v.value_original, 21586)
        self.assertEqual(v.effective_value, 21000.0)
        self.assertTrue(case.change_log)
        self.assertNotEqual(case_fingerprint(case), fp)


# --------------------------------------------------------------------------- Export / Import / Bericht
class ExportTests(unittest.TestCase):
    def test_pdf_demo_complete(self):
        case = build_demo_case()
        data = build_pdf(case, analyze(case))
        self.assertTrue(data.startswith(b"%PDF"))
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages).split())
        for needle in ("Demofall adidas 2024", "Strukturbilanz", "Erfolgsspaltung", "Umbuchungsregister",
                       "ROI-Kennzahlensystem", "Branchenvergleich", "Rohdaten mit Quellen", "kein Kreditvotum",
                       "Überleitung", "Würdigung", "16,78 %", "6,21 %", "Prozentpunkte", "Größe",
                       "Stille Reserven und Lasten", "Methodik und bewusste Entscheidungen", "Vier-Augen-Prinzip",
                       "Jahresendwerte", "In Alltagssprache"):
            self.assertIn(needle, text)
        for bad in ("↑", "↓", "⚠", "■", "O-4", "O-7", "OP-F"):
            self.assertNotIn(bad, text)

    def test_pdf_test_dataset(self):
        data = build_pdf(build_test_case())
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages).split())
        self.assertIn("SIMULIERTER TESTDATENSATZ", text)
        self.assertIn("nicht berechenbar", text)

    def test_json_roundtrip(self):
        case = build_demo_case()
        data = export_case(case)
        back = import_case(data)
        self.assertEqual(back.mode, "import")  # Herkunft wird als Import gekennzeichnet
        self.assertTrue(back.is_demo)   # Demo-Kennzeichen bleibt nach der Übergabe erhalten
        self.assertAlmostEqual(analyze(back).metric("roi", 2024).value, analyze(case).metric("roi", 2024).value)

    def test_import_rejects_secrets(self):
        payload = json.loads(export_case(build_test_case()))
        payload["api_key"] = "x"
        with self.assertRaises(ImportProblem):
            import_case(json.dumps(payload).encode())

    def test_prompt_contains_no_reference_values(self):
        prompt = (ROOT / "bilanzanalyse" / "prompts" / "extraction_v2.txt").read_text(encoding="utf-8")
        for ref in ("18108", "18.108", "2895", "2.895", "1124", "1.124", "adidas"):
            self.assertNotIn(ref, prompt)


# --------------------------------------------------------------------------- 3. Extraktion (simuliert)
def _item(fid, year, label, printed, page, evidence, availability="wert"):
    return {"field_id": fid, "fiscal_year": year, "availability": availability, "label_original": label,
            "value_as_printed": printed, "unit_as_printed": "in Mio. Euro", "contained_in": "", "restated": False,
            "pdf_page": page, "evidence": evidence, "note": ""}


def simulated_response() -> ExtractionOut:
    """SIMULIERTE API-Antwort (keine echte Modellausgabe); Beträge manuell aus dem PDF-Text abgelesen."""
    mv = lambda v, c=True: {"value": v, "confident": c}  # noqa: E731
    items = [
        _item("bilanzsumme", 2024, "Aktiva insgesamt", "35.267", 211, "Aktiva insgesamt 31.727 100,0 35.267 100,0"),
        _item("bilanzsumme", 2023, "Aktiva insgesamt", "31.727", 211, "Aktiva insgesamt 31.727 100,0 35.267 100,0"),
        _item("eigenkapital", 2024, "Eigenkapital", "21.822", 212, "Eigenkapital 19.999 63,0 21.822 61,9"),
        _item("umsatz", 2024, "Umsatzerlöse", "21.586", 213, "Umsatzerlöse 24 21.514 100,0 21.586 100,0 0,3%"),
        _item("nutzungsrechte", 2024, "Sachanlagen", "", 211, "", availability="nicht_separat"),
        # absichtlich falsche Seite -> technische Fundstellenprüfung muss scheitern
        _item("operativer_cashflow", 2023, "Cashflow aus laufender Geschäftstätigkeit", "3.255", 213, "falsche Seite"),
    ]
    data = {
        "meta": {"company": mv("Henkel AG & Co. KGaA"), "statement_type": mv("Konzernabschluss"), "standard": mv("IFRS"),
                 "fiscal_year": 2024, "comparison_years": [2023], "currency": mv("EUR"), "unit": mv("Mio."),
                 "pl_method": mv("Umsatzkostenverfahren")},
        "items": items,
        "not_found": [{"field_id": "kurzfr_rueckstellungen", "reason": "Simulierter Grund"}],
        "warnings": [],
    }
    return ExtractionOut.model_validate(data)


class FakeClient:
    """Ersetzt den Anthropic-Client; zählt Aufrufe."""

    def __init__(self):
        self.calls = 0
        self.contents: list[str] = []
        outer = self

        class _Msgs:
            def parse(self, **kwargs):
                outer.calls += 1
                outer.contents.append(kwargs["messages"][0]["content"])
                return SimpleNamespace(stop_reason="end_turn", parsed_output=simulated_response(),
                                       model=kwargs["model"], usage=SimpleNamespace(input_tokens=1, output_tokens=1))

        self.messages = _Msgs()
        self.beta = SimpleNamespace(messages=_Msgs())


def blank_pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for _ in range(3):
        c.showPage()
    c.save()
    return buf.getvalue()


class PdfInputTests(unittest.TestCase):
    def test_rejects_non_pdf(self):
        with self.assertRaises(PdfProblem):
            read_pdf(b"Das ist kein PDF", "x.pdf")

    def test_rejects_textless_pdf(self):
        with self.assertRaisesRegex(PdfProblem, "OCR"):
            read_pdf(blank_pdf(), "scan.pdf")

    def test_numbers(self):
        self.assertEqual(parse_number("35.267", "de"), 35267.0)
        self.assertEqual(parse_number("(1,234.5)", "en"), -1234.5)
        self.assertEqual(parse_number("–1.333", "de"), -1333.0)
        self.assertIsNone(parse_number("–", "de"))


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class HenkelPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bytes = GB.read_bytes()
        cls.case, cls.doc = pipeline.new_case_from_pdf(cls.bytes, GB.name)

    def test_frame_group_report(self):
        m = self.case.meta
        self.assertEqual(m["standard"].value, "IFRS")
        self.assertEqual(m["statement_type"].value, "Konzernabschluss")
        self.assertEqual(m["fiscal_year"].value, "2024")
        self.assertEqual(self.case.mode, MODE_FRAME_ONLY)
        for p in (211, 212, 213):
            self.assertIn(p, self.case.selected_pages)

    def test_single_entity_hgb_rejected(self):
        case, _ = pipeline.new_case_from_pdf(JA.read_bytes(), JA.name)
        self.assertEqual(case.meta["standard"].value, "HGB")
        ok, _msg = pipeline.can_extract(case)
        self.assertFalse(ok)

    def test_no_api_key_no_call_no_demo_data(self):
        from bilanzanalyse import config

        case, doc = pipeline.new_case_from_pdf(self.bytes, GB.name)
        saved = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            if config.api_key():
                self.skipTest("API-Schlüssel in lokaler Secret-Konfiguration vorhanden")
            self.assertFalse(pipeline.run_ai_extraction(case, doc))
            self.assertEqual(case.values, [])
        finally:
            if saved:
                os.environ["ANTHROPIC_API_KEY"] = saved

    def test_simulated_extraction_cache_and_checks(self):
        case, doc = pipeline.new_case_from_pdf(self.bytes, GB.name)
        client, cache = FakeClient(), {}
        self.assertTrue(pipeline.run_ai_extraction(case, doc, client=client, cache=cache))
        calls = client.calls
        self.assertGreaterEqual(calls, 1)
        self.assertEqual(case.mode, MODE_AI)
        self.assertIn('<seite pdf="211"', client.contents[0])
        bs = case.get("bilanzsumme", 2024)
        self.assertEqual(bs.value_original, 35267.0)
        self.assertEqual(bs.status, STATUS_AUTO)
        self.assertEqual(bs.evidence_check, CHECK_ROW)
        wrong = case.get("operativer_cashflow", 2023)
        self.assertEqual(wrong.evidence_check, CHECK_NOT_FOUND)
        self.assertEqual(wrong.status, STATUS_UNCLEAR)
        self.assertEqual(case.get("nutzungsrechte", 2024).availability, AV_NOT_SEPARATE)
        miss = case.get("kurzfr_rueckstellungen", 2024)
        self.assertEqual(miss.availability, AV_MISSING)
        self.assertIsNone(miss.effective_value)
        # Cache: zweiter Lauf ohne neuen API-Aufruf
        case2, _ = pipeline.new_case_from_pdf(self.bytes, GB.name)
        self.assertTrue(pipeline.run_ai_extraction(case2, doc, client=client, cache=cache))
        self.assertEqual(client.calls, calls)


# --------------------------------------------------------------------------- Streamlit-Sitzung
class StreamlitSessionTests(unittest.TestCase):
    def test_no_demo_without_button_and_case_survives_reruns(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        self.assertFalse(at.exception)
        self.assertNotIn("analysis_case", at.session_state)  # kein automatischer Demofall
        self.assertTrue(any("Keine Analyse geladen" in m.value for m in at.info))
        # eigener (nicht-Demo-)Fall bleibt über weitere Durchläufe erhalten (Seitenwechsel = Rerun derselben Sitzung)
        at.session_state["analysis_case"] = build_test_case()
        own = at.session_state["analysis_case"]
        for _ in range(3):
            at.run()
            self.assertFalse(at.exception)
            self.assertIs(at.session_state["analysis_case"], own)
            self.assertNotEqual(at.session_state["analysis_case"].mode, MODE_DEMO)
        # Demofall nur per Button
        at.button(key="btn_demo").click().run()
        self.assertEqual(at.session_state["analysis_case"].mode, MODE_DEMO)
        # zweite Sitzung unabhängig und leer
        other = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        self.assertNotIn("analysis_case", other.session_state)

    def test_all_pages_render_for_demo_and_own_case(self):
        from streamlit.testing.v1 import AppTest

        for case in (build_demo_case(), build_test_case()):
            drv = AppTest.from_file(str(ROOT / "tests" / "page_driver.py"), default_timeout=60)
            drv.session_state["analysis_case"] = case
            for key in ["report", "data", "structure", "split", "industry", "metrics", "roi", "qual", "review",
                        "export"]:
                drv.session_state["_test_page"] = key
                drv.run()
                self.assertFalse(drv.exception, f"Fehler auf Seite {key}: {drv.exception}")
                self.assertIs(drv.session_state["analysis_case"], case)

    def test_qual_entry_and_pdf_only_after_release(self):
        from streamlit.testing.v1 import AppTest

        case = build_test_case()
        drv = AppTest.from_file(str(ROOT / "tests" / "page_driver.py"), default_timeout=60)
        drv.session_state["analysis_case"] = case
        drv.session_state["_test_page"] = "qual"
        drv.run()
        drv.text_area[0].input("Eigenkapitalquote gestiegen.")
        next(b for b in drv.button if b.label == "Eintrag hinzufügen").click()
        drv.run()
        self.assertFalse(drv.exception)
        self.assertEqual(case.qualitative["bewertung"][0]["Aussage"], "Eigenkapitalquote gestiegen.")
        drv.session_state["_test_page"] = "export"
        drv.run()
        self.assertFalse(drv.exception)
        self.assertTrue(any("nach der Freigabe" in m.value for m in drv.info))


# --------------------------------------------------------------------------- Ablauf und Pflichtregeln
def _ready_case():
    """Testdatensatz, der die Schritte 1–4 erfüllt."""
    from bilanzanalyse.workflow import confirm_values, values_to_confirm

    case = build_test_case()
    confirm_values(case, values_to_confirm(case), "Anna")
    for rc in case.reclassifications:
        rc.status = RC_ACCEPTED
    case.industry_confirmed = True
    case.qualitative["bewertung"] = [{"Aussage": "Bewertung", "Status": "Bewertung"}]
    case.workflow.editor = "Anna"
    from bilanzanalyse.workflow import data_gaps, set_gap_reasons

    gaps = data_gaps(case, analyze(case))
    set_gap_reasons(case, gaps, {g.key: "im Testdatensatz nicht enthalten" for g in gaps})
    return case


class WorkflowTests(unittest.TestCase):
    def test_four_eyes_release_and_reset(self):
        from bilanzanalyse import workflow as wf

        case = _ready_case()
        res = analyze(case)
        self.assertEqual(wf.ready_for_review(case, res), [])
        self.assertIsNone(wf.submit(case, res, "Anna"))
        checks = {k: True for k, _ in wf.checklist_items(case, res)}
        self.assertIn("identisch", wf.release(case, res, " anna ", checks))           # gleicher Name
        self.assertIn("Prüfliste", wf.release(case, res, "Ben", {**checks, "branche": False}))
        self.assertIn("akzeptieren", wf.release(case, res, "Ben", checks))
        self.assertIsNone(wf.release(case, res, "Ben", checks, accept_limits=True))
        self.assertEqual(case.workflow.status, "Testfreigabe (Testbetrieb)")   # simulierte Daten nie formell freigegeben
        self.assertFalse(wf.sync_release(case))
        apply_correction(case, case.get("umsatz", 2025), 1199.0, "Test")             # Änderung nach Freigabe
        self.assertTrue(wf.sync_release(case))
        self.assertEqual(case.workflow.status, "Entwurf")

    def test_query_back_and_incomplete_submit(self):
        from bilanzanalyse import workflow as wf

        case = build_test_case()
        res = analyze(case)
        self.assertIn("Noch nicht vollständig", wf.submit(case, res, "Anna"))
        case = _ready_case()
        res = analyze(case)
        wf.submit(case, res, "Anna")
        self.assertIn("formulieren", wf.send_back(case, "Ben", " "))
        self.assertIsNone(wf.send_back(case, "Ben", "Bitte Branche prüfen"))
        self.assertEqual(case.workflow.status, "Rückfrage")

    def test_frame_conflict_blocks(self):
        from bilanzanalyse.workflow import frame_blockers

        case = build_test_case()
        self.assertEqual(frame_blockers(case), [])
        pl = case.meta["pl_method"]
        pl.value, pl.uncertain, pl.note = "Gesamtkostenverfahren", True, "Heuristik: 'Umsatzkostenverfahren', KI: ..."
        self.assertTrue(any("GuV-Verfahren" in b for b in frame_blockers(case)))
        pl.confirmed = True
        self.assertEqual(frame_blockers(case), [])

    def test_reserves_not_applicable_vs_missing(self):
        case = henkel_case()
        for y in (2023, 2024):
            for fid in ("finverb_lang_buchwert", "finverb_lang_zeitwert"):
                case.values.append(ExtractedValue(fid, y, value_original={"finverb_lang_buchwert": 3000.0,
                                                                          "finverb_lang_zeitwert": 2886.0}[fid],
                                                  status=STATUS_MANUAL, unit="Mio.", currency="EUR"))
            for fid in ("finverb_kurz_buchwert", "finverb_kurz_zeitwert"):
                case.values.append(ExtractedValue(fid, y, availability=AV_NOT_SEPARATE, status=STATUS_MANUAL))
        res = analyze(case)
        s = res.structures[2024]
        self.assertEqual(s.reserves_long, 114.0)
        self.assertEqual(round(s.ek), 4954)                         # wie Henkel-Excel
        self.assertEqual(s.reserves_open, ["Finanzielle Vermögenswerte (fortgeführte AK)"])
        for y in (2023, 2024):
            for fid in ("finverm_ac_buchwert", "finverm_ac_zeitwert"):
                case.values.append(ExtractedValue(fid, y, availability=AV_NOT_APPLICABLE, status=STATUS_MANUAL,
                                                  note="IFRS 7.29: Buchwert ≈ Zeitwert"))
        s = analyze(case).structures[2024]
        self.assertEqual(s.reserves_open, [])
        self.assertFalse([c for c in s.controls if c.ok is False])

    def test_asset_reserve_increases_av_and_ek(self):
        case = henkel_case()
        for fid, v in (("finverm_ac_buchwert", 100.0), ("finverm_ac_zeitwert", 130.0)):
            case.values.append(ExtractedValue(fid, 2024, value_original=v, status=STATUS_MANUAL, unit="Mio.",
                                              currency="EUR"))
        base = analyze(henkel_case()).structures[2024]
        s = analyze(case).structures[2024]
        self.assertEqual(s.av - base.av, 30.0)
        self.assertEqual(s.ek - base.ek, 30.0)
        self.assertTrue(all(c.ok is not False for c in s.controls))

    def test_hyperinflation_rule_b_to_d(self):
        case = henkel_case()
        case.values.append(ExtractedValue("ergebnis_hyperinflation", 2024, value_original=-46.0, status=STATUS_MANUAL,
                                          unit="Mio.", currency="EUR"))
        from bilanzanalyse.calc.split import propose_standard_reclasses

        propose_standard_reclasses(case, Inputs(case), [2024])
        rc = next(r for r in case.reclassifications if r.rule == "R-D-HYPER")
        self.assertEqual((rc.from_pot, rc.to_pot, rc.status), ("B", "D", RC_PROPOSED))
        rc.status = RC_ACCEPTED
        sp = analyze(case).splits[2024]
        self.assertEqual(sp.pots["B"], -62.0)     # −108 + 46 (wie Henkel-Excel)
        self.assertEqual(sp.pots["D"], -46.0)
        self.assertEqual(sp.deviations, [])      # Standardregel, keine Methodenabweichung

    def test_b_uses_reported_financial_result(self):
        """Henkel: Zinserträge − Zinsaufwendungen (−12) ohne sonstiges Finanzergebnis (−96) ergab A+B+C+D ≠ EBT."""
        case = henkel_case()
        for fid, v23, v24 in (("finanzertraege", 73.0, 101.0), ("finanzaufwendungen", 106.0, 113.0),
                              ("finanzergebnis", -122.0, -108.0)):
            _set(case, fid, 2023, v23)
            _set(case, fid, 2024, v24)
        sp = analyze(case).splits[2024]
        self.assertEqual(sp.b_reported, -108.0)
        self.assertIn("Differenz -96", sp.b_source)
        ctl = [c for c in sp.controls if c.name.startswith("A + B")]
        self.assertTrue(ctl and ctl[0].ok)
        _set(case, "finanzergebnis", 2024, None)                    # ohne Saldo: Einzelwerte
        self.assertEqual(analyze(case).splits[2024].b_reported, -12.0)

    def test_goodwill_not_separate_is_provisional(self):
        from bilanzanalyse.workflow import provisional_reasons

        case = henkel_case()
        gw = case.get("goodwill", 2024)
        gw.value_original, gw.availability = None, AV_NOT_SEPARATE
        res = analyze(case)
        self.assertEqual(res.goodwill_open(), [2024])
        self.assertTrue(any("Goodwill" in r for r in provisional_reasons(case, res)))

    def test_industry_judgement_and_suggestion(self):
        from bilanzanalyse.industry import compare, suggest_dataset, year_note

        self.assertEqual(suggest_dataset("Beiersdorf AG", [])[0], "bbk-2026-05-chemie-ge50")
        self.assertEqual(suggest_dataset("Henkel AG & Co. KGaA", [])[0], "bbk-2026-05-chemie-ge50")
        self.assertIsNone(suggest_dataset("Muster Bank AG", ["Kreditgeschäft"])[0])
        res = analyze(build_demo_case())
        comps = {c.metric_id: c for c in compare(res, "bbk-2026-05-textil-ge50") if c.year == 2024}
        self.assertEqual(len([c for c in comps.values() if c.kennzahl == "F2"]), 1)
        self.assertEqual(comps["kundenziel"].judgement, "schlechter als die Branche")  # 10,19 % > Branche, Hypothese ↓
        self.assertIn("anderen Geschäftsjahr", year_note(res, "bbk-2026-05-textil-ge50"))

    def test_lay_sentence_uses_report_values(self):
        from bilanzanalyse.laientexte import GREEN, lay_view

        res = analyze(build_demo_case())
        lv = lay_view("eigenkapitalquote_bereinigt", res, "adidas AG")
        self.assertEqual(lv.tendency, "verbessert")
        self.assertEqual(lv.color, GREEN)
        self.assertIn("16,78 %", lv.sentence)
        self.assertIn("14,96 %", lv.sentence)


if __name__ == "__main__":
    unittest.main()


class TableImportTests(unittest.TestCase):
    """Optionaler Excel-/CSV-Import (Batch 5): gleiche Ergebnisse wie der Demofall, PDF-Weg unverändert."""

    def _demo_table(self) -> "pd.DataFrame":
        import pandas as pd
        from bilanzanalyse.table_import import template_frame

        demo = build_demo_case()
        df = template_frame((2023, 2024))
        for i, fid in enumerate(df["feld_id"]):
            for y in (2023, 2024):
                v = demo.get(fid, y)
                if v is not None and v.effective_value is not None:
                    df.loc[i, str(y)] = f"{v.effective_value:.3f}".replace(".", ",")
                    if v.unit == "Mio. Stück":
                        df.loc[i, "einheit"] = "Mio. Stück"
        return df

    def _check(self, case):
        from bilanzanalyse.models import MODE_TABLE, STATUS_TABLE

        self.assertEqual(case.mode, MODE_TABLE)
        self.assertTrue(any(v.status == STATUS_TABLE for v in case.values))
        self.assertEqual(case.meta["fiscal_year"].value, "2024")
        for key, val in (("company", "adidas AG"), ("standard", "IFRS"), ("statement_type", "Konzernabschluss"),
                         ("pl_method", "Umsatzkostenverfahren")):
            case.meta[key].value, case.meta[key].confirmed = val, True
        for k in ("fiscal_year", "currency", "unit"):
            case.meta[k].confirmed = True
        for rc in case.reclassifications:
            rc.status = RC_ACCEPTED
        ref, res = analyze(build_demo_case()), analyze(case)
        for mid in ref.metrics:
            a, b = ref.metric(mid, 2024), res.metric(mid, 2024)
            if a is not None and a.value is not None:
                self.assertAlmostEqual(a.value, b.value, places=9, msg=mid)

    def test_csv_roundtrip_matches_demo(self):
        from bilanzanalyse.table_import import import_table

        data = self._demo_table().to_csv(sep=";", index=False).encode("utf-8-sig")
        self._check(import_table(data, "werte.csv").case)

    def test_xlsx_roundtrip_and_cells(self):
        import io

        import pandas as pd
        from bilanzanalyse.table_import import TableProblem, import_table

        df = self._demo_table()
        df.loc[len(df)] = {"feld_id": "gibt_es_nicht", "2023": "1", "2024": "2"}
        buf = io.BytesIO()
        df.to_excel(buf, sheet_name="Werte", index=False)
        out = import_table(buf.getvalue(), "werte.xlsx")
        self.assertTrue(any("gibt_es_nicht" in w for w in out.warnings))
        self._check(out.case)
        small = "feld_id;2024;einheit\numsatz;1.234,5;Mio. EUR\ngoodwill;nicht separat;Mio. EUR\numsatzkosten;;Mio. EUR\n"
        c = import_table(small.encode(), "k.csv").case
        self.assertEqual(c.get("umsatz", 2024).value_original, 1234.5)
        self.assertEqual(c.get("goodwill", 2024).availability, AV_NOT_SEPARATE)
        self.assertIsNone(c.get("umsatzkosten", 2024).effective_value)          # leer = fehlt, nicht 0
        with self.assertRaises(TableProblem):
            import_table(b"a;b\n1;2\n", "x.csv")
