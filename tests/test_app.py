"""Gezielte technische Prüfungen (python -m unittest discover -s tests -v).

WICHTIG: Die KI-Antworten in diesen Tests sind SIMULIERT (FakeClient). Sie prüfen
die Verarbeitung der API-Antwort, nicht die Qualität einer echten Live-Extraktion.
Die simulierten Beträge wurden manuell aus dem PDF-Text des Henkel-Geschäftsberichts
2024 abgelesen. Die Henkel-PDFs liegen außerhalb des Repositorys; Tests, die sie
benötigen, werden übersprungen, wenn BILANZ_TEST_PDF_DIR nicht darauf zeigt.
"""
from __future__ import annotations

import io
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

from bilanzanalyse import metrics as mx
from bilanzanalyse import pipeline
from bilanzanalyse.extraction import ExtractionOut
from bilanzanalyse.models import (
    CHECK_FOUND,
    CHECK_NOT_FOUND,
    MODE_AI,
    MODE_FRAME_ONLY,
    STATUS_AUTO,
    STATUS_MANUAL,
    STATUS_MISSING,
    STATUS_UNCLEAR,
)
from bilanzanalyse.numbers import parse_number
from bilanzanalyse.pdf_export import build_pdf
from bilanzanalyse.pdf_reader import PdfProblem, read_pdf
from bilanzanalyse.testdata import build_test_case

PDF_DIR = Path(os.environ.get("BILANZ_TEST_PDF_DIR", Path(__file__).resolve().parents[3] / "Henkel"))
GB = PDF_DIR / "2024-geschaeftsbericht.pdf"
JA = PDF_DIR / "2024-jahresabschluss-henkel-ag-co-kgaa.pdf"


def _item(fid, year, label, printed, page, evidence):
    return {"field_id": fid, "fiscal_year": year, "label_original": label, "value_as_printed": printed,
            "unit_as_printed": "in Mio Euro", "pdf_page": page, "evidence": evidence, "note": ""}


def simulated_response() -> ExtractionOut:
    """SIMULIERTE API-Antwort (keine echte Modellausgabe)."""
    mv = lambda v, c=True: {"value": v, "confident": c}  # noqa: E731
    items = [
        _item("bilanzsumme", 2024, "Aktiva insgesamt", "35.267", 211, "Aktiva insgesamt 31.727 100,0 35.267 100,0"),
        _item("bilanzsumme", 2023, "Aktiva insgesamt", "31.727", 211, "Aktiva insgesamt 31.727 100,0 35.267 100,0"),
        _item("eigenkapital", 2024, "Eigenkapital", "21.822", 212, "Eigenkapital 19.999 63,0 21.822 61,9"),
        _item("eigenkapital", 2023, "Eigenkapital", "19.999", 212, "Eigenkapital 19.999 63,0 21.822 61,9"),
        _item("kurzfristige_vermoegenswerte", 2024, "Kurzfristige Vermögenswerte", "11.031", 211, "Kurzfristige Vermögenswerte 9.285 29,3 11.031 31,3"),
        _item("kurzfristige_schulden", 2024, "Kurzfristige Verbindlichkeiten", "9.089", 212, "Kurzfristige Verbindlichkeiten 7.756 24,4 9.089 25,8"),
        _item("umsatzerloese", 2024, "Umsatzerlöse", "21.586", 213, "Umsatzerlöse 24 21.514 100,0 21.586 100,0 0,3%"),
        _item("umsatzerloese", 2023, "Umsatzerlöse", "21.514", 213, "Umsatzerlöse 24 21.514 100,0 21.586 100,0 0,3%"),
        _item("operatives_ergebnis", 2024, "Betriebliches Ergebnis (EBIT)", "2.831", 213, "Betriebliches Ergebnis (EBIT) 2.011 9,3 2.831 13,1 40,8%"),
        _item("operativer_cashflow", 2024, "Cashflow aus laufender Geschäftstätigkeit", "3.120", 217, "Cashflow aus laufender Geschäftstätigkeit 3.255 3.120"),
        # absichtlich falsche Seite -> technische Fundstellenprüfung muss scheitern
        _item("operativer_cashflow", 2023, "Cashflow aus laufender Geschäftstätigkeit", "3.255", 213, "falsche Seite"),
    ]
    data = {
        "meta": {"company": mv("Henkel AG & Co. KGaA"), "statement_type": mv("Konzernabschluss"), "standard": mv("IFRS"),
                 "fiscal_year": 2024, "comparison_years": [2023], "currency": mv("EUR"), "unit": mv("Mio. Euro"),
                 "pl_method": mv("Umsatzkostenverfahren")},
        "items": items,
        "not_found": [{"field_id": "kurzfristige_schulden", "reason": "Simulierter Grund"}],
        "warnings": ["Vorjahr der Bilanz angepasst (simuliert)."],
    }
    return ExtractionOut.model_validate(data)


