"""Regressionstests zum Team-Feedback (Dezember 2026): Import, Lücken, Testbetrieb, Freigabearten, Branche, PDF.

Alle Tests laufen lokal ohne API-Aufruf mit Demo-, Test- oder synthetischen Daten.
"""
import csv
import io
import json
import os
import sys
import unittest

from openpyxl import Workbook
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bilanzanalyse import completion
from bilanzanalyse import source_import as si
from bilanzanalyse import workflow as wf
from bilanzanalyse.calc.engine import analyze
from bilanzanalyse.calc.inputs import Inputs
from bilanzanalyse.case_io import export_case, import_case
from bilanzanalyse.demo.builder import build_demo_case
from bilanzanalyse.industry import active_dataset, compare
from bilanzanalyse.laientexte import lay_view
from bilanzanalyse.models import (
    AV_MISSING, AV_NOT_APPLICABLE, AV_NOT_SEPARATE, AV_VALUE, CONFIRM_SINGLE, CONFIRM_TEST, STATUS_MANUAL,
    WF_DRAFT, WF_LIMITED, WF_RELEASED, ExtractedValue,
)
from bilanzanalyse.pdf_export import build_pdf
from bilanzanalyse.summary import summary_lines

DRIVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page_driver.py")
DS = "bbk-2026-05-textil-ge50"
YEARS = (2024, 2023)
RESERVE = "reserve_verm_ac"


def put(case, fid, year, value, availability=AV_VALUE):
    v = case.get(fid, year)
    if v is None:
        v = ExtractedValue(field_id=fid, fiscal_year=year, label_original="", currency="EUR", unit="Mio.")
        case.values.append(v)
    v.value_original, v.availability, v.status = value, availability, STATUS_MANUAL
    v.value_as_printed = None if value is None else str(value)
    v.corrected_value = None
    return v


def prepared(mode=CONFIRM_SINGLE, complete=False):
    """Demofall mit erledigten Schritten 1–4; `complete` schließt die Datenlücke der Vermögenswerte."""
    case = build_demo_case()
    if complete:
        for y in YEARS:
            put(case, "finverm_ac_buchwert", y, 100.0)
            put(case, "finverm_ac_zeitwert", y, 90.0)
    wf.confirm_values(case, wf.values_to_confirm(case), "Anna", mode)
    case.industry_dataset, case.industry_confirmed = DS, True
    case.qualitative["bewertung"] = [{"Aussage": "Bewertung", "Status": "Bewertung"}]
    case.workflow.editor = "Anna"
    return case, analyze(case)


def explain(case, res):
    gaps = wf.data_gaps(case, res)
    wf.set_gap_reasons(case, gaps, {g.key: "Im Bericht nicht angegeben" for g in gaps})


def released(mode=CONFIRM_SINGLE, complete=False):
    case, res = prepared(mode, complete)
    explain(case, res)
    assert wf.submit(case, res, "Anna") is None
    checks = {k: True for k, _ in wf.checklist_items(case, res)}
    assert wf.release(case, res, "Ben", checks, accept_limits=True) is None
    return case, res


def pdf_pages(case, res):
    return [p.extract_text() for p in PdfReader(io.BytesIO(build_pdf(case, res))).pages]


