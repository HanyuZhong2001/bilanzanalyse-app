"""Tests der SAIA-Anbindung, Fehlerbehandlung, Schema-Validierung, Diagnose und Definitionsverknüpfungen.

Alle HTTP-Antworten sind SIMULIERT (keine Netzwerkaufrufe, kein Schlüssel). Sie prüfen die Verarbeitung, nicht die
Extraktionsqualität eines SAIA-Modells.
"""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

import requests

from bilanzanalyse import config, pipeline
from bilanzanalyse.calc.engine import analyze
from bilanzanalyse.calc.ratios import METRIC_BY_ID
from bilanzanalyse.definitions import METRIC_TRACE, OPEN_POINTS, TERMS, all_referenced_ids
from bilanzanalyse.demo.builder import build_demo_case
from bilanzanalyse.extraction import ExtractionOut, cache_key
from bilanzanalyse.fields import FIELD_BY_ID
from bilanzanalyse.llm_providers import (
    ProviderError,
    ProviderIdentity,
    SaiaProvider,
    diagnose,
    extract_json_text,
    get_provider,
    parse_structured,
)
from bilanzanalyse.trace import build_trace

from test_app import GB, JA, simulated_response  # noqa: E402

SECRET = "sk-test-geheim-0815"


class FakeResp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def chat_body(content, finish="stop", model="qwen3.6-35b-a3b"):
    return {"model": model, "choices": [{"message": {"role": "assistant", "content": content},
                                         "finish_reason": finish}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


class FakeHttp:
    """Gibt vorbereitete Antworten der Reihe nach zurück und protokolliert Anfragen."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def provider(post=None, get=None, **kw):
    kw.setdefault("api_key", SECRET)
    return SaiaProvider(base_url="https://chat-ai.academiccloud.de/v1", model="qwen3.6-35b-a3b", http_post=post,
                        http_get=get, sleep=lambda s: None, **kw)


VALID_JSON = simulated_response().model_dump_json()


class ConfigTests(unittest.TestCase):
    def setUp(self):
        # lokale .streamlit/secrets.toml ausblenden: nur Umgebungsvariablen prüfen
        patcher = mock.patch.object(config, "_secrets_value", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_secrets_take_priority_over_env(self):
        with mock.patch.object(config, "_secrets_value", side_effect=lambda n: "aus-secrets" if n == "SAIA_MODEL"
                               else None), mock.patch.dict(os.environ, {"SAIA_MODEL": "aus-umgebung"}):
            self.assertEqual(config.saia_model(), "aus-secrets")

    def test_defaults_and_priority(self):
        with mock.patch.dict(os.environ, {"LLM_PROVIDER": "", "SAIA_MODEL": "", "GWDG_API_KEY": "", "SAIA_TIMEOUT": "",
                                          "SAIA_MAX_TOKENS": ""}, clear=False), \
                mock.patch.object(config, "_secrets_value", return_value=None):
            self.assertEqual(config.provider(), "saia")
            self.assertEqual(config.saia_base_url(), "https://chat-ai.academiccloud.de/v1")
            self.assertEqual(config.saia_model(), "gemma-4-31b-it")
            self.assertEqual(config.saia_timeout(), 1000.0)
            self.assertEqual(config.saia_max_tokens(), 32000)
            self.assertIsNone(config.gwdg_api_key())
            self.assertIn("GWDG_API_KEY", config.config_problem())
        with mock.patch.dict(os.environ, {"GWDG_API_KEY": "DEIN_GWDG_API_KEY"}):
            self.assertIsNone(config.gwdg_api_key())  # Platzhalter zählt nicht
        with mock.patch.dict(os.environ, {"GWDG_API_KEY": SECRET, "SAIA_MODEL": "qwen3-30b-a3b-instruct-2507",
                                          "SAIA_BASE_URL": "https://chat-ai.academiccloud.de/v1/"}):
            self.assertEqual(config.gwdg_api_key(), SECRET)
            self.assertEqual(config.saia_model(), "qwen3-30b-a3b-instruct-2507")
            self.assertFalse(config.saia_base_url().endswith("/"))
            self.assertIsNone(config.config_problem())
            status = json.dumps(config.api_status())
            self.assertNotIn(SECRET, status)
            self.assertNotIn(SECRET, config.data_flow_text())

    def test_invalid_provider_and_no_fallback(self):
        with mock.patch.dict(os.environ, {"LLM_PROVIDER": "openai"}):
            self.assertIn("ungültig", config.config_problem())
            with self.assertRaises(ProviderError):
                get_provider()
        with mock.patch.dict(os.environ, {"LLM_PROVIDER": "saia", "ANTHROPIC_API_KEY": "sk-ant-echt",
                                          "GWDG_API_KEY": ""}):
            # Ein vorhandener Anthropic-Schlüssel führt nicht zu einem automatischen Wechsel
            self.assertIsNotNone(config.config_problem())
            self.assertIsInstance(get_provider(), SaiaProvider)

    def test_data_flow_mentions_saia(self):
        with mock.patch.dict(os.environ, {"LLM_PROVIDER": "saia"}):
            text = config.data_flow_text()
            self.assertIn("SAIA", text)
            self.assertIn("chat-ai.academiccloud.de", text)


class ParsingTests(unittest.TestCase):
    def test_strip_think_and_fences(self):
        raw = "<think>Überlegung {x}</think>\n```json\n" + VALID_JSON + "\n```"
        obj = parse_structured(raw, ExtractionOut)
        self.assertEqual(obj.items[0].field_id, "bilanzsumme")
        self.assertTrue(extract_json_text("Hier: {\"a\": 1} Ende").startswith("{"))

    def test_schema_errors_are_reported(self):
        bad = json.loads(VALID_JSON)
        bad["items"][0]["field_id"] = "erfundenes_feld"
        del bad["items"][1]["pdf_page"]
        with self.assertRaises(ValueError) as ctx:
            parse_structured(json.dumps(bad), ExtractionOut)
        self.assertIn("Schemafehler", str(ctx.exception))
        with self.assertRaises(ValueError):
            parse_structured("keine Antwort", ExtractionOut)
        with self.assertRaises(ValueError):
            parse_structured('{"meta": ', ExtractionOut)


class SaiaProviderTests(unittest.TestCase):
    def test_success_request_shape(self):
        post = FakeHttp([FakeResp(200, chat_body(VALID_JSON))])
        obj, info = provider(post).generate_structured("SYSTEM", "USER", ExtractionOut)
        self.assertIsInstance(obj, ExtractionOut)
        self.assertFalse(info["format_repair"])
        self.assertEqual(info["provider"], "saia")
        call = post.calls[0]
        self.assertEqual(call["url"], "https://chat-ai.academiccloud.de/v1/chat/completions")
        self.assertEqual(call["headers"]["Authorization"], f"Bearer {SECRET}")
        self.assertEqual(call["json"]["model"], "qwen3.6-35b-a3b")
        self.assertNotIn("response_format", call["json"])  # nicht dokumentiert -> standardmäßig aus
        self.assertIn("saia_json_v1", call["json"]["messages"][0]["content"])
        self.assertEqual(call["json"]["messages"][1]["content"], "USER")

    def test_json_mode_only_when_configured(self):
        post = FakeHttp([FakeResp(200, chat_body(VALID_JSON))])
        provider(post, response_format="json_object").generate_structured("S", "U", ExtractionOut)
        self.assertEqual(post.calls[0]["json"]["response_format"], {"type": "json_object"})

    def test_one_format_repair(self):
        post = FakeHttp([FakeResp(200, chat_body("Ich habe folgende Werte gefunden: Bilanzsumme 35.267")),
                         FakeResp(200, chat_body(VALID_JSON))])
        obj, info = provider(post).generate_structured("S", "U", ExtractionOut)
        self.assertTrue(info["format_repair"])
        self.assertEqual(len(post.calls), 2)
        self.assertEqual(post.calls[1]["json"]["messages"][-1]["role"], "user")
        self.assertEqual(info["input_tokens"], 200)

    def test_invalid_twice_is_not_accepted(self):
        post = FakeHttp([FakeResp(200, chat_body("{kaputt")), FakeResp(200, chat_body('{"meta": {}}'))])
        with self.assertRaises(ProviderError) as ctx:
            provider(post).generate_structured("S", "U", ExtractionOut)
        self.assertEqual(ctx.exception.kind, "ungueltig")
        self.assertEqual(len(post.calls), 2)  # höchstens ein Reparaturversuch

    def test_truncated_is_not_accepted(self):
        post = FakeHttp([FakeResp(200, chat_body(VALID_JSON[:500], finish="length"))])
        with self.assertRaises(ProviderError) as ctx:
            provider(post).generate_structured("S", "U", ExtractionOut)
        self.assertEqual(ctx.exception.kind, "abgeschnitten")
        self.assertEqual(len(post.calls), 1)

    def test_http_errors(self):
        cases = [(401, {"message": "No API key found in request"}, "authentifizierung"),
                 (404, {"detail": "Service or model not specified"}, "modell"),
                 (400, {"error": {"message": "bad param"}}, "anfrage")]
        for code, body, kind in cases:
            post = FakeHttp([FakeResp(code, body)])
            with self.assertRaises(ProviderError) as ctx:
                provider(post).chat([{"role": "user", "content": "x"}])
            self.assertEqual(ctx.exception.kind, kind, code)
            self.assertNotIn(SECRET, str(ctx.exception))
            self.assertEqual(len(post.calls), 1)  # keine Wiederholung

    def test_rate_limit_retries_limited(self):
        sleeps = []
        post = FakeHttp([FakeResp(429, {"error": {"message": "limit"}}, {"Retry-After": "1"})] * 3)
        prov = SaiaProvider(api_key=SECRET, http_post=post, sleep=sleeps.append)
        with self.assertRaises(ProviderError) as ctx:
            prov.chat([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.kind, "ratelimit")
        self.assertEqual(len(post.calls), 3)  # 1 + 2 Wiederholungen
        self.assertEqual(sleeps, [1.0, 1.0])

    def test_rate_limit_then_success(self):
        post = FakeHttp([FakeResp(429, {}, {"Retry-After": "2"}), FakeResp(200, chat_body("ok"))])
        content, _ = provider(post).chat([{"role": "user", "content": "x"}])
        self.assertEqual(content, "ok")

    def test_long_retry_after_not_waited(self):
        post = FakeHttp([FakeResp(429, {}, {"Retry-After": "3600"})])
        with self.assertRaises(ProviderError):
            provider(post).chat([{"role": "user", "content": "x"}])
        self.assertEqual(len(post.calls), 1)

    def test_timeout_not_repeated_for_generation(self):
        post = FakeHttp([requests.exceptions.ReadTimeout("zu langsam")])
        with self.assertRaises(ProviderError) as ctx:
            provider(post).chat([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.kind, "zeit")
        self.assertEqual(len(post.calls), 1)

    def test_missing_key(self):
        with self.assertRaises(ProviderError) as ctx:
            provider(FakeHttp([]), api_key="").chat([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.kind, "konfiguration")

    def test_cache_key_depends_on_provider_and_model(self):
        a = ProviderIdentity("saia", "https://chat-ai.academiccloud.de/v1", "qwen3.6-35b-a3b", "p")
        b = ProviderIdentity("saia", "https://chat-ai.academiccloud.de/v1", "qwen3-30b-a3b-instruct-2507", "p")
        c = ProviderIdentity("anthropic", "Anthropic API", "qwen3.6-35b-a3b", "p")
        keys = {cache_key("h", "haupt", [1, 2], ["umsatz"], i) for i in (a, b, c)}
        self.assertEqual(len(keys), 3)
        self.assertEqual(cache_key("h", "haupt", [1, 2], ["umsatz"], a), cache_key("h", "haupt", [1, 2], ["umsatz"], a))


class DiagnosisTests(unittest.TestCase):
    def test_all_steps_ok(self):
        get = FakeHttp([FakeResp(200, {"object": "list", "data": [
            {"id": "qwen3.6-35b-a3b", "status": "ready", "input": ["text", "image"], "output": ["text"]}]})])
        post = FakeHttp([FakeResp(200, chat_body("bereit")),
                         FakeResp(200, chat_body('{"status": "ok", "jahr": 2024, "betrag": 1234.5}'))])
        steps = diagnose(provider(post, get))
        self.assertEqual([s.state for s in steps], ["ok", "ok", "ok", "ok"])
        self.assertTrue(all(SECRET not in s.detail for s in steps))
        self.assertEqual(get.calls[0]["url"], "https://chat-ai.academiccloud.de/v1/models")

    def test_missing_key_skips_network(self):
        get, post = FakeHttp([]), FakeHttp([])
        steps = diagnose(provider(post, get, api_key=""))
        self.assertEqual(steps[0].state, "fehler")
        self.assertEqual([s.state for s in steps[1:]], ["übersprungen"] * 3)
        self.assertEqual(get.calls + post.calls, [])

    def test_model_not_listed(self):
        get = FakeHttp([FakeResp(200, {"data": [{"id": "qwen3-30b-a3b-instruct-2507"}]})])
        steps = diagnose(provider(FakeHttp([]), get))
        self.assertEqual(steps[1].state, "fehler")
        self.assertIn("qwen3-30b-a3b-instruct-2507", steps[1].detail)

    def test_invalid_json_answer(self):
        get = FakeHttp([FakeResp(200, {"data": [{"id": "qwen3.6-35b-a3b"}]})])
        post = FakeHttp([FakeResp(200, chat_body("bereit")), FakeResp(200, chat_body("Status ok, Jahr 2024"))])
        steps = diagnose(provider(post, get))
        self.assertEqual(steps[3].state, "fehler")


@unittest.skipUnless(GB.exists() and JA.exists(), "Henkel-PDFs nicht vorhanden")
class SaiaPipelineTests(unittest.TestCase):
    """PDF -> SAIA-Extraktion (simulierte HTTP-Antwort) -> Rohwerte -> Rechenkern -> PDF-Bericht."""

    def test_pipeline_with_saia_and_cache(self):
        from bilanzanalyse.pdf_export import build_pdf

        data = GB.read_bytes()
        case, doc = pipeline.new_case_from_pdf(data, GB.name)
        post = FakeHttp([FakeResp(200, chat_body(VALID_JSON))] * 6)
        prov = provider(post)
        cache: dict = {}
        self.assertTrue(pipeline.run_ai_extraction(case, doc, client=prov, cache=cache))
        n = len(post.calls)
        self.assertGreaterEqual(n, 1)
        sent = post.calls[0]["json"]["messages"][1]["content"]
        self.assertIn('<seite pdf="211"', sent)
        self.assertNotIn("18108", sent)
        bs = case.get("bilanzsumme", 2024)
        self.assertEqual(bs.value_original, 35267.0)
        self.assertIn("saia", bs.source)
        self.assertEqual(case.extraction_log[0]["info"]["provider"], "saia")
        # erneuter Lauf (z. B. nach Rerun) -> Cache, kein weiterer HTTP-Aufruf
        case2, _ = pipeline.new_case_from_pdf(data, GB.name)
        self.assertTrue(pipeline.run_ai_extraction(case2, doc, client=prov, cache=cache))
        self.assertEqual(len(post.calls), n)
        # anderes Modell -> neuer Cache-Schlüssel
        post2 = FakeHttp([FakeResp(200, chat_body(VALID_JSON))] * 6)
        case3, _ = pipeline.new_case_from_pdf(data, GB.name)
        pipeline.run_ai_extraction(case3, doc, client=SaiaProvider(api_key=SECRET, model="qwen3-30b-a3b-instruct-2507",
                                                                   http_post=post2, sleep=lambda s: None), cache=cache)
        self.assertGreaterEqual(len(post2.calls), 1)
        pdf = build_pdf(case)
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_failed_saia_call_keeps_no_values(self):
        data = GB.read_bytes()
        case, doc = pipeline.new_case_from_pdf(data, GB.name)
        post = FakeHttp([FakeResp(401, {"message": "No API key found in request"})])
        self.assertFalse(pipeline.run_ai_extraction(case, doc, client=provider(post), cache={}))
        self.assertEqual(case.values, [])  # keine Beispieldaten als Ersatz
        self.assertTrue(any("401" in m[1] for m in case.messages))
        self.assertTrue(all(SECRET not in m[1] for m in case.messages))


class DefinitionTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = build_demo_case()
        cls.res = analyze(cls.case)

    def test_all_references_resolve(self):
        unknown = [x for x in all_referenced_ids()
                   if x not in FIELD_BY_ID and x not in TERMS and x not in OPEN_POINTS and x != "umbuchungen"]
        self.assertEqual(unknown, [])
        for mid in METRIC_BY_ID:
            self.assertIn(mid, METRIC_TRACE, mid)

    def test_trace_for_every_metric(self):
        for mid in METRIC_BY_ID:
            tv = build_trace(self.case, self.res, mid)
            for key in ("Formel", "Einheit", "Methodenprofil", "Formelversion", "Definitionsquelle",
                        "Bestätigungsstatus"):
                self.assertTrue(tv.header[key], (mid, key))
            self.assertTrue(tv.raw, mid)

    def test_f2_chain_follows_formelblatt(self):
        tv = build_trace(self.case, self.res, "liquiditaet_2_formelblatt")
        names = [t.term.term_id for t in tv.terms]
        self.assertEqual(names[:2], ["monetaeres_uv", "kurzfr_fk"])
        muv = tv.terms[0]
        plus = [c.ref for c in muv.components if c.sign == "+"]
        self.assertEqual(plus, ["fluessige_mittel", "kurzfr_finanzanlagen", "ford_lul", "sonst_kurzfr_fin_vw",
                                "ertragsteuerforderungen", "sonst_kurzfr_vw"])
        self.assertEqual(muv.values[2024], "6.916")
        self.assertIn("Vorgabe des Dozenten", tv.header["Bestätigungsstatus"])
        self.assertIn("OP-F02", {p.point_id for p in tv.open_points})
        row = next(r for r in tv.raw if r.field_id == "ford_lul" and r.year == 2024)
        self.assertEqual(row.used, "2.413")
        self.assertTrue(row.printed_page)
        self.assertTrue(row.evidence)

    def test_topf_a_shows_reclassifications(self):
        tv = build_trace(self.case, self.res, "roi")
        a = next(t for t in tv.terms if t.term.term_id == "topf_a")
        self.assertEqual(a.values[2024], "1.124")
        reg = next(c for c in a.components if c.ref == "umbuchungen")
        self.assertIn("U-2024-", reg.values[2024])

    def test_missing_input_shown_in_limits(self):
        from test_app import henkel_case

        case = henkel_case()
        res = analyze(case)
        tv = build_trace(case, res, "schuldentilgungsfaehigkeit")
        self.assertTrue(any("nicht berechenbar" in x for x in tv.limits[2024]))
        row = next(r for r in tv.raw if r.field_id == "abschreibungen_netto" and r.year == 2024)
        self.assertEqual(row.used, "fehlt")

    def test_pdf_contains_definitions(self):
        import io

        from pypdf import PdfReader

        from bilanzanalyse.pdf_export import build_pdf

        text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(
            build_pdf(self.case, self.res))).pages).split())
        for needle in ("Definitionsquelle", "Monetäres Umlaufvermögen", "Hinweise für Prüfer", "F2-Definition"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