class FakeClient:
    """Ersetzt den Anthropic-Client; zählt Aufrufe."""

    def __init__(self):
        self.calls = 0
        outer = self

        class _Msgs:
            def parse(self, **kwargs):
                outer.calls += 1
                outer.last_kwargs = kwargs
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

    def test_rejects_corrupt_pdf(self):
        with self.assertRaises(PdfProblem):
            read_pdf(b"%PDF-1.7\n kaputt", "kaputt.pdf")

    def test_numbers(self):
        self.assertEqual(parse_number("35.267", "de"), 35267.0)
        self.assertEqual(parse_number("-1.052", "de"), -1052.0)
        self.assertEqual(parse_number("(1,234.5)", "en"), -1234.5)
        self.assertEqual(parse_number("–1.333", "de"), -1333.0)
        self.assertIsNone(parse_number("–", "de"))
        self.assertEqual(parse_number("3,13", "de"), 3.13)


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class HenkelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case, cls.doc = pipeline.new_case_from_pdf(GB.read_bytes(), GB.name)

    def test_frame_group_report(self):
        m = self.case.meta
        self.assertEqual(m["standard"].value, "IFRS")
        self.assertEqual(m["statement_type"].value, "Konzernabschluss")
        self.assertEqual(m["fiscal_year"].value, "2024")
        self.assertEqual(m["unit"].value, "Mio.")
        self.assertEqual(self.case.mode, MODE_FRAME_ONLY)
        self.assertEqual(self.doc.page_count, 396)
        for p in (211, 212, 213, 217):  # Konzernbilanz, GuV, Kapitalflussrechnung
            self.assertIn(p, self.case.selected_pages)
        self.assertEqual(self.doc.printed_label(211), "209")

    def test_single_entity_hgb_rejected(self):
        case, _ = pipeline.new_case_from_pdf(JA.read_bytes(), JA.name)
        self.assertEqual(case.meta["standard"].value, "HGB")
        ok, msg = pipeline.can_extract(case)
        self.assertFalse(ok)
        self.assertIn("HGB", msg)

    def test_no_api_key_no_call(self):
        case, doc = pipeline.new_case_from_pdf(GB.read_bytes(), GB.name)
        os.environ.pop("ANTHROPIC_API_KEY", None)
        self.assertFalse(pipeline.run_ai_extraction(case, doc))
        self.assertEqual(case.extraction_runs, 0)
        self.assertIn("ANTHROPIC_API_KEY", case.messages[-1][1])

    def test_simulated_ai_extraction_and_correction(self):
        case, doc = pipeline.new_case_from_pdf(GB.read_bytes(), GB.name)
        client = FakeClient()
        self.assertTrue(pipeline.run_ai_extraction(case, doc, client=client))
        self.assertEqual(client.calls, 1)
        self.assertEqual(case.mode, MODE_AI)
        sent = client.last_kwargs["messages"][0]["content"]
        self.assertIn('<seite pdf="211" gedruckt="209">', sent)

        bs = case.get("bilanzsumme", 2024)
        self.assertEqual(bs.value_original, 35267.0)
        self.assertEqual(bs.status, STATUS_AUTO)
        self.assertEqual(bs.evidence_check, CHECK_FOUND)
        self.assertEqual(bs.printed_page, "209")
        wrong = case.get("operativer_cashflow", 2023)
        self.assertEqual(wrong.evidence_check, CHECK_NOT_FOUND)
        self.assertEqual(wrong.status, STATUS_UNCLEAR)
        missing = case.get("operatives_ergebnis", 2023)
        self.assertEqual(missing.status, STATUS_MISSING)
        self.assertIsNone(missing.effective_value)  # Lücke, nicht 0
        self.assertEqual(case.get("kurzfristige_schulden", 2023).note, "Simulierter Grund")
        self.assertEqual(case.meta["unit"].value, "Mio.")

        from bilanzanalyse.state import apply_correction

        self.assertTrue(apply_correction(case, bs, 35000.0, "Test-Korrektur"))
        self.assertEqual(bs.status, STATUS_MANUAL)
        self.assertEqual(bs.value_original, 35267.0)
        self.assertEqual(bs.effective_value, 35000.0)
        text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(build_pdf(case))).pages)
        self.assertIn("35.000", text)
        self.assertIn("Test-Korrektur", text)
        self.assertIn("Henkel AG & Co. KGaA", text)
        self.assertIn("PDF-S. 211", text)
        # Korrektur zurücknehmen -> ursprünglicher Status
        apply_correction(case, wrong, 3255.0, "")
        apply_correction(case, wrong, None, "")
        self.assertEqual(wrong.status, STATUS_UNCLEAR)