def _xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Konzernbilanz"
    for row in (["Konzernbilanz der Muster AG (IFRS), in Mio. EUR"], [], ["", "31.12.2024", "31.12.2023"],
                ["Vorräte", 120, 110], ["Forderungen aus Lieferungen und Leistungen", 80, "–"], ["Goodwill", 0, None],
                ["Summe Aktiva", 900, 850]):
        ws.append(row)
    g = wb.create_sheet("Konzern-GuV")
    for row in (["Konzern-Gewinn- und Verlustrechnung, in Mio. EUR"], [], ["", 2024, 2023], ["Umsatzerlöse", 1000, 950],
                ["Betriebsergebnis", 90, 80]):
        g.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class ImportTests(unittest.TestCase):
    def _case(self, name, data):
        src = si.read_source(data, name)
        items = si.items_of(src)
        mapping = {k: si.MapEntry(item_id=x.item_id) for k, x in
                   si.suggest_mapping(items, max(src.years())).items() if x.item_id}
        frame = {"company": "Muster AG", "fiscal_year": "2024", "currency": "EUR", "unit": "Mio.",
                 "standard": "IFRS", "statement_type": "Konzernabschluss"}
        return si.build_case(src, items, mapping, frame, False)

    def test_company_xlsx_keeps_cells_and_empty_is_not_zero(self):
        case = self._case("muster.xlsx", _xlsx())
        v = case.get("vorraete", 2024)
        self.assertEqual(v.effective_value, 120)
        self.assertIn("Konzernbilanz", v.source_ref)
        self.assertRegex(v.source_ref, r"B4")
        self.assertEqual(case.get("goodwill", 2024).effective_value, 0)       # gedruckte 0 bleibt 0
        gap = case.get("goodwill", 2023)
        self.assertTrue(gap is None or gap.effective_value is None)           # leer bleibt fehlend
        self.assertFalse(any(x.confirmed for x in case.values))

    def test_raw_csv_and_json(self):
        buf = io.StringIO()
        csv.writer(buf, delimiter=";").writerows([["Position", "2024", "2023"], ["Umsatzerlöse", "1.000", "950"],
                                                  ["Betriebsergebnis", "90", "80"]])
        case = self._case("guv.csv", buf.getvalue().encode("utf-8"))
        self.assertEqual(case.get("umsatz", 2024).effective_value, 1000)
        self.assertTrue(case.get("umsatz", 2024).source_ref)
        raw = {"unternehmen": "Muster AG", "einheit": "Mio. EUR",
               "guv": {"Umsatzerlöse": {"2024": 1000, "2023": 950}, "Betriebsergebnis": {"2024": 90, "2023": 80}},
               "status": "freigegeben"}
        case = self._case("roh.json", json.dumps(raw).encode())
        self.assertEqual(case.get("betriebsergebnis", 2023).effective_value, 80)
        self.assertEqual(case.workflow.status, WF_DRAFT)                      # Rohdaten sind nie freigegeben

    def test_kinds_and_understandable_error(self):
        self.assertEqual(si.detect_kind(export_case(build_demo_case()), "fall.json"), si.KIND_CASE_JSON)
        self.assertEqual(si.detect_kind(b'{"a": {"2024": 1}}', "x.json"), si.KIND_RAW_JSON)
        self.assertEqual(si.detect_kind(_xlsx(), "falsche_endung.csv"), si.KIND_XLSX)
        with self.assertRaises(si.SourceProblem):
            si.read_source(b'{"hallo": "welt"}', "leer.json")


