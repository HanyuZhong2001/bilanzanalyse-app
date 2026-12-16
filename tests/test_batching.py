"""Regressionstests P-0004: Modellprofile, Fehlerklassen, Batch-Planung, Zusammenführung, Teilfehler, Fortsetzen.

Alle HTTP-Antworten sind SIMULIERT (kein Netzwerk, kein Schlüssel). Sie prüfen die Verarbeitung, nicht die
Extraktionsqualität eines Modells.
"""
from __future__ import annotations

import json
import re
import unittest
from unittest import mock

import requests

from bilanzanalyse import config, pipeline
from bilanzanalyse.batching import answer_budget, chunk_fields, pack_pages, page_groups, plan_main, split_fields, Batch
from bilanzanalyse.fields import STAGE_MAIN, fields_for_stage
from bilanzanalyse.llm_providers import (
    K_CONTEXT,
    K_EMPTY,
    K_LENGTH,
    K_PARAM,
    K_TIMEOUT,
    ProviderError,
    SaiaProvider,
    diagnose,
    profile_for,
)
from bilanzanalyse.models import AV_MISSING, AV_VALUE, STATUS_MISSING, STATUS_UNCLEAR

from test_app import GB, JA  # noqa: E402
from test_saia import SECRET, FakeHttp, FakeResp  # noqa: E402


def body(content, finish="stop", reasoning="", rtok=0, ptok=100, ctok=50):
    return {"model": "m", "choices": [{"message": {"role": "assistant", "content": content, "reasoning": reasoning},
                                       "finish_reason": finish}],
            "usage": {"prompt_tokens": ptok, "completion_tokens": ctok,
                      "completion_tokens_details": {"reasoning_tokens": rtok}}}


def prov(model="gemma-4-31b-it", post=None, get=None, **kw):
    return SaiaProvider(api_key=SECRET, base_url="https://chat-ai.academiccloud.de/v1", model=model, http_post=post,
                        http_get=get, sleep=lambda s: None, thinking=kw.pop("thinking", "aus"), **kw)


# --------------------------------------------------------------------------- Modellprofile
class ProfileTests(unittest.TestCase):
    def test_qwen36_gets_documented_non_thinking_switch_only(self):
        post = FakeHttp([FakeResp(200, body("bereit"))] * 3)
        prov("qwen3.6-35b-a3b", post).chat([{"role": "user", "content": "x"}])
        self.assertEqual(post.calls[0]["json"]["chat_template_kwargs"], {"enable_thinking": False})
        for model in ("gemma-4-31b-it", "qwen3-30b-a3b-instruct-2507", "deepseek-v4.1-flash-1017", "unbekannt-1"):
            p = FakeHttp([FakeResp(200, body("bereit"))])
            prov(model, p).chat([{"role": "user", "content": "x"}])
            sent = p.calls[0]["json"]
            self.assertNotIn("chat_template_kwargs", sent, model)
            self.assertNotIn("reasoning_effort", sent, model)
            self.assertNotIn("enable_thinking", json.dumps(sent), model)

    def test_thinking_mode_modell_sends_nothing(self):
        post = FakeHttp([FakeResp(200, body("bereit"))])
        prov("qwen3.6-35b-a3b", post, thinking="modell").chat([{"role": "user", "content": "x"}])
        self.assertNotIn("chat_template_kwargs", post.calls[0]["json"])
        self.assertEqual(prov("qwen3.6-35b-a3b", thinking="modell").reasoning_reserve(),
                         profile_for("qwen3.6-35b-a3b").reasoning_reserve)

    def test_profile_changes_cache_identity(self):
        a = prov("qwen3.6-35b-a3b", thinking="aus").identity()
        b = prov("qwen3.6-35b-a3b", thinking="modell").identity()
        self.assertNotEqual(a, b)

    def test_budget_includes_reserve_for_thinking_models(self):
        self.assertEqual(prov("qwen3.6-35b-a3b").reasoning_reserve(), 0)
        self.assertGreater(prov("deepseek-v4-flash-0731").reasoning_reserve(), 1000)
        small = answer_budget(4, 0, 16000)
        self.assertLess(small, 4000)
        self.assertEqual(answer_budget(4, 100000, 16000), 16000)  # Obergrenze


