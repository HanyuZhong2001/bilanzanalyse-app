"""Gezielte Prüfungen (Start: .venv/bin/python -m unittest discover -s tests -v).

Drei Testarten (siehe docs/validierung.md):
1. Rechenkern: deterministische Randfälle (Nenner 0, negativer Nenner, fehlende Werte, Überlappung, Dividende).
2. Referenzvergleich: adidas 2024 gegen tests/fixtures/adidas_2024_referenzwerte.csv (Spalte „app_ohne_stille_reserven“)
   und Henkel 2024 nur für Kennzahlen mit gleicher Definition wie die Gruppen-Excel.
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

# Zuordnung Referenz-CSV -> App-Ergebnis
STRUCT_KEYS = {"av": "av", "uv": "uv", "summe_aktiva": "sbs", "ek": "ek", "langfr_fk": "langfr_fk",
               "kurzfr_fk": "kurzfr_fk", "fk": "fk", "summe_passiva": "sbs_passiva"}
METRIC_KEYS = {"F1": "eigenkapitalquote_bereinigt", "F2": "liquiditaet_2_formelblatt",
               "F3": "schuldentilgungsfaehigkeit", "F4": "kundenziel_durchschnitt", "F5": "anlagedeckung",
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
    """Demofall adidas über denselben Rechenkern gegen die Referenz-CSV (Spalte app_ohne_stille_reserven)."""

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
            y, exp = int(row["jahr"]), float(row["app_ohne_stille_reserven"])
            got = getattr(self.res.structures[y], STRUCT_KEYS[row["kennzahl"]])
            self.assertIsNotNone(got, row)
            self.assertLessEqual(abs(got - exp), 1.0, f"{row['kennzahl']} {y}: {got} vs {exp}")
            n += 1
        self.assertEqual(n, 16)

    def test_split_pots(self):
        n = 0
        for row in self.rows:
            y = int(row["jahr"])
            exp = float(row["app_ohne_stille_reserven"])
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
            if row["id"] not in METRIC_KEYS:
                continue
            y, exp = int(row["jahr"]), float(row["app_ohne_stille_reserven"])
            m = self.res.metric(METRIC_KEYS[row["id"]], y)
            self.assertTrue(m.available, f"{row['id']} {y}: {m.reason}")
            self.assertAlmostEqual(m.value, exp, delta=5e-6, msg=f"{row['id']} {y}")
            n += 1
        self.assertEqual(n, 22)

    def test_all_controls_fulfilled(self):
        bad = [c.name for c in self.res.all_controls() if c.state == "nicht erfüllt"]
        self.assertEqual(bad, [])

    def test_targets_from_assignment(self):
        s, sp = self.res.structures[2024], self.res.splits[2024]
        self.assertEqual(round(s.sbs), 18108)
        self.assertEqual(round(s.ek), 2895)
        self.assertEqual([round(sp.pots[p]) for p in "ABCD"], [1124, -216, -52, 265])
        self.assertEqual(round(self.res.metric("eigenkapitalquote_bereinigt", 2024).value * 100, 2), 15.99)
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
        self.assertEqual(round(s.ek), 4840)           # Excel 4954 = 4840 + stille Reserven Anleihen 114 (O-4)
        self.assertEqual(round(s.langfr_fk), 4356)
        self.assertEqual(round(s.kurzfr_fk), 9964)
        self.assertEqual(round(s.sbs_passiva), 19160)

    def test_same_definition_metrics(self):
        excel = {"umsatzveraenderung": 1.003346657990146, "zinsaufwandsquote": 0.00523487445566571,
                 "umsatzrentabilitaet_vereinfacht": 0.12614657648475863, "kundenziel_stichtag": 0.16353191883628276}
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
                       "Überleitung", "Würdigung", "15,99 %", "6,21 %", "Prozentpunkte", "Größe"):
            self.assertIn(needle, text)
        for bad in ("↑", "↓", "⚠", "■"):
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
        self.assertTrue(any("demo" in m[1] for m in back.messages))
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
    def test_demo_on_first_open_navigation_and_separation(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        self.assertFalse(at.exception)
        case = at.session_state["analysis_case"]
        self.assertEqual(case.mode, MODE_DEMO)
        self.assertTrue(any("Demofall adidas 2024 – hinterlegte Beispieldaten" in m.value for m in at.markdown))

        drv = AppTest.from_file(str(ROOT / "tests" / "page_driver.py"), default_timeout=60)
        drv.session_state["analysis_case"] = case
        for key in ["data", "structure", "split", "overview", "metrics", "roi", "industry", "qual", "export", "report"]:
            drv.session_state["_test_page"] = key
            drv.run()
            self.assertFalse(drv.exception, f"Fehler auf Seite {key}: {drv.exception}")
            self.assertIs(drv.session_state["analysis_case"], case)

        # Eigener Bericht: getrennter, leerer Fall (keine adidas-Werte)
        at.button(key="btn_own").click().run()
        self.assertFalse(at.exception)
        self.assertIsNone(at.session_state["analysis_case"] if "analysis_case" in at.session_state else None)
        # zweite Sitzung unabhängig
        other = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        self.assertEqual(other.session_state["analysis_case"].mode, MODE_DEMO)
        self.assertIsNot(other.session_state["analysis_case"], case)


if __name__ == "__main__":
    unittest.main()