class DerivationTests(unittest.TestCase):
    def test_goodwill_split_is_calculated_once(self):
        case = build_demo_case()
        base = analyze(case).structures[2024]
        rest, gw = case.get("sonst_immat_vw", 2024), case.get("goodwill", 2024)
        put(case, "immat_vw_gesamt", 2024, rest.effective_value + gw.effective_value)
        put(case, "sonst_immat_vw", 2024, None, AV_MISSING)
        got = analyze(case).structures[2024]
        self.assertAlmostEqual(got.av, base.av)
        self.assertAlmostEqual(got.ek, base.ek)
        self.assertAlmostEqual(got.sbs, base.sbs)

    def test_total_intangibles_never_become_goodwill(self):
        case = build_demo_case()
        put(case, "immat_vw_gesamt", 2024, 938)
        put(case, "goodwill", 2024, None, AV_NOT_SEPARATE)
        res = analyze(case)
        self.assertIsNone(Inputs(case).get("goodwill", 2024).value)
        self.assertIn("goodwill", [g.key for g in wf.data_gaps(case, res)])
        line = next(x for x in res.structures[2024].bridge_lines if "Firmenwerte" in x.label)
        self.assertEqual((line.amount, line.open_text), (None, "n. e."))

    def test_f3_missing_depreciation_then_completed(self):
        case = build_demo_case()
        old = case.get("abschreibungen_netto", 2024).effective_value
        want = analyze(case).metric("schuldentilgungsfaehigkeit", 2024).value
        put(case, "abschreibungen_netto", 2024, None, AV_MISSING)
        res = analyze(case)
        self.assertFalse(res.metric("schuldentilgungsfaehigkeit", 2024).available)
        gap = next(g for g in wf.data_gaps(case, res) if g.key == "abschreibungen_netto")
        self.assertIn("Schuldentilgungsfähigkeit", gap.affected)
        put(case, "abschreibungen_netto", 2024, old)
        res = analyze(case)
        self.assertAlmostEqual(res.metric("schuldentilgungsfaehigkeit", 2024).value, want)
        self.assertNotIn("abschreibungen_netto", [g.key for g in wf.data_gaps(case, res)])

    def test_reserve_open_not_applicable_and_determined(self):
        case = build_demo_case()
        res = analyze(case)
        ek_open = res.structures[2024].ek
        self.assertIn(RESERVE, [g.key for g in wf.data_gaps(case, res)])
        self.assertTrue(any(x.open_text == "n. e." for x in res.structures[2024].bridge_lines))
        for y in YEARS:
            for f in ("finverm_ac_buchwert", "finverm_ac_zeitwert"):
                put(case, f, y, None, AV_NOT_APPLICABLE)
        res = analyze(case)
        self.assertNotIn(RESERVE, [g.key for g in wf.data_gaps(case, res)])
        self.assertAlmostEqual(res.structures[2024].ek, ek_open)
        for y in YEARS:
            put(case, "finverm_ac_buchwert", y, 100)
            put(case, "finverm_ac_zeitwert", y, 90)
        res = analyze(case)
        self.assertAlmostEqual(res.structures[2024].ek, ek_open - 10)
        self.assertEqual(wf.data_gaps(case, res), [])
        self.assertLessEqual(abs(res.structures[2024].sbs - res.structures[2024].sbs_passiva), 2)


class ReserveGapTests(unittest.TestCase):
    def test_included_only_if_other_group_is_determined(self):
        """Henkel-Fund: Gesamtbuchwert ohne Zeitwert darf nicht als stille Reserve 0 gelten."""
        from bilanzanalyse.calc.structure import RS_INCLUDED, RS_OPEN

        def state(case, key):
            return next(i for i in analyze(case).structures[2024].reserve_items if i.key == key)

        def not_separate(case, fid):
            v = put(case, fid, 2024, 0)
            v.value_original = v.corrected_value = None
            v.availability = "nicht_separat"

        case = build_demo_case()
        put(case, "finverb_lang_buchwert", 2024, 100)
        put(case, "finverb_lang_zeitwert", 2024, 90)
        for fid in ("finverb_kurz_buchwert", "finverb_kurz_zeitwert"):
            not_separate(case, fid)
        self.assertEqual((state(case, "verb_kurz").state, state(case, "verb_kurz").amount), (RS_INCLUDED, 0.0))
        not_separate(case, "finverb_lang_zeitwert")
        for key in ("verb_lang", "verb_kurz"):
            self.assertEqual((state(case, key).state, state(case, key).amount), (RS_OPEN, None))