# --------------------------------------------------------------------------- Fehlerklassen
class ErrorKindTests(unittest.TestCase):
    def _err(self, resp_or_exc, **chat_kw):
        post = FakeHttp([resp_or_exc])
        with self.assertRaises(ProviderError) as ctx:
            prov(post=post).chat([{"role": "user", "content": "BERICHTSTEXT-GEHEIM"}], max_tokens=1234,
                                 meta={"batch_id": "H-Bil-S1-F1", "pages": [211], "chars": 999}, **chat_kw)
        e = ctx.exception
        blob = str(e) + json.dumps(e.meta, default=str)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn("BERICHTSTEXT-GEHEIM", blob)  # kein Berichtstext in Meldung/Diagnose
        return e

    def test_context_vs_parameter(self):
        e = self._err(FakeResp(400, {"error": {"message": "This model's maximum context length is 32768 tokens. "
                                                          "However, you requested 40000 tokens"}}))
        self.assertEqual(e.kind, K_CONTEXT)
        self.assertEqual(e.meta["http_status"], 400)
        self.assertEqual(e.meta["max_tokens"], 1234)
        e = self._err(FakeResp(400, {"error": {"message": "Unknown parameter: foo"}}))
        self.assertEqual(e.kind, K_PARAM)
        self.assertIn("Unknown parameter", e.meta["service_message"])

    def test_length_with_empty_final_answer(self):
        e = self._err(FakeResp(200, body("", finish="length", reasoning="x" * 500, rtok=1234, ctok=1234)))
        self.assertEqual(e.kind, K_LENGTH)
        self.assertTrue(e.meta["final_answer_empty"])
        self.assertEqual(e.meta["reasoning_tokens"], 1234)
        self.assertEqual(e.meta["finish_reason"], "length")
        self.assertEqual(e.meta["batch_id"], "H-Bil-S1-F1")

    def test_length_with_partial_answer(self):
        e = self._err(FakeResp(200, body('{"meta": {', finish="length")))
        self.assertEqual(e.kind, K_LENGTH)
        self.assertFalse(e.meta["final_answer_empty"])

    def test_empty_final_answer(self):
        e = self._err(FakeResp(200, body("<think>nur gedacht</think>", finish="stop")))
        self.assertEqual(e.kind, K_EMPTY)

    def test_timeout_has_meta_and_is_not_repeated(self):
        post = FakeHttp([requests.exceptions.ReadTimeout("langsam")])
        with self.assertRaises(ProviderError) as ctx:
            prov(post=post, timeout=120).chat([{"role": "user", "content": "x"}], meta={"pages": [1, 2]})
        self.assertEqual(ctx.exception.kind, K_TIMEOUT)
        self.assertEqual(ctx.exception.meta["read_timeout_s"], 120)
        self.assertEqual(ctx.exception.meta["pages"], [1, 2])
        self.assertEqual(len(post.calls), 1)

    def test_info_has_token_and_finish_metadata(self):
        post = FakeHttp([FakeResp(200, body("ok", rtok=7, ctok=9))])
        _, info = prov(post=post).chat([{"role": "user", "content": "x"}], max_tokens=300)
        for k, v in (("finish_reason", "stop"), ("output_tokens", 9), ("reasoning_tokens", 7), ("http_status", 200),
                     ("max_tokens", 300)):
            self.assertEqual(info[k], v, k)


