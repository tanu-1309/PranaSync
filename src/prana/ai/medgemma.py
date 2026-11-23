"""Client for MedGemma, served as a separate inference service (a hosted endpoint or your own GPU server).

The portal never loads the model itself. It calls an OpenAI-style chat endpoint, so the host can be changed in settings alone
(Hugging Face Inference Endpoints, a vLLM server, and so on). Nothing here is used unless PRANA_MEDGEMMA_ENABLED is on, and
if MedGemma fails nothing else in the portal is affected. A failure is reported as a MedGemma failure; it is never answered by another model.

Settings (environment or .env; the key is never logged, returned or sent to the browser):
  PRANA_MEDGEMMA_ENABLED   1/true to switch it on
  PRANA_MEDGEMMA_URL       base address of the endpoint, e.g. https://<endpoint>/v1   (https is required unless it is localhost)
  PRANA_MEDGEMMA_KEY       the access token for that endpoint
  PRANA_MEDGEMMA_MODEL     default google/medgemma-1.5-4b-it
  PRANA_MEDGEMMA_VERSION   optional label recorded with each result (the endpoint may not report one)
  PRANA_MEDGEMMA_PATH      default /chat/completions
  PRANA_MEDGEMMA_CONNECT_TIMEOUT (10 s)   PRANA_MEDGEMMA_TIMEOUT (120 s)   PRANA_MEDGEMMA_RETRIES (2)   PRANA_MEDGEMMA_MAX_TOKENS (2048)
  PRANA_MEDGEMMA_SCALE_UP_TIMEOUT  seconds to ask a scale-to-zero endpoint to hold the request while it wakes (0 = do not ask)
"""
from __future__ import annotations

import http.client
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from pydantic import ValidationError

from prana.ai import guardrails
from prana.ai.facts import allowed_numbers, numbers_ok
from prana.ai.narrative import parse
from prana.ai.recommend import banned_hits
from prana.ai.schemas import Assessment, AssessmentDraft, ModelMetadata, SafeError
from prana.config import setting

log = logging.getLogger("prana.medgemma")
PROVIDER = "medgemma"
DEFAULT_MODEL = "google/medgemma-1.5-4b-it"
BACKOFF = (1.0, 3.0, 6.0)      # seconds to wait before retry 1, 2, 3
MAX_RETRY_AFTER = 10.0          # a longer "try again later" from the server is reported, not waited out
READY_TTL = 60.0                # how long a readiness result is reused
THINK = re.compile(r"<think>.*?</think>", re.S)
GEMMA_THOUGHT = re.compile(r"^\s*<unused94>.*?<unused95>", re.S)   # MedGemma 1.5 writes "<unused94> thought ... <unused95>" before its answer
GEMMA_OPEN = re.compile(r"^\s*<unused94>")                           # a thought that never closed means the reply was cut off before the answer
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Plain, patient-safe wording for each kind of failure. No internals, no addresses, no keys.
MESSAGES = {
    "disabled": "The medical AI model is not switched on.",
    "not_configured": "The medical AI model is not set up yet.",
    "insecure_url": "The medical AI model address must use a secure (https) connection.",
    "auth": "The medical AI model refused the connection. Its access setup needs to be checked.",
    "payment_required": "The medical AI service needs credit on its account before it can answer.",
    "rate_limit": "The medical AI model is receiving too many requests. Please try again in a moment.",
    "timeout": "The medical AI model took too long to answer. Please try again.",
    "unavailable": "The medical AI model is not available right now. Please try again later.",
    "bad_response": "The medical AI model returned an answer that could not be used.",
    "rejected": "The medical AI model's answer did not pass the safety checks, so it is not shown.",
}


class MedGemmaError(Exception):
    def __init__(self, kind: str, status: int | None = None):
        super().__init__(f"{kind}{f' (HTTP {status})' if status else ''}")
        self.kind, self.status = kind, status


@dataclass(frozen=True)
class Settings:
    url: str
    key: str
    model: str
    version: str | None
    path: str
    connect_timeout: float
    read_timeout: float
    retries: int
    max_tokens: int
    scale_up_timeout: int

    def __repr__(self) -> str:   # never show the key or the address in logs or tracebacks
        return f"Settings(model={self.model!r})"


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    latency_ms: int


def _num(name: str, default: float, cast=float):
    try:
        return cast(setting(name) or default)
    except (TypeError, ValueError):
        return default