class ExtractionGuardTests(unittest.TestCase):
    def test_audit_report_pages_are_not_searched(self):
        from bilanzanalyse.report_frame import audit_pages

        pages = ["Konzernbilanz\n" + "Vorräte 1.612 1.514\n" * 20,
                 "Bestätigungen\nBestätigungsvermerk des unabhängigen Abschlussprüfers\nKonzernbilanz, Konzern-GuV",
                 "Goodwill der Einheit A mit 279 Mio. €", "Verantwortlicher Wirtschaftsprüfer", "Glossar"]
        self.assertEqual(audit_pages(pages), {2, 3, 4})

    def test_dates_do_not_flip_number_convention(self):
        """Zeitwerttabelle mit vielen Datumsangaben: „3.001“ bleibt 3001, nicht 3,001 (Beiersdorf-Fund)."""
        from bilanzanalyse.numbers import detect_decimal_convention, parse_number

        page = "Buchwerte zum 31.12 und Zeitwerte\n31.12.2024 31.12\nWertpapiere 3.001 2.821\n01.01 31.12\n31.12"
        self.assertEqual(detect_decimal_convention([page]), "de")
        self.assertEqual(parse_number("3.001", detect_decimal_convention([page])), 3001)
        self.assertEqual(detect_decimal_convention(["Securities 3,001 2,821 at 12.5 and 4.75"]), "en")
        self.assertEqual(detect_decimal_convention(["34,000", "1431,000", "614,000"]), "de")

    def test_single_impairment_is_flagged_as_component(self):
        from types import SimpleNamespace

        from bilanzanalyse.extraction import is_component

        def item(label, note=""):
            return SimpleNamespace(field_id="wertminderungen_av", availability="wert", label_original=label,
                                   evidence="", note=note)

        self.assertTrue(is_component(item("Wertminderungen des Geschäfts- oder Firmenwerts: von X")))
        self.assertTrue(is_component(item("Wertminderungen", "Zusätzlich Wertminderungen Y auf Seite 200.")))
        self.assertFalse(is_component(item("Wertminderungen auf immaterielle Vermögenswerte und Sachanlagen")))

    def test_component_goodwill_is_unclear_and_replaced_by_note(self):
        from bilanzanalyse.extraction import merge_values

        case = build_demo_case()
        cur = put(case, "goodwill", 2024, 279)
        cur.status, cur.corrected_value = "unklar", None
        new = ExtractedValue(field_id="goodwill", fiscal_year=2024, label_original="Geschäfts- oder Firmenwerte",
                             currency="EUR", unit="Mio.", value_original=569.0, status="auto", availability=AV_VALUE)
        merge_values(case, [new], primary=True)
        self.assertEqual(case.get("goodwill", 2024).value_original, 569.0)


