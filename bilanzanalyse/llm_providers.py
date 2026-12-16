"""Schlanke Provider-Abstraktion für die KI-Extraktion (keine Rechenlogik, keine Kennzahlen).

- `SaiaProvider`: GWDG SAIA / Chat AI über die OpenAI-kompatible Schnittstelle (`POST {base}/chat/completions`,
  `GET {base}/models`, Bearer-Authentifizierung). Strukturierte Ausgabe ist in der SAIA-Doku nicht dokumentiert;
  das JSON-Format wird daher über den Prompt vorgegeben, die Antwort lokal gegen das Pydantic-Schema validiert und
  höchstens einmal gezielt zur Formatkorrektur zurückgegeben. `response_format={"type":"json_object"}` wird nur
  gesendet, wenn `SAIA_RESPONSE_FORMAT = "json_object"` konfiguriert ist.
- Modellprofile (`MODEL_PROFILES`): modellabhängige Zusatzparameter (nur dokumentierte und über SAIA geprüfte
  Schalter, z. B. Non-Thinking bei Qwen 3.6) und Reserve für die Denkphase im Ausgabebudget. Diagnose und Extraktion
  verwenden dasselbe Profil. Unbekannte Modelle erhalten keine Zusatzparameter.
- `AnthropicProvider`: optionaler vorhandener Zugang (strukturierte Ausgabe über `messages.parse`).

Es gibt keinen automatischen Wechsel zwischen Providern. Schlüssel und Berichtstexte erscheinen nie in Meldungen
oder Diagnosedaten.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Type

from pydantic import BaseModel, ValidationError

from . import config

FORMAT_PROMPT_VERSION = "saia_json_v1"  # Datei prompts/saia_json_v1.txt
MAX_RETRIES = 2                          # zusätzliche Versuche bei 429/5xx bzw. Verbindungsfehlern (nie bei Timeout)
MAX_RETRY_WAIT = 30.0                    # Sekunden

# Fehlerarten (ProviderError.kind)
K_CONFIG = "konfiguration"
K_AUTH = "authentifizierung"
K_MODEL = "modell"
K_PARAM = "parameter"          # HTTP 400/422: Anfrageparameter abgelehnt
K_CONTEXT = "kontext"          # HTTP 400/413: Eingabe + Ausgabebudget überschreiten das Kontextfenster
K_RATELIMIT = "ratelimit"
K_SERVER = "server"
K_TIMEOUT = "zeit"
K_CONNECTION = "verbindung"
K_LENGTH = "abgeschnitten"     # finish_reason = length
K_EMPTY = "leer"               # keine finale Antwort (content leer)
K_INVALID = "ungueltig"        # JSON/Schema auch nach Reparaturversuch ungültig
K_RESPONSE = "antwort"         # sonstige unerwartete Antwort

KIND_LABELS = {
    K_CONFIG: "Konfiguration", K_AUTH: "Authentifizierung", K_MODEL: "Modell/Endpunkt", K_PARAM: "Parameterfehler (HTTP)",
    K_CONTEXT: "Kontextüberschreitung", K_RATELIMIT: "Ratenlimit", K_SERVER: "Serverfehler", K_TIMEOUT: "Zeitüberschreitung",
    K_CONNECTION: "Verbindung", K_LENGTH: "abgeschnitten (finish_reason=length)", K_EMPTY: "leere finale Antwort",
    K_INVALID: "ungültiges JSON/Schema", K_RESPONSE: "unerwartete Antwort",
}


class ProviderError(Exception):
    """Verständliche Fehlermeldung (ohne Schlüssel, ohne Berichtstext) plus sichere Diagnosedaten."""

    def __init__(self, message: str, kind: str = "fehler", meta: Optional[dict] = None):
        super().__init__(message)
        self.kind = kind
        self.meta = dict(meta or {})


@dataclass(frozen=True)
class ProviderIdentity:
    """Bestandteile des Cache-Schlüssels (ohne Schlüssel)."""

    provider: str
    base_url: str
    model: str
    params: str  # z. B. Temperatur/Antwortformat/Profil bzw. Effort


# --------------------------------------------------------------------------- Modellprofile
@dataclass(frozen=True)
class ModelProfile:
    model: str
    reasoning: str                          # Beschreibung des Denkverhaltens
    thinking_off: Optional[dict] = None     # dokumentierter UND über SAIA geprüfter Schalter (Request-Zusatzfelder)
    reasoning_reserve: int = 0              # zusätzliche Ausgabetokens, wenn das Modell vor der Antwort denkt
    source: str = ""
    known: bool = True

    def extra_body(self, thinking_mode: str) -> dict:
        """Zusatzfelder für den Request. Nur bei dokumentiertem Schalter und Modus „aus“."""
        if thinking_mode == "aus" and self.thinking_off:
            return json.loads(json.dumps(self.thinking_off))
        return {}

    def reserve(self, thinking_mode: str) -> int:
        if thinking_mode == "aus" and self.thinking_off:
            return 0
        return self.reasoning_reserve

    def describe(self, thinking_mode: str) -> str:
        extra = self.extra_body(thinking_mode)
        sent = (f"gesendet: {json.dumps(extra)}" if extra else "keine Zusatzparameter gesendet")
        return f"{self.reasoning}; {sent}; Denkreserve {self.reserve(thinking_mode)} Tokens. Quelle: {self.source}"


_THINKING_RESERVE = 6000

MODEL_PROFILES: dict[str, ModelProfile] = {
    "qwen3.6-35b-a3b": ModelProfile(
        "qwen3.6-35b-a3b", "Thinking standardmäßig an (Modellkarte)",
        thinking_off={"chat_template_kwargs": {"enable_thinking": False}}, reasoning_reserve=_THINKING_RESERVE,
        source="Hugging-Face-Modellkarte Qwen/Qwen3.6-35B-A3B (chat_template_kwargs.enable_thinking); Wirkung über "
               "SAIA am 2026-12-16 geprüft (reasoning_tokens 0)"),
    "qwen3-30b-a3b-instruct-2507": ModelProfile(
        "qwen3-30b-a3b-instruct-2507", "Non-Thinking-Modell (GWDG-Modellübersicht)", reasoning_reserve=0,
        source="GWDG-Modellübersicht („operates in non-thinking mode“)"),
    "gemma-4-31b-it": ModelProfile(
        "gemma-4-31b-it", "Denkmodus nur mit <|think|>-Token im Systemprompt (Modellkarte); die App sendet es nicht",
        reasoning_reserve=1000,
        source="Hugging-Face-Modellkarte google/gemma-4-31B-it; SAIA /models: output text, thought; "
               "am 2026-12-16 reasoning_tokens 0 beobachtet"),
    "deepseek-v4.1-flash-1017": ModelProfile(
        "deepseek-v4.1-flash-1017", "Denkphase aktiv (SAIA /models: output text, thought); kein bei SAIA "
        "dokumentierter Schalter", reasoning_reserve=_THINKING_RESERVE,
        source="SAIA GET /models (2026-12-16); nicht in der GWDG-Modellübersicht beschrieben"),
    "deepseek-v4-flash-0731": ModelProfile(
        "deepseek-v4-flash-0731", "Denkphase aktiv (SAIA /models: output text, thought); kein bei SAIA "
        "dokumentierter Schalter", reasoning_reserve=_THINKING_RESERVE,
        source="GWDG-Modellübersicht; SAIA GET /models (2026-12-16)"),
}


def profile_for(model: str) -> ModelProfile:
    return MODEL_PROFILES.get(model) or ModelProfile(
        model, "unbekanntes Modell: Denkverhalten nicht geprüft", reasoning_reserve=2000,
        source="kein Profil hinterlegt – keine Zusatzparameter", known=False)


# --------------------------------------------------------------------------- Antwort-Parsing
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
_CONTEXT_PAT = re.compile(r"context length|context window|maximum context|max_model_len|too many tokens|"
                          r"prompt is too long|input is too long|exceeds? the (?:model'?s? )?(?:maximum|context)|"
                          r"reduce the length|token limit", re.I)


def extract_json_text(content: str) -> str:
    """Entfernt Denkblöcke und Codezäune und liefert den äußersten JSON-Objekttext."""
    text = _THINK.sub("", content or "").strip()
    text = _FENCE.sub("", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("Die Antwort enthält kein JSON-Objekt.")
    return text[start:end + 1]


def parse_structured(content: str, schema: Type[BaseModel],
                     prefilter: Optional[Callable[[Any], list[str]]] = None,
                     dropped: Optional[list[str]] = None) -> BaseModel:
    """JSON lesen und gegen das Schema validieren. Wirft ValueError mit kurzer Fehlerbeschreibung.

    `prefilter` darf vor der Validierung offensichtlich unzuordenbare Einträge entfernen (z. B. unbekannte Feld-IDs)
    und gibt deren Beschreibung zurück; das Schema selbst bleibt unverändert streng.
    """
    raw = extract_json_text(content)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Ungültiges JSON (Zeile {exc.lineno}, Spalte {exc.colno}: {exc.msg}).") from exc
    if prefilter is not None:
        removed = prefilter(data)
        if dropped is not None:
            dropped.extend(removed)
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
        if isinstance(err, str):
            return err[:300]
        return str(body.get("message") or body.get("detail") or "")[:300]
    return ""


def _usage_meta(body: dict) -> dict:
    usage = body.get("usage") or {}
    details = usage.get("completion_tokens_details") or {}
    return {"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens") if isinstance(details, dict) else None}


class SaiaProvider:
    name = config.PROVIDER_SAIA

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, model: Optional[str] = None,
                 timeout: Optional[float] = None, max_tokens: Optional[int] = None,
                 temperature: Optional[float] = None, response_format: Optional[str] = None,
                 thinking: Optional[str] = None,
                 http_post: Optional[Callable] = None, http_get: Optional[Callable] = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._key = api_key if api_key is not None else config.gwdg_api_key()
        self.base_url = (base_url or config.saia_base_url()).rstrip("/")
        self.model = model or config.saia_model()
        self.timeout = timeout or config.saia_timeout()
        self.max_tokens = max_tokens or config.saia_max_tokens()   # Obergrenze je Aufruf
        self.temperature = config.saia_temperature() if temperature is None else temperature
        self.response_format = response_format or config.saia_response_format()
        self.thinking = thinking or config.saia_thinking()
        self.profile = profile_for(self.model)
        self._post = http_post
        self._get = http_get
        self._sleep = sleep

    # -- Identität für den Cache
    def identity(self) -> ProviderIdentity:
        return ProviderIdentity(self.name, self.base_url, self.model,
                                f"temp={self.temperature};rf={self.response_format};"
                                f"extra={json.dumps(self.extra_body(), sort_keys=True)};fmt={FORMAT_PROMPT_VERSION}")

    def extra_body(self) -> dict:
        return self.profile.extra_body(self.thinking)

    def reasoning_reserve(self) -> int:
        return self.profile.reserve(self.thinking)

    def _headers(self) -> dict:
        if not self._key:
            raise ProviderError("GWDG_API_KEY ist nicht konfiguriert (oder enthält noch den Platzhalter).", K_CONFIG,
                                {"model": self.model})
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                "Accept": "application/json"}

    def _raise_for_status(self, resp, what: str, meta: dict) -> None:
        code = resp.status_code
        if code == 200:
            return
        detail_raw = _error_message(resp)
        meta = {**meta, "http_status": code, "service_message": detail_raw}
        detail = f" Meldung des Dienstes: {detail_raw}" if detail_raw else ""
        if code == 401:
            raise ProviderError("Authentifizierung bei SAIA fehlgeschlagen (HTTP 401): GWDG_API_KEY fehlt, ist "
                                "ungültig oder abgelaufen.", K_AUTH, meta)
        if code == 403:
            raise ProviderError(f"Zugriff verweigert (HTTP 403) bei {what}.{detail}", K_AUTH, meta)
        if code == 404:
            raise ProviderError(f"Modell oder Endpunkt nicht gefunden (HTTP 404): Modell „{self.model}“ bzw. "
                                f"Basis-URL {self.base_url} prüfen.{detail}", K_MODEL, meta)
        if code == 429:
            raise ProviderError("Rate- oder Budgetlimit von SAIA erreicht (HTTP 429). Bitte später erneut versuchen "
                                f"(neue Konten laut GWDG-Doku: 1/Sekunde, 400/Stunde, 800/Tag).{detail}", K_RATELIMIT,
                                meta)
        if code == 413 or (code in (400, 422) and _CONTEXT_PAT.search(detail_raw or "")):
            raise ProviderError(f"Kontextüberschreitung (HTTP {code}): Eingabetext plus Ausgabebudget "
                                f"(max_tokens = {meta.get('max_tokens')}) passen nicht in das Kontextfenster von "
                                f"„{self.model}“.{detail}", K_CONTEXT, meta)
        if code in (400, 422):
            raise ProviderError(f"SAIA hat Anfrageparameter abgelehnt (HTTP {code}).{detail}", K_PARAM, meta)
        if code >= 500:
            raise ProviderError(f"SAIA-Serverfehler (HTTP {code}) bei {what}. Bitte später erneut versuchen.{detail}",
                                K_SERVER, meta)
        raise ProviderError(f"Unerwartete Antwort von SAIA (HTTP {code}) bei {what}.{detail}", K_RESPONSE, meta)

    def _send(self, method: str, path: str, payload: Optional[dict] = None, timeout: Optional[float] = None,
              meta: Optional[dict] = None):
        """HTTP-Aufruf mit begrenzten Wiederholungen bei 429, 5xx und Verbindungsfehlern (nie bei Lese-Timeout)."""
        req = _requests()
        url = f"{self.base_url}{path}"
        headers = self._headers()
        post = self._post or req.post
        get = self._get or req.get
        meta = dict(meta or {})
        last: Optional[ProviderError] = None
        read_timeout = timeout or (30 if method == "GET" else self.timeout)
        for attempt in range(MAX_RETRIES + 1):
            t0 = time.monotonic()
            try:
                if method == "GET":
                    resp = get(url, headers=headers, timeout=(10, read_timeout))
                else:
                    resp = post(url, headers=headers, json=payload, timeout=(10, read_timeout))
            except req.exceptions.Timeout as exc:
                connect = isinstance(exc, req.exceptions.ConnectTimeout)
                last = ProviderError(
                    (f"Verbindungsaufbau zu {self.base_url} nach 10 s abgebrochen." if connect else
                     f"Zeitüberschreitung: keine Antwort von SAIA innerhalb des Lese-Timeouts von {int(read_timeout)} s "
                     f"({path}). Die Anfrage wird nicht automatisch wiederholt."),
                    K_CONNECTION if connect else K_TIMEOUT,
                    {**meta, "duration_s": round(time.monotonic() - t0, 1), "read_timeout_s": read_timeout})
                if method == "POST" and not connect:
                    break  # lange Generierung nicht blind wiederholen
                wait = 2.0
            except req.exceptions.ConnectionError:
                last = ProviderError(f"Keine Verbindung zu {self.base_url}. Netzwerk bzw. SAIA_BASE_URL prüfen.",
                                     K_CONNECTION, {**meta, "duration_s": round(time.monotonic() - t0, 1)})
                wait = 2.0
            except req.exceptions.RequestException as exc:
                raise ProviderError(f"HTTP-Fehler bei SAIA: {type(exc).__name__}.", K_CONNECTION, meta) from exc
            else:
                m = {**meta, "duration_s": round(time.monotonic() - t0, 1)}
                if resp.status_code == 429 or resp.status_code >= 500:
                    try:
                        self._raise_for_status(resp, path, m)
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
                    self._raise_for_status(resp, path, m)
                    resp._saia_duration = m["duration_s"]
                    return resp
            if attempt < MAX_RETRIES:
                self._sleep(wait)
        raise last or ProviderError("SAIA-Anfrage fehlgeschlagen.", K_RESPONSE, meta)

    # -- öffentliche Operationen
    def list_models(self) -> list[dict]:
        resp = self._send("GET", "/models", timeout=30, meta={"model": self.model})
        try:
            data = resp.json().get("data", [])
        except Exception as exc:
            raise ProviderError("Die Modellliste von SAIA ist kein gültiges JSON.", K_RESPONSE) from exc
        return [m for m in data if isinstance(m, dict)]

    def chat(self, messages: list[dict], max_tokens: Optional[int] = None, json_mode: Optional[bool] = None,
             timeout: Optional[float] = None, meta: Optional[dict] = None) -> tuple[str, dict]:
        """Ein Chat-Aufruf mit dem Modellprofil. Gibt (finaler Text, sichere Metadaten) zurück.

        Unterscheidet finish_reason=length (K_LENGTH) und leere finale Antwort (K_EMPTY); beide werden nie
        übernommen. Denkinhalte werden nicht zurückgegeben, nur ihr Umfang.
        """
        mt = int(max_tokens or self.max_tokens)
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.temperature,
                                   "max_tokens": mt, "stream": False}
        if json_mode if json_mode is not None else self.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}
        payload.update(self.extra_body())
        base_meta = {"model": self.model, "max_tokens": mt, "extra_params": sorted(self.extra_body()),
                     **(meta or {})}
        resp = self._send("POST", "/chat/completions", payload, timeout=timeout, meta=base_meta)
        try:
            body = resp.json()
            choice = body["choices"][0]
            msg = choice.get("message") or {}
            content = msg.get("content") or ""
            finish = choice.get("finish_reason")
        except Exception as exc:
            raise ProviderError("Die Antwort von SAIA hat nicht das erwartete Chat-Completions-Format.", K_RESPONSE,
                                {**base_meta, "http_status": resp.status_code}) from exc
        reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
        think_inline = sum(len(x) for x in _THINK.findall(content))
        final_text = _THINK.sub("", content).strip()
        info = {"provider": self.name, "base_url": self.base_url, "model": body.get("model") or self.model,
                **base_meta, **_usage_meta(body), "finish_reason": finish, "http_status": resp.status_code,
                "duration_s": getattr(resp, "_saia_duration", None), "content_chars": len(final_text),
                "reasoning_chars": len(reasoning) + think_inline}
        if finish == "length":
            if not final_text:
                raise ProviderError(
                    f"Ausgabebudget erschöpft, bevor eine finale Antwort begann (finish_reason=length, max_tokens = "
                    f"{mt}, davon Denk-Tokens: {info.get('reasoning_tokens')}). Keine Übernahme.", K_LENGTH,
                    {**info, "final_answer_empty": True})
            raise ProviderError(
                f"Die Modellantwort wurde wegen der Längenbegrenzung abgeschnitten (finish_reason=length, max_tokens = "
                f"{mt}) und wird nicht übernommen.", K_LENGTH, {**info, "final_answer_empty": False})
        if finish == "content_filter":
            raise ProviderError("Die Antwort wurde vom Inhaltsfilter des Dienstes blockiert.", K_RESPONSE, info)
        if not final_text:
            raise ProviderError(
                f"Das Modell hat keine finale Antwort geliefert (content leer, finish_reason={finish}, "
                f"Denk-Tokens: {info.get('reasoning_tokens')}).", K_EMPTY, info)
        return final_text, info

    def generate_structured(self, system: str, user: str, schema: Type[BaseModel], max_tokens: Optional[int] = None,
                            timeout: Optional[float] = None, meta: Optional[dict] = None,
                            prefilter: Optional[Callable[[Any], list[str]]] = None) -> tuple[BaseModel, dict]:
        """Ein Aufruf plus höchstens ein Format-Reparaturversuch. Gibt (Objekt, Info) zurück."""
        dropped: list[str] = []
        sys_full = system + "\n\n" + format_instructions()
        messages = [{"role": "system", "content": sys_full}, {"role": "user", "content": user}]
        content, info = self.chat(messages, max_tokens=max_tokens, timeout=timeout, meta=meta)
        try:
            parsed = parse_structured(content, schema, prefilter, dropped)
            info["format_repair"] = False
            if dropped:
                info["dropped_entries"] = dropped[:20]
            return parsed, info
        except ValueError as first:
            repair_msg = ("Deine letzte Antwort entsprach nicht dem verlangten Format. Fehler: " + str(first)[:900]
                          + "\nGib ausschließlich das korrigierte, vollständige JSON-Objekt nach dem vorgegebenen "
                            "Schema aus – ohne Erklärungen, ohne Markdown. Ändere keine Werte, Seiten oder Belege; "
                            "korrigiere nur das Format. Unzulässige field_id-Einträge entfernst du.")
            messages += [{"role": "assistant", "content": content[:60000]}, {"role": "user", "content": repair_msg}]
            try:
                content2, info2 = self.chat(messages, max_tokens=max_tokens, timeout=timeout, meta=meta)
            except ProviderError as exc:
                exc.meta["format_repair"] = True
                exc.meta["format_repair_reason"] = str(first)[:300]
                raise
            dropped.clear()
            try:
                parsed = parse_structured(content2, schema, prefilter, dropped)
            except ValueError as second:
                raise ProviderError("Die Modellantwort ist auch nach einem Format-Reparaturversuch nicht gültig "
                                    f"und wird nicht übernommen. {second}", K_INVALID,
                                    {**info2, "format_repair": True, "first_error": str(first)[:300]}) from second
            info2["format_repair"] = True
            info2["format_repair_reason"] = str(first)[:300]
            if dropped:
                info2["dropped_entries"] = dropped[:20]
            for k in ("input_tokens", "output_tokens", "reasoning_tokens"):
                if isinstance(info.get(k), int) and isinstance(info2.get(k), int):
                    info2[k] += info[k]
            if isinstance(info.get("duration_s"), (int, float)) and isinstance(info2.get("duration_s"), (int, float)):
                info2["duration_s"] = round(info["duration_s"] + info2["duration_s"], 1)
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

    def generate_structured(self, system: str, user: str, schema: Type[BaseModel], max_tokens: Optional[int] = None,
                            timeout: Optional[float] = None, meta: Optional[dict] = None,
                            prefilter=None) -> tuple[BaseModel, dict]:
        import anthropic

        client = self._client
        if client is None:
            key = config.anthropic_api_key()
            if not key:
                raise ProviderError("Kein API-Schlüssel konfiguriert (ANTHROPIC_API_KEY).", "konfiguration")
            client = anthropic.Anthropic(api_key=key, timeout=300.0, max_retries=2)
        kwargs = dict(model=self.model, max_tokens=max(int(max_tokens or 0), 16000), system=system,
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
    raise ProviderError(config.config_problem() or "Unbekannter Provider.", K_CONFIG)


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
    meta: dict = field(default_factory=dict)


def _meta_text(meta: dict) -> str:
    keys = [("http_status", "HTTP"), ("duration_s", "Laufzeit s"), ("max_tokens", "max_tokens"),
            ("finish_reason", "finish_reason"), ("input_tokens", "Tokens ein"), ("output_tokens", "Tokens aus"),
            ("reasoning_tokens", "davon Denk-Tokens")]
    parts = [f"{label} {meta[k]}" for k, label in keys if meta.get(k) is not None]
    return f" [{', '.join(parts)}]" if parts else ""


def diagnose(provider: Optional[SaiaProvider] = None) -> list[DiagStep]:
    """Vier getrennte Schritte mit demselben Modellprofil wie die Extraktion; nur auf ausdrücklichen Klick.

    Keine PDF-Inhalte, kein Schlüssel in Meldungen. Ein wegen des Tokenbudgets abgeschnittener Test wird als
    Hinweis (Verbindung funktioniert, Budget/Profil prüfen) gemeldet, nicht als Verbindungsfehler.
    """
    steps: list[DiagStep] = []
    if config.provider() != config.PROVIDER_SAIA and provider is None:
        steps.append(DiagStep("1. Konfiguration", "hinweis", f"Aktiver Provider ist {config.provider_label()}; "
                              "die Diagnose prüft nur SAIA. LLM_PROVIDER = \"saia\" setzen."))
        return steps
    prov = provider or SaiaProvider()
    prof = prov.profile
    if not prov._key:
        steps.append(DiagStep("1. Konfiguration", "fehler", "GWDG_API_KEY fehlt oder enthält noch den Platzhalter. "
                              f"Basis-URL {prov.base_url}, Modell {prov.model}."))
        for t in ("2. Modellliste", "3. Kurzer Generierungsaufruf", "4. JSON-Testantwort"):
            steps.append(DiagStep(t, "übersprungen", "Ohne Schlüssel nicht ausgeführt."))
        return steps
    steps.append(DiagStep("1. Konfiguration", "ok" if prof.known else "hinweis",
                          f"Schlüssel gesetzt (Wert wird nicht angezeigt). Basis-URL {prov.base_url}, Modell "
                          f"{prov.model}, Antwortformat {prov.response_format}, Lese-Timeout {int(prov.timeout)} s, "
                          f"SAIA_THINKING={prov.thinking}. Modellprofil: {prof.describe(prov.thinking)}"))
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
        steps.append(DiagStep("2. Modellliste", "fehler", str(exc), exc.meta))
        for t in ("3. Kurzer Generierungsaufruf", "4. JSON-Testantwort"):
            steps.append(DiagStep(t, "übersprungen", "Modellliste nicht erreichbar."))
        return steps

    reserve = prov.reasoning_reserve()
    budget3 = 64 + reserve
    try:
        content, info = prov.chat([{"role": "user", "content": "Antworte nur mit dem Wort: bereit"}],
                                  max_tokens=budget3, json_mode=False, timeout=min(prov.timeout, 120))
        steps.append(DiagStep("3. Kurzer Generierungsaufruf", "ok",
                              f"Antwort: „{content[:60]}“." + _meta_text(info), info))
    except ProviderError as exc:
        if exc.kind in (K_LENGTH, K_EMPTY):
            steps.append(DiagStep(
                "3. Kurzer Generierungsaufruf", "hinweis",
                "Verbindung und Modell antworten (HTTP 200), aber innerhalb des Testbudgets entstand keine "
                f"vollständige finale Antwort: {exc} Das ist kein Verbindungsfehler; das Denkverhalten des Modells "
                "braucht mehr Ausgabebudget bzw. einen dokumentierten Non-Thinking-Schalter (Modellprofil)."
                + _meta_text(exc.meta), exc.meta))
        else:
            steps.append(DiagStep("3. Kurzer Generierungsaufruf", "fehler", str(exc) + _meta_text(exc.meta),
                                  exc.meta))
            steps.append(DiagStep("4. JSON-Testantwort", "übersprungen", "Generierung fehlgeschlagen."))
            return steps
    try:
        content, info = prov.chat([{"role": "system", "content": "Du gibst ausschließlich ein JSON-Objekt aus."},
                                   {"role": "user", "content": 'Gib genau dieses JSON-Objekt zurück: '
                                                               '{"status": "ok", "jahr": 2024, "betrag": 1234.5}'}],
                                  max_tokens=200 + reserve, timeout=min(prov.timeout, 120))
        obj = parse_structured(content, DiagnosisOut)
        ok = obj.status == "ok" and obj.jahr == 2024 and abs(obj.betrag - 1234.5) < 1e-9
        steps.append(DiagStep("4. JSON-Testantwort", "ok" if ok else "fehler",
                              ("Strukturell gültig und inhaltlich wie erwartet." if ok else
                               f"Strukturell gültig, aber andere Werte: {obj.model_dump()}")
                              + f" (Antwortformat {prov.response_format})." + _meta_text(info), info))
    except ProviderError as exc:
        state = "hinweis" if exc.kind in (K_LENGTH, K_EMPTY) else "fehler"
        steps.append(DiagStep("4. JSON-Testantwort", state, str(exc) + _meta_text(exc.meta), exc.meta))
    except ValueError as exc:
        steps.append(DiagStep("4. JSON-Testantwort", "fehler", f"Antwort nicht gültig: {exc}"))
    steps.append(DiagStep("Hinweis", "hinweis", "Die Diagnose prüft nur Verbindung, Modellprofil und ein kurzes "
                          "JSON-Beispiel. Sie belegt keine erfolgreiche Extraktion aus einem Geschäftsbericht."))
    return steps