# --------------------------------------------------------------------------- Diagnose
class DiagnosisProfileTests(unittest.TestCase):
    def _get(self, model):
        return FakeHttp([FakeResp(200, {"data": [{"id": model, "status": "ready", "output": ["text"]}]})])

    def test_budget_truncated_test_is_hint_not_connection_error(self):
        post = FakeHttp([FakeResp(200, body("", finish="length", reasoning="denkt", rtok=64, ctok=64)),
                         FakeResp(200, body('{"status": "ok", "jahr": 2024, "betrag": 1234.5}'))])
        steps = diagnose(prov("deepseek-v4.1-flash-1017", post, self._get("deepseek-v4.1-flash-1017")))
        self.assertEqual(steps[2].state, "hinweis")
        self.assertIn("kein Verbindungsfehler", steps[2].detail)
        self.assertEqual(steps[3].state, "ok")  # JSON-Test läuft trotzdem

    def test_diagnosis_uses_same_profile_as_extraction(self):
        post = FakeHttp([FakeResp(200, body("bereit")),
                         FakeResp(200, body('{"status": "ok", "jahr": 2024, "betrag": 1234.5}'))])
        steps = diagnose(prov("qwen3.6-35b-a3b", post, self._get("qwen3.6-35b-a3b")))
        self.assertEqual([s.state for s in steps[:4]], ["ok"] * 4)
        for c in post.calls:
            self.assertEqual(c["json"]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(post.calls[0]["json"]["max_tokens"], 64)  # Non-Thinking: kleines Budget genügt
        post2 = FakeHttp([FakeResp(200, body("bereit")), FakeResp(200, body('{"status":"ok","jahr":2024,"betrag":1234.5}'))])
        diagnose(prov("deepseek-v4-flash-0731", post2, self._get("deepseek-v4-flash-0731")))
        self.assertGreater(post2.calls[0]["json"]["max_tokens"], 1000)  # Denkreserve


# --------------------------------------------------------------------------- Planung
class PlanningTests(unittest.TestCase):
    def test_groups_and_packing_never_drop_pages(self):
        self.assertEqual(page_groups([5, 3, 4, 9, 10, 20]), [[3, 4, 5], [9, 10], [20]])
        packs = pack_pages([[1, 2], [7], [9, 10]], lambda p: 1000, max_chars=1500)
        self.assertEqual(sorted(p for pp, _, _ in packs for p in pp), [1, 2, 7, 9, 10])
        self.assertTrue(packs[0][2])  # Gruppe 1–2 allein zu groß -> übergroß, aber vollständig
        self.assertEqual(packs[0][0], [1, 2])

    def test_chunk_fields_even(self):
        ch = chunk_fields([f"f{i}" for i in range(17)], 8)
        self.assertEqual([len(c) for c in ch], [6, 6, 5])
        self.assertEqual(sum(ch, []), [f"f{i}" for i in range(17)])

    def test_split_is_bounded(self):
        b = Batch("H-Bil-S1-F1", STAGE_MAIN, "Bilanz", "aktueller Bericht", [1], ["a", "b", "c", "d"])
        s1 = split_fields(b)
        self.assertEqual([x.field_ids for x in s1], [["a", "b"], ["c", "d"]])
        s2 = split_fields(s1[0])
        self.assertEqual(len(s2), 2)
        self.assertEqual(split_fields(s2[0]), [])  # Tiefe begrenzt bzw. nur noch ein Feld


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class HenkelPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case, cls.doc = pipeline.new_case_from_pdf(GB.read_bytes(), GB.name)

    def test_main_plan_by_statement(self):
        fields = fields_for_stage(STAGE_MAIN)
        batches = plan_main(self.case.selected_pages, self.case.page_selection_info, fields,
                            lambda p: len(self.doc.page_text(p)), 8, 20000, "aktueller Bericht")
        self.assertGreater(len(batches), 3)
        self.assertTrue(all(len(b.field_ids) <= 8 for b in batches))
        # jede ausgewählte Seite wird gesendet; jedes Hauptfeld wird angefragt
        self.assertEqual(sorted({p for b in batches for p in b.pages}), sorted(self.case.selected_pages))
        self.assertEqual({f for b in batches for f in b.field_ids}, {f.field_id for f in fields})
        bil = [b for b in batches if b.group == "Bilanz"]
        self.assertTrue(all(211 in b.pages and 212 in b.pages for b in bil))  # Tabelle + Folgeseite zusammen
        self.assertTrue(all(217 not in b.pages for b in bil))  # keine Kapitalflussrechnung im Bilanzbatch
        f_ids = {f.field_id: f.statement for f in fields}
        self.assertTrue(all(f_ids[f] == "Bilanz" for b in bil for f in b.field_ids))

    def test_tiny_char_limit_still_sends_all_pages(self):
        fields = fields_for_stage(STAGE_MAIN)
        batches = plan_main(self.case.selected_pages, self.case.page_selection_info, fields,
                            lambda p: len(self.doc.page_text(p)), 8, 2000, "aktueller Bericht")
        self.assertEqual(sorted({p for b in batches for p in b.pages}), sorted(self.case.selected_pages))
        self.assertTrue(any(b.oversize for b in batches))


# --------------------------------------------------------------------------- Pipeline mit simulierten Batches
def _item(fid, year, label, value, page, evidence, unit="in Mio. €", availability="wert"):
    return {"field_id": fid, "fiscal_year": year, "availability": availability, "label_original": label,
            "value_as_printed": value, "unit_as_printed": unit, "contained_in": "", "restated": False,
            "pdf_page": page, "evidence": evidence, "note": ""}


META = {"company": {"value": "Henkel AG & Co. KGaA", "confident": True},
        "statement_type": {"value": "Konzernabschluss", "confident": True},
        "standard": {"value": "IFRS", "confident": True}, "fiscal_year": 2024, "comparison_years": [2023],
        "currency": {"value": "EUR", "confident": True}, "unit": {"value": "Mio.", "confident": True},
        "pl_method": {"value": "Umsatzkostenverfahren", "confident": True}}

# SIMULIERT: Beträge aus dem PDF-Text abgelesen (wie test_app.simulated_response)
ITEMS = {
    "bilanzsumme": [_item("bilanzsumme", 2024, "Aktiva insgesamt", "35.267", 211, "Aktiva insgesamt 31.727 100,0 35.267"),
                    _item("bilanzsumme", 2023, "Aktiva insgesamt", "31.727", 211, "Aktiva insgesamt 31.727 100,0 35.267")],
    "eigenkapital": [_item("eigenkapital", 2024, "Eigenkapital", "21.822", 212, "Eigenkapital 19.999 63,0 21.822"),
                     _item("eigenkapital", 2023, "Eigenkapital", "19.999", 212, "Eigenkapital 19.999 63,0 21.822")],
    "umsatz": [_item("umsatz", 2024, "Umsatzerlöse", "21.586", 213, "Umsatzerlöse 24 21.514 100,0 21.586")],
}


class Router:
    """Simulierter SAIA-Endpunkt: antwortet je Batch nur mit den angefragten Feldern; Regeln je Feld."""

    def __init__(self, rules=None):
        self.rules = rules or {}   # field_id -> "timeout" | "length" | "length_once"
        self.calls: list[dict] = []
        self.seen_length: set = set()

    def __call__(self, url, headers=None, json=None, timeout=None):
        user = json["messages"][1]["content"]
        fids = re.findall(r"^- ([a-z0-9_]+) \[", user, re.M)
        pages = [int(x) for x in re.findall(r'<seite pdf="(\d+)"', user)]
        self.calls.append({"fields": fids, "pages": pages, "max_tokens": json["max_tokens"]})
        for f in fids:
            rule = self.rules.get(f)
            if rule == "timeout":
                raise requests.exceptions.ReadTimeout("langsam")
            if rule == "length" or (rule == "length_once" and len(fids) > 2):
                return FakeResp(200, body('{"meta": ', finish="length", ctok=json["max_tokens"]))
        items = [it for f in fids for it in ITEMS.get(f, []) if it["pdf_page"] in pages]
        out = {"meta": META, "items": items, "not_found": [{"field_id": f, "reason": "nicht gefunden"}
                                                            for f in fids if f not in ITEMS], "warnings": []}
        return FakeResp(200, body(json_dumps(out)))


def json_dumps(o):
    return json.dumps(o, ensure_ascii=False)


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class BatchPipelineTests(unittest.TestCase):
    def setUp(self):
        self.data = GB.read_bytes()
        self.case, self.doc = pipeline.new_case_from_pdf(self.data, GB.name)

    def run_case(self, router, cache, case=None):
        return pipeline.run_ai_extraction(case or self.case, self.doc, client=prov(post=router), cache=cache)

    def test_merge_preserves_years_units_sources(self):
        r, cache = Router(), {}
        events = []
        self.assertTrue(pipeline.run_ai_extraction(self.case, self.doc, client=prov(post=r), cache=cache,
                                                   progress=events.append))
        self.assertTrue(all(len(c["fields"]) <= config.saia_batch_fields() for c in r.calls))
        self.assertTrue(all(c["max_tokens"] < 16000 for c in r.calls))  # kleines Budget je Batch
        for y, v in ((2024, 35267.0), (2023, 31727.0)):
            bs = self.case.get("bilanzsumme", y)
            self.assertEqual(bs.value_original, v)
            self.assertEqual(bs.pdf_page, 211)
            self.assertEqual(bs.unit, "Mio.")
            self.assertEqual(bs.currency, "EUR")
            self.assertIn("Batch H-Bil", bs.source)
        self.assertEqual(self.case.get("eigenkapital", 2023).value_original, 19999.0)
        self.assertEqual(self.case.extraction_state["status"], "vollständig")
        self.assertTrue(any(e["event"] == "batch_start" for e in events))
        self.assertTrue(all("elapsed_s" in e and "values_found" in e for e in events))
        log = self.case.extraction_log
        self.assertTrue(all("BERICHTSTEXT" not in json.dumps(x, default=str) for x in log))
        self.assertTrue(all(x["status"] == "ok" for x in log))

    def test_truncated_batch_is_split_not_adopted(self):
        r = Router({"bilanzsumme": "length_once"})
        self.assertTrue(self.run_case(r, {}))
        split = [x for x in self.case.extraction_log if x["status"] == "aufgeteilt"]
        self.assertTrue(split)
        self.assertEqual(split[0]["kind"], K_LENGTH)
        self.assertEqual(self.case.get("bilanzsumme", 2024).value_original, 35267.0)  # aus dem kleineren Batch
        # Budget wurde nicht erhöht
        sizes = [c["max_tokens"] for c in r.calls if "bilanzsumme" in c["fields"]]
        self.assertTrue(all(b <= sizes[0] for b in sizes[1:]))

    def test_always_truncated_is_never_adopted(self):
        r = Router({"bilanzsumme": "length"})
        self.assertTrue(self.run_case(r, {}))
        bs = self.case.get("bilanzsumme", 2024)
        self.assertEqual(bs.availability, AV_MISSING)
        self.assertIsNone(bs.effective_value)  # fehlend ist nicht null
        self.assertIn("unvollständig", bs.note)
        self.assertEqual(self.case.extraction_state["status"], "unvollständig")

    def test_partial_failure_keeps_values_and_resume_repeats_only_failed(self):
        cache: dict = {}
        r1 = Router({"bilanzsumme": "timeout"})
        self.assertTrue(self.run_case(r1, cache))
        st = self.case.extraction_state
        self.assertEqual(st["status"], "unvollständig")
        self.assertTrue(any(k == K_TIMEOUT for k in st["failed"].values()))
        self.assertEqual(self.case.get("umsatz", 2024).value_original, 21586.0)  # anderer Batch erhalten
        miss = self.case.get("bilanzsumme", 2024)
        self.assertEqual(miss.status, STATUS_MISSING)
        self.assertIsNone(miss.effective_value)
        self.assertIn("Fortsetzen", miss.note)
        ok_keys = {x["cache_key"] for x in self.case.extraction_log if x["status"] == "ok"}
        ok_a = {x["batch_id"] for x in self.case.extraction_log if x["status"] == "ok" and x["batch_id"].startswith("A-")}
        n_calls_1 = len(r1.calls)
        n_before = len(self.case.extraction_log)
        # Fortsetzen: Dienst antwortet wieder
        r2 = Router()
        self.assertTrue(self.run_case(r2, cache))
        self.assertLess(len(r2.calls), n_calls_1)
        resumed_log = self.case.extraction_log[n_before:]
        resent = [x["batch_id"] for x in resumed_log if x["status"] == "ok" and x["cache_key"] in ok_keys]
        self.assertEqual(resent, [])  # erfolgreiche Batches nicht erneut gesendet
        self.assertTrue(ok_a)
        self.assertTrue(all(x["status"] == "cache" for x in resumed_log if x["batch_id"] in ok_a))
        sent_fields = {f for c in r2.calls for f in c["fields"]}
        self.assertIn("bilanzsumme", sent_fields)
        self.assertNotIn("umsatz", sent_fields)  # erfolgreicher GuV-Batch kam aus dem Cache
        self.assertEqual(self.case.get("bilanzsumme", 2024).value_original, 35267.0)
        self.assertEqual(self.case.extraction_state["status"], "vollständig")
        # Batch mit vorherigem Timeout wurde beim Fortsetzen verkleinert gesendet
        self.assertTrue(all(len(c["fields"]) <= 4 for c in r2.calls if "bilanzsumme" in c["fields"]))

    def test_total_failure_keeps_previous_values(self):
        cache: dict = {}
        self.assertTrue(self.run_case(Router(), cache))
        n = len(self.case.values)
        post = FakeHttp([FakeResp(401, {"message": "No API key found in request"})] * 5)
        case2 = self.case
        case2.extraction_state = {}
        cache2: dict = {}
        self.assertFalse(pipeline.run_ai_extraction(case2, self.doc, client=prov(post=post), cache=cache2))
        self.assertEqual(len(case2.values), n)  # nichts gelöscht
        self.assertEqual(len(post.calls), 1)    # Authentifizierungsfehler: restliche Batches nicht gesendet
        self.assertEqual(case2.extraction_state["status"], "fehlgeschlagen")

    def test_conflicting_values_are_flagged(self):
        from bilanzanalyse.models import ExtractedValue
        from bilanzanalyse.pipeline import combine_batch_values

        a = ExtractedValue(field_id="bilanzsumme", fiscal_year=2024, value_original=35267.0, value_as_printed="35.267",
                           unit="Mio.", pdf_page=211, source="KI (saia m, Batch H-Bil-S1-F1)", source_doc_id="D1",
                           availability=AV_VALUE, evidence_check="zeile")
        b = ExtractedValue(field_id="bilanzsumme", fiscal_year=2024, value_original=30000.0, value_as_printed="30.000",
                           unit="Mio.", pdf_page=236, source="KI (saia m, Batch H-Bil-S2-F1)", source_doc_id="D1",
                           availability=AV_VALUE, evidence_check="gefunden")
        c = ExtractedValue(field_id="bilanzsumme", fiscal_year=2023, value_original=31727.0, value_as_printed="31.727",
                           unit="Mio.", pdf_page=211, source="x", source_doc_id="D1", availability=AV_VALUE)
        out, msgs = combine_batch_values([a, b, c])
        self.assertEqual(len(out), 2)  # Jahre bleiben getrennt
        v = [x for x in out if x.fiscal_year == 2024][0]
        self.assertEqual(v.status, STATUS_UNCLEAR)
        self.assertIn("Widersprüchliche", v.note)
        self.assertIn("30.000", v.note)
        self.assertEqual(len(msgs), 1)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class ResumeUiTests(unittest.TestCase):
    """Oberfläche: „Extraktion fortsetzen“ nur auf Klick, mit Fortschritt; Rerun startet keinen Lauf."""

    def test_resume_button_progress_and_no_rerun_start(self):
        from pathlib import Path

        from streamlit.testing.v1 import AppTest

        root = Path(__file__).resolve().parents[1]
        case, doc = pipeline.new_case_from_pdf(GB.read_bytes(), GB.name)
        case.extraction_state = {"status": "unvollständig", "n_ok": 9, "n_batches": 10, "n_failed": 1,
                                 "failed": {"H-Bil-S1-F1": K_TIMEOUT}}
        calls = []

        def fake_run(c, d, cache=None, prev_doc=None, progress=None, client=None):
            calls.append(progress)
            progress({"event": "batch_start", "batch_id": "H-Bil-S1-F1a", "group": "Bilanz", "pages": [211, 212],
                      "n_fields": 4, "chars": 2800, "max_tokens": 2860, "done": 0, "total": 2, "elapsed_s": 0.1,
                      "values_found": 0})
            progress({"event": "batch_done", "batch_id": "H-Bil-S1-F1a", "group": "Bilanz", "status": "ok",
                      "done": 1, "total": 2, "elapsed_s": 1.0, "values_found": 8})
            c.extraction_state = {"status": "vollständig", "n_ok": 10, "n_batches": 10, "n_failed": 0, "failed": {},
                                  "elapsed_s": 1.0}
            return True

        with mock.patch("bilanzanalyse.ui.pages.run_ai_extraction", side_effect=fake_run), \
                mock.patch.object(config, "config_problem", return_value=None):
            at = AppTest.from_file(str(root / "tests" / "page_driver.py"), default_timeout=60)
            at.session_state["analysis_case"] = case
            at.session_state["analysis_doc"] = doc
            at.session_state["session_initialized"] = True
            at.session_state["_test_page"] = "report"
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(any("unvollständig" in w.value for w in at.warning))
            at.run()  # Rerun ohne Klick
            self.assertEqual(calls, [])
            at.button(key="btn_extract_resume").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(len(calls), 1)
            self.assertIsNotNone(calls[0])  # Fortschrittsanzeige angebunden
            self.assertFalse(at.session_state["extraction_running"])
            at.run()
            self.assertEqual(len(calls), 1)  # kein zweiter Start durch Rerun


class PrefilterTests(unittest.TestCase):
    def test_unknown_field_id_dropped_not_whole_answer(self):
        from bilanzanalyse.extraction import ExtractionOut, call_model

        out = {"meta": META, "items": [_item("bilanzsumme", 2024, "Aktiva insgesamt", "35.267", 211, "x"),
                                       _item("flüssige_mittel", 2024, "Zahlungsmittel", "2.889", 211, "y")],
               "not_found": [{"field_id": "fluessige-mittel", "reason": "r"},
                             {"field_id": "materialaufwand [Anhang]", "reason": "nicht separat"}], "warnings": []}
        post = FakeHttp([FakeResp(200, body(json.dumps(out, ensure_ascii=False)))])
        res, info = call_model("U", provider=prov(post=post))
        self.assertIsInstance(res, ExtractionOut)
        self.assertEqual([i.field_id for i in res.items], ["bilanzsumme"])
        self.assertEqual(len(post.calls), 1)  # kein Reparaturaufruf nötig
        self.assertEqual(len(info["dropped_entries"]), 3)
        self.assertEqual([n.field_id for n in res.not_found], ["materialaufwand"])  # Zusatz bereinigt

    def test_other_schema_errors_still_rejected(self):
        from bilanzanalyse.extraction import call_model

        bad = {"meta": META, "items": [dict(_item("bilanzsumme", 2024, "A", "1", 211, "x"), availability="vielleicht")],
               "not_found": [], "warnings": []}
        post = FakeHttp([FakeResp(200, body(json.dumps(bad)))] * 2)
        with self.assertRaises(ProviderError) as ctx:
            call_model("U", provider=prov(post=post))
        self.assertEqual(ctx.exception.kind, "ungueltig")