def enabled() -> bool:
    return (setting("PRANA_MEDGEMMA_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def _settings() -> Settings:
    if not enabled():
        raise MedGemmaError("disabled")
    url, key = (setting("PRANA_MEDGEMMA_URL") or "").strip(), (setting("PRANA_MEDGEMMA_KEY") or "").strip()
    if not url or not key:
        raise MedGemmaError("not_configured")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or (parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS):
        raise MedGemmaError("insecure_url")
    return Settings(url=url, key=key, model=setting("PRANA_MEDGEMMA_MODEL") or DEFAULT_MODEL, version=setting("PRANA_MEDGEMMA_VERSION"),
                    path=setting("PRANA_MEDGEMMA_PATH") or "/chat/completions", connect_timeout=_num("PRANA_MEDGEMMA_CONNECT_TIMEOUT", 10),
                    read_timeout=_num("PRANA_MEDGEMMA_TIMEOUT", 120), retries=max(0, min(5, int(_num("PRANA_MEDGEMMA_RETRIES", 2, int)))),
                    max_tokens=int(_num("PRANA_MEDGEMMA_MAX_TOKENS", 2048, int)), scale_up_timeout=int(_num("PRANA_MEDGEMMA_SCALE_UP_TIMEOUT", 0, int)))


def _sleep(seconds: float) -> None:   # one place to replace in tests
    time.sleep(seconds)


def _request(cfg: Settings, body: dict) -> tuple[int, dict, bytes]:
    """One HTTP call with a short connect timeout and a longer read timeout."""
    u = urlsplit(cfg.url.rstrip("/") + cfg.path)
    conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(u.hostname, u.port, timeout=cfg.connect_timeout)
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {cfg.key}"}
    if cfg.scale_up_timeout > 0:
        headers["X-Scale-Up-Timeout"] = str(cfg.scale_up_timeout)
    try:
        conn.connect()
        conn.sock.settimeout(cfg.read_timeout)
        conn.request("POST", u.path + (f"?{u.query}" if u.query else ""), body=json.dumps(body), headers=headers)
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def chat(system: str, user: str, max_tokens: int | None = None) -> ChatResult:
    """One model answer, with controlled retries. Raises MedGemmaError(kind) on any failure."""
    cfg = _settings()
    body = {"model": cfg.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens or cfg.max_tokens, "temperature": 0}
    attempts, last = cfg.retries + 1, MedGemmaError("unavailable")
    for i in range(attempts):
        started = time.monotonic()
        try:
            status, headers, data = _request(cfg, body)
        except TimeoutError:
            last = MedGemmaError("timeout")
        except OSError:
            last = MedGemmaError("unavailable")
        else:
            if status == 200:
                try:
                    reply = json.loads(data.decode("utf-8"))
                    text = THINK.sub("", reply["choices"][0]["message"]["content"] or "")
                    text = GEMMA_THOUGHT.sub("", text)
                    if GEMMA_OPEN.match(text):
                        raise MedGemmaError("bad_response", 200)         # cut off while still thinking: raise PRANA_MEDGEMMA_MAX_TOKENS or the model's context
                    text = re.sub(r"<unused\d+>", "", text).strip()
                except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                    raise MedGemmaError("bad_response", 200) from None
                if not text:
                    raise MedGemmaError("bad_response", 200)
                return ChatResult(text=text, model=str(reply.get("model") or cfg.model), latency_ms=int((time.monotonic() - started) * 1000))
            if status in (401, 403):
                raise MedGemmaError("auth", status)
            if status == 402:
                raise MedGemmaError("payment_required", status)
            if status == 429:
                try:
                    wait = float(headers.get("retry-after", ""))
                except ValueError:
                    wait = MAX_RETRY_AFTER + 1
                last = MedGemmaError("rate_limit", 429)
                if wait > MAX_RETRY_AFTER or i == attempts - 1:
                    raise last
                _sleep(max(0.0, wait))
                continue
            if status in (500, 502, 503, 504):   # 503 is also what a scale-to-zero endpoint answers while it wakes up
                last = MedGemmaError("unavailable", status)
            else:
                raise MedGemmaError("bad_response", status)
        if i < attempts - 1:
            _sleep(BACKOFF[min(i, len(BACKOFF) - 1)])
    log.warning("MedGemma call failed (%s)", last)   # the kind and status only: never the address, key or content
    raise last


# ---------------------------------------------------------------- health
def is_local() -> bool:
    """True when the configured endpoint is on this computer, so a patient's facts never leave it."""
    try:
        return urlsplit(_settings().url).hostname in LOCAL_HOSTS
    except MedGemmaError:
        return False


def status() -> dict:
    """Cheap: no network call. Safe to show on a health page (no key, no address)."""
    on = enabled()
    try:
        cfg = _settings()
        ok, model = True, cfg.model
    except MedGemmaError as e:
        ok, model = False, None
        reason = e.kind
    out = {"provider": PROVIDER, "enabled": on, "configured": ok, "model": model}
    if on and not ok:
        out["reason"] = reason
    return out


_READY: dict = {"at": 0.0, "value": None}
_READY_LOCK = threading.Lock()


def ready(force: bool = False) -> dict:
    """Readiness: a tiny real request, reused for READY_TTL seconds so health checks never spend the endpoint's money."""
    with _READY_LOCK:
        if not force and _READY["value"] is not None and time.monotonic() - _READY["at"] < READY_TTL:
            return _READY["value"]
        out = status()
        if out["configured"]:
            try:
                r = chat("Reply with the single word OK.", "OK?", max_tokens=4)
                out.update(ready=True, latency_ms=r.latency_ms)
            except MedGemmaError as e:
                out.update(ready=False, error_kind=e.kind)
        else:
            out["ready"] = False
        _READY.update(at=time.monotonic(), value=out)
        return out


# ---------------------------------------------------------------- structured output
def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


DEFAULT_UNCERTAINTY = "This record alone cannot show why a measure is where it is."
DEFAULT_LIMITATION = "This describes the patient's own data. It is not a diagnosis."


def normalise(d: dict) -> dict:
    """Fix what a small model often gets slightly wrong, without changing what it says. The urgency word is mapped to the nearest allowed one (never to 'seek urgent care', which only code may choose),
    and an empty uncertainty or limitations list gets a fixed, true sentence, because those two are statements of fact about the tool and not clinical claims."""
    if not isinstance(d, dict):
        return d
    out = dict(d)
    u = str(out.get("urgency", "")).strip().lower().replace(" ", "_").replace("-", "_")
    if u not in ("routine_discussion", "requires_clinical_review", "seek_urgent_care"):
        out["urgency"] = "routine_discussion" if "routine" in u or "follow" in u or "monitor" in u else "requires_clinical_review"
    for key, default in (("uncertainty", DEFAULT_UNCERTAINTY), ("limitations", DEFAULT_LIMITATION)):
        v = out.get(key)
        if not v or (isinstance(v, list) and not [x for x in v if isinstance(x, str) and x.strip()]) or (isinstance(v, str) and not v.strip()):
            out[key] = [default]
    return out


def check_draft(d: dict, facts: dict | None, approved_refs: list[dict] | None) -> tuple[AssessmentDraft | None, str | None]:
    """Schema, numbers, phrases and references. (draft, None) when acceptable, otherwise (None, short reason)."""
    d = normalise(d)
    try:
        draft = AssessmentDraft.model_validate(d)
    except ValidationError as e:
        return None, "the structure was not valid: " + "; ".join(f"{'.'.join(map(str, x['loc']))} {x['msg']}" for x in e.errors()[:3])
    allowed = allowed_numbers(facts) if facts is not None else None
    for s in _strings(draft.model_dump(exclude={"clinical_references"})):
        if allowed is not None and (bad := numbers_ok(s, allowed)):
            return None, f"it used a number that is not in the record ({bad[0]})"
        if hits := [x for x in banned_hits(s) if x not in ("diagnos", "emergency")]:
            return None, f"it used a phrase that is not allowed ({hits[0]})"
        if v := guardrails.new_violation(s):
            return None, v
    ok = {(r.get("title"), r.get("url")) for r in (approved_refs or [])}
    for r in draft.clinical_references:   # only references the portal itself supplied may be cited
        if (r.title, r.url) not in ok:
            return None, "it cited a reference that was not supplied"
    return draft, None


def structured(system: str, user: str, facts: dict | None = None, approved_refs: list[dict] | None = None,
               patient_context: dict | None = None, format_retries: int = 1) -> dict:
    """A validated Assessment as a dict, or a SafeError as a dict. Never raises and never returns a half-valid answer."""
    meta = {"provider": PROVIDER, "model_name": DEFAULT_MODEL, "model_version": "not reported"}
    prompt, why = user, ""
    for attempt in range(format_retries + 1):
        try:
            r = chat(system, prompt)
        except MedGemmaError as e:
            try:
                cfg = _settings()
                meta.update(model_name=cfg.model, model_version=cfg.version or "not reported")
            except MedGemmaError:
                pass
            return SafeError(kind=e.kind, message=MESSAGES.get(e.kind, MESSAGES["unavailable"]),
                             model_metadata=ModelMetadata(**meta, inference_status="failed")).model_dump()
        cfg = _settings()
        meta.update(model_name=cfg.model, model_version=cfg.version or r.model or "not reported")
        parsed = parse(r.text)
        draft, why = (None, "the reply was not valid JSON") if parsed is None else check_draft(parsed, facts, approved_refs)
        if draft is not None:
            return Assessment(**draft.model_dump(), patient_context=patient_context or {},
                              model_metadata=ModelMetadata(**meta, inference_status="ok", latency_ms=r.latency_ms)).model_dump()
        log.warning("MedGemma output rejected: %s", why)
        prompt = f"{user}\n\nYour previous reply was rejected because {why}. Return only the corrected JSON object."
    return SafeError(kind="rejected", message=MESSAGES["rejected"], detail=why, model_metadata=ModelMetadata(**meta, inference_status="rejected")).model_dump()