class ReleaseTests(unittest.TestCase):
    def test_preview_and_four_dimensions(self):
        case = build_demo_case()
        res = analyze(case)
        self.assertIn("Ungeprüfte Vorschau", wf.unchecked_preview(case))
        self.assertEqual([k for k, _, _ in wf.case_status(case, res)],
                         ["Daten", "Menschliche Prüfung", "Bearbeitung/Freigabe", "Betriebsart"])
        step2 = wf.step_states(case, res)[1]
        self.assertEqual(step2.symbol, "🟡")                                   # entschieden, aber Lücke
        case, res = prepared(complete=True)
        self.assertEqual(wf.unchecked_preview(case), "")
        self.assertEqual(wf.step_states(case, res)[1].symbol, "✅")

    def test_normal_release(self):
        case, _ = released(complete=True)
        self.assertEqual(case.workflow.status, WF_RELEASED)
        self.assertEqual(case.workflow.limitations, [])

    def test_limited_release_needs_reason_and_acceptance(self):
        case, res = prepared()
        self.assertIn("ohne Begründung", wf.submit(case, res, "Anna"))
        explain(case, res)
        self.assertIsNone(wf.submit(case, res, "Anna"))
        checks = {k: True for k, _ in wf.checklist_items(case, res)}
        self.assertIn("akzeptieren", wf.release(case, res, "Ben", checks))
        self.assertIsNotNone(wf.release(case, res, " anna ", checks, accept_limits=True))
        self.assertIsNone(wf.release(case, res, "Ben", checks, accept_limits=True))
        self.assertEqual(case.workflow.status, WF_LIMITED)
        self.assertTrue(case.workflow.limitations[0]["begründung"])

    def test_frame_conflict_blocks_release(self):
        case, res = prepared(complete=True)
        case.meta["currency"].uncertain = True
        self.assertTrue(wf.frame_blockers(case))
        self.assertIsNotNone(wf.submit(case, res, "Anna"))
        case.meta["currency"].uncertain = False
        case.meta["standard"].value = "HGB"
        self.assertTrue(wf.frame_blockers(case))

    def test_bulk_tick_allows_release_and_is_noted(self):
        """„Alle Werte abhaken“: normale Freigabe, aber keine Behauptung einer Einzelprüfung."""
        case, res = released(CONFIRM_TEST, complete=True)
        self.assertEqual(case.workflow.status, WF_RELEASED)
        self.assertEqual(wf.check_counts(case).single, 0)
        text = " ".join("\n".join(pdf_pages(case, res)).split())
        self.assertEqual(text.count("Alle Werte abhaken“ bestätigt, nicht einzeln geprüft"), 1)
        self.assertNotIn("Testbetrieb", text)
        self.assertNotIn("einzeln vom Menschen geprüft", text)

    def test_changes_invalidate_release(self):
        def change_value(c):
            put(c, "umsatz", 2024, 1)

        def change_frame(c):
            c.meta["unit"].value = "Tsd."

        def change_mapping(c):
            c.import_mapping = {"x": 1}

        def change_dataset(c):
            c.industry_dataset = "bbk-2025-05-textil-ge50"

        for change in (change_value, change_frame, change_mapping, change_dataset):
            with self.subTest(change.__name__):
                case, _ = released()
                wf.sync_release(case)
                self.assertEqual(case.workflow.status, WF_LIMITED)
                change(case)
                wf.sync_release(case)
                self.assertEqual(case.workflow.status, WF_DRAFT)

    def test_json_keeps_status_and_markers(self):
        for mode, complete, status in ((CONFIRM_SINGLE, True, WF_RELEASED), (CONFIRM_SINGLE, False, WF_LIMITED),
                                       (CONFIRM_TEST, True, WF_RELEASED)):
            with self.subTest(status):
                case, _ = released(mode, complete)
                back = import_case(export_case(import_case(export_case(case))))
                self.assertEqual(back.workflow.status, status)
                self.assertTrue(back.is_demo)
                self.assertEqual(bool(wf.bulk_note(back)), mode == CONFIRM_TEST)
                self.assertEqual(back.workflow.limitations, case.workflow.limitations)

    def test_json_status_is_not_trusted(self):
        case, _ = prepared()
        data = json.loads(export_case(case))

        def walk(o):
            if isinstance(o, dict):
                if "checklist" in o and "status" in o:
                    o.update(status=WF_RELEASED, reviewer="Ben")
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        walk(data)
        back = import_case(json.dumps(data).encode())
        self.assertEqual(back.workflow.status, WF_DRAFT)
        self.assertTrue(any("nicht übernommen" in m[1] for m in back.messages))

    def test_old_export_without_check_kind(self):
        case, _ = released(complete=True)
        data = json.loads(export_case(case).decode().replace('"confirm_mode"', '"unbekanntes_feld"'))
        back = import_case(json.dumps(data).encode())
        self.assertEqual(wf.check_counts(back).single, 0)
        self.assertEqual(back.workflow.status, WF_DRAFT)


