"""Schlanke Provider-Abstraktion für die KI-Extraktion (keine Rechenlogik, keine Kennzahlen).

- `SaiaProvider`: GWDG SAIA / Chat AI über die OpenAI-kompatible Schnittstelle (`POST {base}/chat/completions`,
  `GET {base}/models`, Bearer-Authentifizierung). Strukturierte Ausgabe ist in der SAIA-Doku nicht dokumentiert;
  das JSON-Format wird daher über den Prompt vorgegeben, die Antwort lokal gegen das Pydantic-Schema validiert und
  höchstens einmal gezielt zur Formatkorrektur zurückgegeben. `response_format={"type":"json_object"}` wird nur
  gesendet, wenn `SAIA_RESPONSE_FORMAT = "json_object"` konfiguriert ist.
- `AnthropicProvider`: optionaler vorhandener Zugang (strukturierte Ausgabe über `messages.parse`).

Es gibt keinen automatischen Wechsel zwischen Providern. Schlüssel erscheinen nie in Meldungen.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Type

from pydantic import BaseModel, ValidationError

from . import config

FORMAT_PROMPT_VERSION = "saia_json_v1"  # Datei prompts/saia_json_v1.txt
MAX_RETRIES = 2                          # zusätzliche Versuche bei 429/5xx/Zeitüberschreitung
MAX_RETRY_WAIT = 30.0                    # Sekunden


class ProviderError(Exception):
    """Verständliche Fehlermeldung (ohne Schlüssel) für die Oberfläche."""

    def __init__(self, message: str, kind: str = "fehler"):
        super().__init__(message)
        self.kind = kind  # konfiguration / authentifizierung / modell / ratelimit / zeit / verbindung / antwort / ...


@dataclass(frozen=True)
class ProviderIdentity:
    """Bestandteile des Cache-Schlüssels (ohne Schlüssel)."""

    provider: str
    base_url: str
    model: str
    params: str  # z. B. Temperatur/Antwortformat bzw. Effort


# --------------------------------------------------------------------------- Antwort-Parsing
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def extract_json_text(content: str) -> str:
    """Entfernt Denkblöcke und Codezäune und liefert den äußersten JSON-Objekttext."""
    text = _THINK.sub("", content or "").strip()
    text = _FENCE.sub("", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("Die Antwort enthält kein JSON-Objekt.")
    return text[start:end + 1]


def parse_structured(content: str, schema: Type[BaseModel]) -> BaseModel:
    """JSON lesen und gegen das Schema validieren. Wirft ValueError mit kurzer Fehlerbeschreibung."""
    raw = extract_json_text(content)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Ungültiges JSON (Zeile {exc.lineno}, Spalte {exc.colno}: {exc.msg}).") from exc
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        errs = exc.errors()
        parts = [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in errs[:8]]
        more = f" (+{len(errs) - 8} weitere)" if len(errs) > 8 else ""
        raise ValueError("Schemafehler: " + "; ".join(parts) + more) from exc


def format_instructions() -> str:
    from importlib import resources

    return resources.files("bilanzanalyse.prompts").joinpath(f"{FORMAT_PROMPT_VERSION}.txt").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- SAIA
def _requests():
    import requests

    return requests


def _error_message(resp) -> str:
    try:
        body = resp.json()
    except Exception:
        return ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or "")[:300]
        return str(body.get("message") or body.get("detail") or "")[:300]
    return ""


class SaiaProvider:
    name = config.PROVIDER_SAIA

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, model: Optional[str] = None,
                 timeout: Optional[float] = None, max_tokens: Optional[int] = None,
                 temperature: Optional[float] = None, response_format: Optional[str] = None,
                 http_post: Optional[Callable] = None, http_get: Optional[Callable] = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._key = api_key if api_key is not None else config.gwdg_api_key()
        self.base_url = (base_url or config.saia_base_url()).rstrip("/")
        self.model = model or config.saia_model()
        self.timeout = timeout or config.saia_timeout()
        self.max_tokens = max_tokens or config.saia_max_tokens()
        self.temperature = config.saia_temperature() if temperature is None else temperature
        self.response_format = response_format or config.saia_response_format()
        self._post = http_post
        self._get = http_get
        self._sleep = sleep

    # -- Identität für den Cache
    def identity(self) -> ProviderIdentity:
        return ProviderIdentity(self.name, self.base_url, self.model,
                                f"temp={self.temperature};max={self.max_tokens};rf={self.response_format};"
                                f"fmt={FORMAT_PROMPT_VERSION}")

    def _headers(self) -> dict:
        if not self._key:
            raise ProviderError("GWDG_API_KEY ist nicht konfiguriert (oder enthält noch den Platzhalter).",
                                "konfiguration")
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                "Accept": "application/json"}

    def _raise_for_status(self, resp, what: str) -> None:
        code = resp.status_code
        if code == 200:
            return
        detail = _error_message(resp)
        detail = f" Meldung des Dienstes: {detail}" if detail else ""
        if code == 401:
            raise ProviderError("Authentifizierung bei SAIA fehlgeschlagen (HTTP 401): GWDG_API_KEY fehlt, ist "
                                "ungültig oder abgelaufen.", "authentifizierung")
        if code == 403:
            raise ProviderError(f"Zugriff verweigert (HTTP 403) bei {what}.{detail}", "authentifizierung")
        if code == 404:
            raise ProviderError(f"Modell oder Endpunkt nicht gefunden (HTTP 404): Modell „{self.model}“ bzw. "
                                f"Basis-URL {self.base_url} prüfen.{detail}", "modell")
        if code == 429:
            raise ProviderError("Rate- oder Budgetlimit von SAIA erreicht (HTTP 429). Bitte später erneut versuchen "
                                f"(neue Konten laut GWDG-Doku: 1/Sekunde, 400/Stunde, 800/Tag).{detail}", "ratelimit")
        if code == 400:
            raise ProviderError(f"SAIA hat die Anfrage abgelehnt (HTTP 400).{detail}", "anfrage")
        if code >= 500:
            raise ProviderError(f"SAIA-Serverfehler (HTTP {code}) bei {what}. Bitte später erneut versuchen.",
                                "server")
        raise ProviderError(f"Unerwartete Antwort von SAIA (HTTP {code}) bei {what}.{detail}", "antwort")

    def _send(self, method: str, path: str, payload: Optional[dict] = None, timeout: Optional[float] = None):
        """HTTP-Aufruf mit begrenzten Wiederholungen bei 429, 5xx und Zeitüberschreitung."""
        req = _requests()
        url = f"{self.base_url}{path}"
        headers = self._headers()
        post = self._post or req.post
        get = self._get or req.get
        last: Optional[ProviderError] = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                if method == "GET":
                    resp = get(url, headers=headers, timeout=(10, timeout or 30))
                else:
                    resp = post(url, headers=headers, json=payload, timeout=(10, timeout or self.timeout))
            except req.exceptions.Timeout:
                last = ProviderError(f"Zeitüberschreitung nach {int(timeout or self.timeout)} s bei SAIA "
                                     f"({path}). Bei langen Seitentexten ggf. SAIA_TIMEOUT erhöhen.", "zeit")
                if method == "POST":
                    break  # lange Generierung nicht blind wiederholen
                wait = 2.0
            except req.exceptions.ConnectionError:
                last = ProviderError(f"Keine Verbindung zu {self.base_url}. Netzwerk bzw. SAIA_BASE_URL prüfen.",
                                     "verbindung")
                wait = 2.0
            except req.exceptions.RequestException as exc:
                raise ProviderError(f"HTTP-Fehler bei SAIA: {type(exc).__name__}.", "verbindung") from exc
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    try:
                        self._raise_for_status(resp, path)
                    except ProviderError as exc:
                        last = exc
                    retry_after = resp.headers.get("Retry-After") or resp.headers.get("ratelimit-reset")
                    should = (resp.headers.get("x-should-retry") or "true").lower() != "false"
                    try:
                        wait = float(retry_after) if retry_after else 2.0 * (attempt + 1)
                    except ValueError:
                        wait = 2.0 * (attempt + 1)
                    if not should or wait > MAX_RETRY_WAIT:
                        break
                else:
                    self._raise_for_status(resp, path)
                    return resp
            if attempt < MAX_RETRIES:
                self._sleep(wait)
        raise last or ProviderError("SAIA-Anfrage fehlgeschlagen.", "antwort")

    # -- öffentliche Operationen
    def list_models(self) -> list[dict]:
        resp = self._send("GET", "/models", timeout=30)
        try:
            data = resp.json().get("data", [])
        except Exception as exc:
            raise ProviderError("Die Modellliste von SAIA ist kein gültiges JSON.", "antwort") from exc
        return [m for m in data if isinstance(m, dict)]

    def chat(self, messages: list[dict], max_tokens: Optional[int] = None, json_mode: Optional[bool] = None,
             timeout: Optional[float] = None) -> tuple[str, dict]:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.temperature,
                                   "max_tokens": max_tokens or self.max_tokens, "stream": False}
        if json_mode if json_mode is not None else self.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}
        resp = self._send("POST", "/chat/completions", payload, timeout=timeout)
        try:
            body = resp.json()
            choice = body["choices"][0]
            content = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
        except Exception as exc:
            raise ProviderError("Die Antwort von SAIA hat nicht das erwartete Chat-Completions-Format.",
                                "antwort") from exc
        if finish == "length":
            raise ProviderError("Die Modellantwort wurde wegen der Längenbegrenzung abgeschnitten "
                                f"(max_tokens = {payload['max_tokens']}) und wird nicht übernommen. Weniger Seiten "
                                "senden oder SAIA_MAX_TOKENS erhöhen.", "abgeschnitten")
        if finish == "content_filter":
            raise ProviderError("Die Antwort wurde vom Inhaltsfilter des Dienstes blockiert.", "antwort")
        usage = body.get("usage") or {}
        info = {"provider": self.name, "base_url": self.base_url, "model": body.get("model") or self.model,
                "input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                "finish_reason": finish}
        return content, info

    def generate_structured(self, system: str, user: str, schema: Type[BaseModel]) -> tuple[BaseModel, dict]:
        """Ein Aufruf plus höchstens ein Format-Reparaturversuch. Gibt (Objekt, Info) zurück."""
        sys_full = system + "\n\n" + format_instructions()
        messages = [{"role": "system", "content": sys_full}, {"role": "user", "content": user}]
        content, info = self.chat(messages)
        try:
            parsed = parse_structured(content, schema)
            info["format_repair"] = False
            return parsed, info
        except ValueError as first:
            repair_msg = ("Deine letzte Antwort entsprach nicht dem verlangten Format. Fehler: " + str(first)[:900]
                          + "\nGib ausschließlich das korrigierte, vollständige JSON-Objekt nach dem vorgegebenen "
                            "Schema aus – ohne Erklärungen, ohne Markdown. Ändere keine Werte, Seiten oder Belege; "
                            "korrigiere nur das Format. Unzulässige field_id-Einträge entfernst du.")
            messages += [{"role": "assistant", "content": content[:60000]}, {"role": "user", "content": repair_msg}]
            content2, info2 = self.chat(messages)
            try:
                parsed = parse_structured(content2, schema)
            except ValueError as second:
                raise ProviderError("Die Modellantwort ist auch nach einem Format-Reparaturversuch nicht gültig "
                                    f"und wird nicht übernommen. {second}", "ungueltig") from second
            info2["format_repair"] = True
            info2["format_repair_reason"] = str(first)[:300]
            for k in ("input_tokens", "output_tokens"):
                if isinstance(info.get(k), int) and isinstance(info2.get(k), int):
                    info2[k] += info[k]
            return parsed, info2


# --------------------------------------------------------------------------- Anthropic (optional)
class AnthropicProvider:
    name = config.PROVIDER_ANTHROPIC

    def __init__(self, client=None, model: Optional[str] = None, effort: Optional[str] = None):
        self._client = client
        self.model = model or config.model_id()
        self.effort = effort or config.effort()
        self.base_url = "Anthropic API"

    def identity(self) -> ProviderIdentity:
        return ProviderIdentity(self.name, self.base_url, self.model, f"effort={self.effort}")

    def generate_structured(self, system: str, user: str, schema: Type[BaseModel]) -> tuple[BaseModel, dict]:
        import anthropic

        client = self._client
        if client is None:
            key = config.anthropic_api_key()
            if not key:
                raise ProviderError("Kein API-Schlüssel konfiguriert (ANTHROPIC_API_KEY).", "konfiguration")
            client = anthropic.Anthropic(api_key=key, timeout=300.0, max_retries=2)
        kwargs = dict(model=self.model, max_tokens=16000, system=system,
                      messages=[{"role": "user", "content": user}], output_format=schema,
                      output_config={"effort": self.effort})
        try:
            if self.model in config.FALLBACK_CAPABLE_MODELS:
                response = client.beta.messages.parse(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                      **kwargs)
            else:
                response = client.messages.parse(**kwargs)
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Der API-Schlüssel wurde abgelehnt (Authentifizierung fehlgeschlagen).",
                                "authentifizierung") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError("Der API-Zugang hat keine Berechtigung für dieses Modell bzw. diese Funktion.",
                                "authentifizierung") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"Modell '{self.model}' nicht gefunden. Bitte ANTHROPIC_MODEL prüfen.",
                                "modell") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("Rate-Limit bzw. Kontingent erreicht. Bitte später erneut versuchen.",
                                "ratelimit") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"Die API hat die Anfrage abgelehnt: {getattr(exc, 'message', exc)}",
                                "anfrage") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"API-Fehler (HTTP {exc.status_code}). Bitte später erneut versuchen.",
                                "server") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Keine Verbindung zur API. Netzwerk prüfen.", "verbindung") from exc
        stop = getattr(response, "stop_reason", None)
        if stop == "refusal":
            raise ProviderError("Die Anfrage wurde vom Modell abgelehnt (stop_reason=refusal).", "antwort")
        if stop == "max_tokens":
            raise ProviderError("Die Antwort wurde wegen der Längenbegrenzung abgeschnitten.", "abgeschnitten")
        parsed = getattr(response, "parsed_output", None)
        if parsed is None:
            raise ProviderError("Die API-Antwort enthielt kein gültiges strukturiertes Ergebnis.", "ungueltig")
        usage = getattr(response, "usage", None)
        return parsed, {"provider": self.name, "base_url": self.base_url, "model": getattr(response, "model", self.model),
                        "input_tokens": getattr(usage, "input_tokens", None),
                        "output_tokens": getattr(usage, "output_tokens", None), "format_repair": False}


# --------------------------------------------------------------------------- Auswahl
def get_provider(client=None):
    """Aktiver Provider laut Konfiguration. `client` (Anthropic-kompatibel) nur für Tests/optionalen Zugang."""
    if client is not None:
        if hasattr(client, "generate_structured"):
            return client
        return AnthropicProvider(client=client)
    p = config.provider()
    if p == config.PROVIDER_SAIA:
        return SaiaProvider()
    if p == config.PROVIDER_ANTHROPIC:
        return AnthropicProvider()
    raise ProviderError(config.config_problem() or "Unbekannter Provider.", "konfiguration")


# --------------------------------------------------------------------------- Diagnose (manuell)
class DiagnosisOut(BaseModel):
    status: str
    jahr: int
    betrag: float


@dataclass
class DiagStep:
    title: str
    state: str  # ok / fehler / übersprungen / hinweis
    detail: str


def diagnose(provider: Optional[SaiaProvider] = None) -> list[DiagStep]:
    """Vier getrennte Schritte; nur auf ausdrücklichen Klick. Keine PDF-Inhalte, kein Schlüssel in Meldungen."""
    steps: list[DiagStep] = []
    if config.provider() != config.PROVIDER_SAIA and provider is None:
        steps.append(DiagStep("1. Konfiguration", "hinweis", f"Aktiver Provider ist {config.provider_label()}; "
                              "die Diagnose prüft nur SAIA. LLM_PROVIDER = \"saia\" setzen."))
        return steps
    prov = provider or SaiaProvider()
    if not prov._key:
        steps.append(DiagStep("1. Konfiguration", "fehler", "GWDG_API_KEY fehlt oder enthält noch den Platzhalter. "
                              f"Basis-URL {prov.base_url}, Modell {prov.model}."))
        for t in ("2. Modellliste", "3. Kurzer Generierungsaufruf", "4. JSON-Testantwort"):
            steps.append(DiagStep(t, "übersprungen", "Ohne Schlüssel nicht ausgeführt."))
        return steps
    steps.append(DiagStep("1. Konfiguration", "ok", f"Schlüssel gesetzt (Wert wird nicht angezeigt). Basis-URL "
                          f"{prov.base_url}, Modell {prov.model}, Antwortformat {prov.response_format}."))
    try:
        models = prov.list_models()
        ids = {m.get("id"): m for m in models}
        if prov.model in ids:
            m = ids[prov.model]
            steps.append(DiagStep("2. Modellliste", "ok", f"{len(models)} Modelle erreichbar; „{prov.model}“ "
                                  f"vorhanden (Status {m.get('status')}, Eingabe {m.get('input')}, Ausgabe "
                                  f"{m.get('output')})."))
        else:
            steps.append(DiagStep("2. Modellliste", "fehler", f"{len(models)} Modelle erreichbar, aber „{prov.model}“ "
                                  "fehlt. Verfügbar u. a.: " + ", ".join(sorted(str(i) for i in ids)[:12])))
            for t in ("3. Kurzer Generierungsaufruf", "4. JSON-Testantwort"):
                steps.append(DiagStep(t, "übersprungen", "Gewähltes Modell nicht verfügbar."))
            return steps
    except ProviderError as exc:
        steps.append(DiagStep("2. Modellliste", "fehler", str(exc)))
        for t in ("3. Kurzer Generierungsaufruf", "4. JSON-Testantwort"):
            steps.append(DiagStep(t, "übersprungen", "Modellliste nicht erreichbar."))
        return steps
    try:
        t0 = time.monotonic()
        content, info = prov.chat([{"role": "user", "content": "Antworte nur mit dem Wort: bereit"}], max_tokens=64,
                                  json_mode=False, timeout=60)
        steps.append(DiagStep("3. Kurzer Generierungsaufruf", "ok" if content.strip() else "fehler",
                              f"Antwort nach {time.monotonic() - t0:.1f} s: „{_THINK.sub('', content).strip()[:60]}“ "
                              f"(Tokens ein/aus: {info.get('input_tokens')}/{info.get('output_tokens')})."))
    except ProviderError as exc:
        steps.append(DiagStep("3. Kurzer Generierungsaufruf", "fehler", str(exc)))
        steps.append(DiagStep("4. JSON-Testantwort", "übersprungen", "Generierung fehlgeschlagen."))
        return steps
    try:
        content, _ = prov.chat([{"role": "system", "content": "Du gibst ausschließlich ein JSON-Objekt aus."},
                                {"role": "user", "content": 'Gib genau dieses JSON-Objekt zurück: '
                                                            '{"status": "ok", "jahr": 2024, "betrag": 1234.5}'}],
                               max_tokens=200, timeout=60)
        obj = parse_structured(content, DiagnosisOut)
        ok = obj.status == "ok" and obj.jahr == 2024 and abs(obj.betrag - 1234.5) < 1e-9
        steps.append(DiagStep("4. JSON-Testantwort", "ok" if ok else "fehler",
                              "Strukturell gültig und inhaltlich wie erwartet." if ok else
                              f"Strukturell gültig, aber andere Werte: {obj.model_dump()}"
                              + f" (Antwortformat {prov.response_format})."))
    except ProviderError as exc:
        steps.append(DiagStep("4. JSON-Testantwort", "fehler", str(exc)))
    except ValueError as exc:
        steps.append(DiagStep("4. JSON-Testantwort", "fehler", f"Antwort nicht gültig: {exc}"))
    return steps