class MetricsAndExportTests(unittest.TestCase):
    def test_placeholders_have_no_values(self):
        case = build_test_case()
        for m in mx.METRICS:
            res = mx.evaluate(m, case, 2025)
            self.assertIsNone(res.value)
            self.assertEqual(res.status, mx.NOT_DEFINED)

    def test_pdf_export_readable(self):
        case = build_test_case()
        data = build_pdf(case)
        self.assertTrue(data.startswith(b"%PDF"))
        reader = PdfReader(io.BytesIO(data))
        text = " ".join(" ".join(p.extract_text() for p in reader.pages).split())
        self.assertIn("TESTDATENSATZ", text)
        self.assertIn("Berechnungsregel noch nicht festgelegt", text)
        self.assertIn("nicht manuell geprüft", text)
        self.assertIn("nicht verfügbar", text)
        self.assertIn("Eigenkapitalquote", text)


class StreamlitSessionTests(unittest.TestCase):
    """AppTest: Seitenwechsel lösen keine KI-Extraktion aus, Daten bleiben erhalten, Sitzungen sind getrennt."""

    def test_navigation_keeps_data_and_does_not_call_api(self):
        from streamlit.testing.v1 import AppTest

        calls = {"n": 0}
        original = pipeline.call_model

        def counting(*a, **k):
            calls["n"] += 1
            raise AssertionError("call_model darf bei Navigation nicht aufgerufen werden")

        pipeline.call_model = counting
        try:
            at = AppTest.from_file("../app.py", default_timeout=60).run()
            self.assertFalse(at.exception)
            self.assertTrue(any("ANTHROPIC_API_KEY" in w.value for w in at.warning))
            at.button(key="btn_test").click().run()  # Testdatensatz laden
            case = at.session_state["analysis_case"]
            self.assertEqual(case.mode, "test")

            drv = AppTest.from_file("page_driver.py", default_timeout=60)
            drv.session_state["analysis_case"] = case
            for key in ["data", "prep", "overview", "metrics", "export", "report", "data"]:
                drv.session_state["_test_page"] = key
                drv.run()
                self.assertFalse(drv.exception, f"Fehler auf Seite {key}: {drv.exception}")
                self.assertIs(drv.session_state["analysis_case"], case)
            # Platzhalter statt Zahlen auf der Kennzahlenseite
            drv.session_state["_test_page"] = "metrics"
            drv.run()
            md = " ".join(m.value for m in drv.markdown)
            self.assertIn("Berechnungsregel noch nicht festgelegt", md)
            self.assertEqual(calls["n"], 0)

            other = AppTest.from_file("../app.py", default_timeout=60).run()
            self.assertNotIn("analysis_case", other.session_state)
        finally:
            pipeline.call_model = original


if __name__ == "__main__":
    unittest.main()