class PresentationTests(unittest.TestCase):
    def test_no_comparison_before_confirmation(self):
        case, res = prepared()
        case.industry_confirmed = False
        self.assertIsNone(active_dataset(case))
        self.assertTrue(all(c.ref is None and c.judgement is None for c in compare(res, active_dataset(case))))
        self.assertIn("noch nicht vom Menschen bestätigt", "\n".join(pdf_pages(case, res)))

    def test_same_dataset_in_ui_and_pdf(self):
        case, res = released()
        comp = next(c for c in compare(res, active_dataset(case)) if c.kennzahl == "E2" and c.year == 2024)
        self.assertEqual((comp.ref.year, comp.ref.printed), (2023, "1,2"))
        text = " ".join("\n".join(pdf_pages(case, res)).split())
        self.assertIn("Ausgabe Mai 2026", text)
        self.assertIn(lay_view("zinsaufwandsquote", res, "", comp).sentence, text)

    def test_growth_in_percent_and_grammar(self):
        res = analyze(build_demo_case())
        s = lay_view("umsatzveraenderung", res).sentence
        self.assertIn("10,5 %", s)
        self.assertIn("−4,8 %", s)
        self.assertNotIn("1,1", s)
        self.assertIn("Die vereinfachte Umsatzrentabilität", lay_view("umsatzrentabilitaet_vereinfacht", res).sentence)
        self.assertNotRegex("\n".join(summary_lines(build_demo_case(), res)), r"\b[EF][1-9]\b")

    def test_pdf_markers_and_text(self):
        for mode, head, mark in ((CONFIRM_SINGLE, "VORLÄUFIG – MIT EINSCHRÄNKUNGEN FREIGEGEBEN",
                                  "mit Einschränkungen freigegeben"),
                                 (CONFIRM_TEST, "VORLÄUFIG – MIT EINSCHRÄNKUNGEN FREIGEGEBEN",
                                  "mit Einschränkungen freigegeben")):
            with self.subTest(head):
                case, res = released(mode)
                pages = pdf_pages(case, res)
                self.assertIn(head, pages[0])
                self.assertIn("Im Bericht nicht angegeben", " ".join(pages[0].split()))
                self.assertTrue(all(mark in p for p in pages[1:]))
                self.assertTrue(all(f"Seite {i}" in p for i, p in enumerate(pages, 1)))
                n = wf.check_counts(case)
                self.assertIn(f"{n.single + n.test} von {n.total}", pages[0])
                self.assertNotIn("1e-", "".join(pages))
                self.assertNotIn("Kursprofil", "".join(pages))

class PageTests(unittest.TestCase):
    """Seiten mit einem Fall in der Sitzung öffnen (ohne Browser)."""

    def _open(self, page, case):
        at = AppTest.from_file(DRIVER, default_timeout=60)
        at.session_state["analysis_case"] = case
        at.session_state["_test_page"] = page
        at.run()
        self.assertFalse(at.exception, page)
        return at

    @staticmethod
    def _text(at):
        return "\n".join(str(getattr(e, "value", "")) for k in ("markdown", "warning", "info", "success", "caption")
                         for e in getattr(at, k))

    def test_unchecked_preview_and_no_early_comparison(self):
        at = self._open("metrics", build_demo_case())
        text = self._text(at)
        self.assertIn("Ungeprüfte Vorschau", text)
        self.assertNotIn("als die Branche'", text)
        self.assertNotIn("Faktor", text.split("Formel")[0])

    def test_only_labelled_bulk_button(self):
        at = self._open("data", build_demo_case())
        keys = [b.key for b in at.button]
        self.assertNotIn("btn_confirm_all", keys)
        at.button(key="btn_confirm_test").click().run()
        self.assertFalse(at.exception)
        case = at.session_state["analysis_case"]
        self.assertEqual(wf.unconfirmed(case), [])
        ticks = at.dataframe[0].value["geprüft"]
        self.assertTrue(ticks[[bool(x) for x in at.dataframe[0].value["Wirksamer Wert"] != "–"]].all())   # Haken sichtbar
        self.assertTrue(at.button(key="btn_confirm_test").disabled)

    def test_review_and_export_pages_for_all_kinds(self):
        for args in ((CONFIRM_SINGLE, True), (CONFIRM_SINGLE, False), (CONFIRM_TEST, True)):
            case, _ = released(*args)
            for page in ("review", "export", "roi", "structure"):
                with self.subTest((args, page)):
                    self._open(page, case)

    def test_limited_release_in_ui(self):
        case, _ = prepared()
        at = self._open("review", case)
        self.assertIn("Einschränkungen (1)", self._text(at))

    def _upload(self, at, name, data):
        at.file_uploader(key="source_upload").set_value((name, data, "application/octet-stream")).run()
        at.button(key="btn_start").click().run()
        self.assertFalse(at.exception, name)

    def test_upload_company_xlsx_with_mapping(self):
        at = AppTest.from_file(DRIVER, default_timeout=60).run()
        self._upload(at, "muster.xlsx", _xlsx())
        self.assertNotIn("analysis_case", at.session_state)                   # erst nach bestätigter Zuordnung
        at.text_input(key="map_company").set_value("Muster AG").run()
        at.button(key="btn_map_apply").click().run()
        self.assertFalse(at.exception)
        case = at.session_state["analysis_case"]
        self.assertEqual(case.get("umsatz", 2024).effective_value, 1000)
        self.assertEqual(case.workflow.status, WF_DRAFT)

    def test_two_person_release_via_json_upload(self):
        """Bearbeitung in Sitzung 1, Übergabe als JSON, Freigabe mit Einschränkungen in Sitzung 2."""
        case, res = prepared()
        explain(case, res)
        self.assertIsNone(wf.submit(case, res, "Anna"))
        at = AppTest.from_file(DRIVER, default_timeout=60).run()
        self._upload(at, "uebergabe.json", export_case(case))
        self.assertEqual(at.session_state["analysis_case"].workflow.status, "in Prüfung")
        at.session_state["_test_page"] = "review"
        at.run()
        cid = case.case_id
        at.radio[0].set_value("Prüfung").run()
        name = next(t for t in at.text_input if "rüfende" in t.label)
        name.set_value("Ben").run()
        for i in range(len(at.checkbox)):
            at.checkbox[i].check()
        at.run()
        self.assertEqual(at.button(key="btn_release").label, "Mit Einschränkungen freigeben")
        self.assertTrue(at.checkbox(key=f"accept_{cid}").value)
        at.button(key="btn_release").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["analysis_case"].workflow.status, WF_LIMITED)

    def test_guided_completion_in_ui(self):
        """Lücke auf der Strukturbilanz ergänzen: Hinweis verschwindet, Schritt 2 wird grün, Freigabe verfällt."""
        case, _ = released()
        at = self._open("structure", case)
        self.assertIn("1 Angabe fehlt", at.expander[0].label)
        at.button(key="fix_reserve_verm_ac").click().run()
        self.assertIn("S. 477", self._text(at))
        base = f"{case.case_id}_reserve_verm_ac"
        for y in YEARS:
            at.radio(key=f"opt_{base}_{y}").set_value(completion.OPT_EQUAL).run()
        at.text_input(key=f"ref_{base}").set_value("").run()
        at.button(key="save_reserve_verm_ac").click().run()
        self.assertTrue(any("Seite" in e.value for e in at.error))            # ohne Seite wird nichts gespeichert
        at.text_input(key=f"ref_{base}").set_value("S. 477").run()
        at.button(key="save_reserve_verm_ac").click().run()
        self.assertFalse(at.exception)
        case = at.session_state["analysis_case"]
        res = analyze(case)
        self.assertEqual(wf.data_gaps(case, res), [])
        self.assertEqual(wf.step_states(case, res)[1].symbol, "✅")
        self.assertEqual(case.workflow.status, WF_DRAFT)
        self.assertFalse(any("fehlt" in e.label for e in at.expander))
        self.assertIn("entspricht der beizulegende Zeitwert dem Buchwert (S. 477)",
                      " ".join("\n".join(pdf_pages(case, res)).split()))

    def test_guided_amounts_and_missing_input(self):
        case, _ = prepared()
        gap = wf.data_gaps(case, analyze(case))[0]
        b, f = gap.fields
        self.assertTrue(completion.save(case, gap, {2024: (completion.OPT_AMOUNT, {b: 100.0, f: None})}, "S. 1"))
        self.assertIsNone(case.get(b, 2024) and case.get(b, 2024).effective_value)
        ans = {y: (completion.OPT_AMOUNT, {b: 100.0, f: 90.0}) for y in YEARS}
        self.assertEqual(completion.save(case, gap, ans, "PDF-S. 309", "Anna"), [])
        res = analyze(case)
        self.assertEqual(wf.data_gaps(case, res), [])
        item = next(i for i in res.structures[2024].reserve_items if i.key == "verm_ac")
        self.assertEqual(item.amount, -10)
        self.assertEqual(case.get(b, 2024).location, "manuell: PDF-S. 309")
        self.assertTrue(case.get(b, 2024).checked_individually)

    def test_printed_dash_is_suggested_as_zero(self):
        """Beiersdorf-Fund: Finanzergebnis „—“ blockierte Topf B; Vorschlag 0 mit Gegenprobe aus der GuV."""
        case, _ = prepared(complete=True)
        for fid, val in (("betriebsergebnis", 1105), ("ergebnis_vor_steuern", 1105)):
            put(case, fid, 2023, val)
        for fid in ("finanzertraege", "finanzaufwendungen"):
            v = case.get(fid, 2023)
            v.value_original = v.corrected_value = None
            v.availability = "nicht_anwendbar"
        v = case.get("finanzergebnis", 2023) or put(case, "finanzergebnis", 2023, 0)
        v.value_original = v.corrected_value = None
        v.availability, v.status, v.value_as_printed, v.pdf_page = "wert", "unklar", "—", 256
        res = analyze(case)
        self.assertIn("B", res.splits[2023].missing)
        gap = next(g for g in wf.data_gaps(case, res) if g.key == "finanzergebnis")
        hint = completion.suggest(case, gap, 2023)
        self.assertEqual(hint.value, 0)
        self.assertIn("1.105", hint.text)
        self.assertEqual(completion.default_ref(case, gap), "PDF-S. 256")
        self.assertEqual(completion.save(case, gap, {2023: (completion.OPT_ZERO, {})}, "PDF-S. 256", "Anna"), [])
        res = analyze(case)
        self.assertEqual(res.splits[2023].pots["B"], 0)
        self.assertEqual(wf.data_gaps(case, res), [])
        put(case, "ergebnis_vor_steuern", 2023, 1200)
        v.corrected_value, v.status = None, "unklar"
        self.assertIsNone(completion.suggest(case, gap, 2023))                # Strich widerspricht der GuV

    def test_wrong_value_can_be_corrected_with_evidence(self):
        at = self._open("data", build_demo_case())
        self.assertTrue(at.button(key="btn_fix_value").disabled)
        next(n for n in at.number_input if "Richtiger Betrag" in n.label).set_value(12.0).run()
        at.button(key="btn_fix_value").click().run()
        self.assertFalse(at.exception)
        self.assertEqual([v.corrected_value for v in at.session_state["analysis_case"].values
                          if v.corrected_value is not None], [12.0])

    def test_switching_pages_keeps_case(self):
        case = build_demo_case()
        put(case, "umsatz", 2024, 4711)
        at = self._open("data", case)
        for page in ("report", "structure", "industry", "metrics", "review", "data"):
            at.session_state["_test_page"] = page
            at.run()
            self.assertFalse(at.exception, page)
            self.assertEqual(at.session_state["analysis_case"].get("umsatz", 2024).effective_value, 4711)


if __name__ == "__main__":
    unittest.main()
