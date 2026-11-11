"""Chooses which model answers which kind of task. Two models, never mixed up.

  general task  (conversation, general reasoning, the existing workflows)   -> NVIDIA Nemotron (the existing llm.py client, unchanged)
  medical task  (medical-context interpretation, evidence explanation)      -> Google MedGemma (medgemma.py)

Rules this module enforces:
  * One model runs per request. Both run only in comparison mode, and only if PRANA_MODEL_COMPARISON_ENABLED is on.
  * Every result says which model produced it. A MedGemma failure is reported as a MedGemma failure. Another model answers in its place
    only if the caller asks for `allow_fallback`, and then the result is labelled with the model that really answered (fallback_from says why).
  * One model failing never affects the other. Nothing here raises: a failure is a result.
  * MedGemma switched off changes nothing for Nemotron or for the rest of the portal.

Settings: PRANA_PRIMARY_MODEL (nemotron), PRANA_MEDICAL_MODEL (medgemma, or nemotron to serve medical tasks with the primary model),
PRANA_MEDGEMMA_ENABLED, PRANA_MODEL_COMPARISON_ENABLED (off).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Literal

from pydantic import BaseModel

from prana.ai import llm, medgemma
from prana.ai.facts import allowed_numbers, numbers_ok
from prana.ai.narrative import parse
from prana.ai.schemas import Assessment, ModelMetadata
from prana.config import setting

log = logging.getLogger("prana.router")
Task = Literal["general", "medical"]
NEMOTRON, MEDGEMMA = "nemotron", "medgemma"


class ModelResult(BaseModel):
    task: str
    provider: str
    model_name: str = "not set up"
    model_version: str = "not reported"
    status: Literal["ok", "failed", "rejected", "disabled"]
    kind: str | None = None             # why it did not work: auth, rate_limit, timeout, unavailable, rejected, ...
    message: str | None = None          # plain wording, safe to show
    detail: str | None = None           # the rejection reason, for logs and the comparison view
    text: str | None = None             # a text answer (unstructured tasks)
    assessment: dict | None = None      # a validated Assessment (structured tasks)
    latency_ms: int | None = None
    fallback_from: str | None = None    # set only when another model answered because the routed one did not
    timestamp: str = ""


def _flag(name: str) -> bool:
    return (setting(name) or "").strip().lower() in ("1", "true", "yes", "on")


def comparison_enabled() -> bool:
    return _flag("PRANA_MODEL_COMPARISON_ENABLED")


def routes() -> dict:
    """Where each kind of task goes right now. Cheap, no network call, no secrets."""
    return {"general": (setting("PRANA_PRIMARY_MODEL") or NEMOTRON).strip().lower(), "medical": (setting("PRANA_MEDICAL_MODEL") or MEDGEMMA).strip().lower(),
            "nemotron_enabled": llm.enabled(), "medgemma_enabled": medgemma.enabled(), "comparison_enabled": comparison_enabled()}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _words(kind: str, provider: str) -> str:
    msg = medgemma.MESSAGES.get(kind) or medgemma.MESSAGES["unavailable"]
    return msg if provider == MEDGEMMA else msg.replace("medical AI model", "AI model")


def _fail(task: str, provider: str, kind: str, status: str = "failed", detail: str | None = None, name: str = "not set up", version: str = "not reported") -> ModelResult:
    return ModelResult(task=task, provider=provider, model_name=name, model_version=version, status=status, kind=kind, message=_words(kind, provider), detail=detail, timestamp=_now())


# ---------------------------------------------------------------- Nemotron (the existing client, called as it is)
def _nemotron_name() -> str:
    s = llm.status()
    return s.split(":", 1)[1] if ":" in s else s


def _error_kind(e: Exception) -> str:
    code = getattr(e, "code", None)
    if code in (401, 403):
        return "auth"
    if code == 429:
        return "rate_limit"
    if isinstance(e, TimeoutError) or "timed out" in str(e).lower():
        return "timeout"
    return "unavailable"


def _nemotron_text(system: str, user: str) -> tuple[str, int]:
    started = time.monotonic()
    text = llm.generate(system, user)
    return text, int((time.monotonic() - started) * 1000)


def _call_nemotron(task: str, system: str, user: str, structured: bool, facts, refs, ctx) -> ModelResult:
    if not llm.enabled():
        return _fail(task, NEMOTRON, "disabled", status="disabled")
    name = _nemotron_name()
    prompt, why = user, ""
    for _ in range(2 if structured else 1):
        try:
            text, ms = _nemotron_text(system, prompt)
        except Exception as e:  # noqa: BLE001  (a provider error is a result, never a crash)
            log.warning("Nemotron call failed (%s %s)", type(e).__name__, getattr(e, "code", ""))
            return _fail(task, NEMOTRON, _error_kind(e), name=name)
        if not structured:
            return ModelResult(task=task, provider=NEMOTRON, model_name=name, status="ok", text=text, latency_ms=ms, timestamp=_now())
        parsed = parse(text)
        draft, why = (None, "the reply was not valid JSON") if parsed is None else medgemma.check_draft(parsed, facts, refs)
        if draft is not None:
            a = Assessment(**draft.model_dump(), patient_context=ctx or {},
                           model_metadata=ModelMetadata(provider=NEMOTRON, model_name=name, model_version="not reported", inference_status="ok", latency_ms=ms))
            return ModelResult(task=task, provider=NEMOTRON, model_name=name, status="ok", assessment=a.model_dump(), latency_ms=ms, timestamp=_now())
        prompt = f"{user}\n\nYour previous reply was rejected because {why}. Return only the corrected JSON object."
    return _fail(task, NEMOTRON, "rejected", status="rejected", detail=why, name=name)


# ---------------------------------------------------------------- MedGemma
def _call_medgemma(task: str, system: str, user: str, structured: bool, facts, refs, ctx) -> ModelResult:
    if not medgemma.enabled():
        return _fail(task, MEDGEMMA, "disabled", status="disabled")
    if structured:
        out = medgemma.structured(system, user, facts=facts, approved_refs=refs, patient_context=ctx)
        m = out["model_metadata"]
        base = dict(task=task, provider=MEDGEMMA, model_name=m["model_name"], model_version=m["model_version"], latency_ms=m.get("latency_ms"), timestamp=_now())
        if out.get("status") == "error":
            return ModelResult(**base, status="rejected" if out["kind"] == "rejected" else "failed", kind=out["kind"], message=out["message"], detail=out.get("detail"))
        return ModelResult(**base, status="ok", assessment=out)
    try:
        r = medgemma.chat(system, user)
    except medgemma.MedGemmaError as e:
        return _fail(task, MEDGEMMA, e.kind)
    cfg = medgemma._settings()
    return ModelResult(task=task, provider=MEDGEMMA, model_name=cfg.model, model_version=cfg.version or r.model or "not reported", status="ok", text=r.text,
                       latency_ms=r.latency_ms, timestamp=_now())


_CALLS = {NEMOTRON: _call_nemotron, MEDGEMMA: _call_medgemma}


def _safe(provider: str, task: str, *a) -> ModelResult:
    """Run one model and turn any surprise into a labelled failure, so one model can never take the other down."""
    try:
        return _CALLS[provider](task, *a)
    except Exception as e:  # noqa: BLE001
        log.error("Unexpected %s error in the %s model path: %s", task, provider, type(e).__name__)
        return _fail(task, provider, "unavailable")


def run(task: Task, system: str, user: str, *, structured: bool = False, facts: dict | None = None, approved_refs: list[dict] | None = None,
        patient_context: dict | None = None, allow_fallback: bool = False) -> dict:
    """Run ONE model for this kind of task and return a ModelResult as a dict. Never raises."""
    if task not in ("general", "medical"):
        return _fail(str(task), "none", "bad_request", status="failed").model_dump()
    target = routes()["general" if task == "general" else "medical"]
    if target not in _CALLS or (task == "general" and target != NEMOTRON):
        return _fail(task, target, "not_configured").model_dump()
    args = (system, user, structured, facts, approved_refs, patient_context)
    res = _safe(target, task, *args)
    if res.status != "ok" and allow_fallback and target == MEDGEMMA:
        fb = _safe(NEMOTRON, task, *args)
        fb.fallback_from = MEDGEMMA          # the label stays Nemotron: it is Nemotron's answer, and it says why it was asked
        return fb.model_dump()
    return res.model_dump()


# ---------------------------------------------------------------- comparison (only when switched on)
DIRECTION = {"up": {"increase", "increasing", "increased", "rising", "rise", "higher", "worsening", "upward"},
             "down": {"decrease", "decreasing", "decreased", "falling", "fall", "lower", "improving", "downward"}}
WORD = re.compile(r"[a-z]{4,}")


def _flat(a: dict) -> list[str]:
    out = []
    for k, v in a.items():
        if k in ("assessment_id", "model_metadata", "patient_context", "urgency"):
            continue
        out += [x if isinstance(x, str) else " ".join(str(y) for y in x.values()) for x in (v if isinstance(v, list) else [v]) if x]
    return out


def _validation(r: ModelResult) -> str:
    if r.status == "ok":
        return "valid"
    if r.status == "rejected":
        return "schema_invalid" if (r.detail or "").startswith(("the structure", "the reply was not valid JSON")) else "content_rejected"
    return r.kind or r.status


def _metrics(a: ModelResult, b: ModelResult, facts: dict | None) -> dict:
    res = {"nemotron": a, "medgemma": b}
    m = {"latency_ms": {k: r.latency_ms for k, r in res.items()}, "validation": {k: _validation(r) for k, r in res.items()},
         "unsupported_claims_detected": {k: (r.detail if r.status == "rejected" and _validation(r) == "content_rejected" else None) for k, r in res.items()},
         "note": "These are mechanical checks. Neither model is treated as medically correct, and any difference needs a person to review it."}
    if a.status != "ok" or b.status != "ok":
        return m
    ta, tb = [" ".join(_flat(r.assessment)).lower() for r in (a, b)]
    wa, wb = set(WORD.findall(ta)), set(WORD.findall(tb))
    nums = lambda t: set(re.findall(r"\d+(?:\.\d+)?", t))   # noqa: E731
    m["word_overlap"] = round(len(wa & wb) / len(wa | wb), 2) if wa | wb else None
    m["shared_numbers"], m["numbers_only_in"] = sorted(nums(ta) & nums(tb)), {"nemotron": sorted(nums(ta) - nums(tb)), "medgemma": sorted(nums(tb) - nums(ta))}
    m["urgency"] = {"nemotron": a.assessment["urgency"], "medgemma": b.assessment["urgency"]}
    ma, mb = ({x.lower() for x in r.assessment["missing_information"]} for r in (a, b))
    m["missing_information"] = {"both": sorted(ma & mb), "only_nemotron": sorted(ma - mb), "only_medgemma": sorted(mb - ma)}
    cands = []
    if a.assessment["urgency"] != b.assessment["urgency"]:
        cands.append("The two models give different urgency levels.")
    for x, y in (("up", "down"), ("down", "up")):
        if wa & DIRECTION[x] and wb & DIRECTION[y] and not (wa & DIRECTION[y]) and not (wb & DIRECTION[x]):
            cands.append("One model describes a rising direction and the other a falling one.")
            break
    m["possible_contradictions"] = cands
    m["facts_check"] = None if facts is None else {k: numbers_ok(t, allowed_numbers(facts)) for k, t in (("nemotron", ta), ("medgemma", tb))}
    return m


def compare(system: str, user: str, *, facts: dict | None = None, approved_refs: list[dict] | None = None, patient_context: dict | None = None) -> dict:
    """Run both models on the same input, side by side. Off unless PRANA_MODEL_COMPARISON_ENABLED is set. Never raises."""
    if not comparison_enabled():
        return {"status": "disabled", "message": "Model comparison is switched off."}
    out: dict = {}
    args = (system, user, True, facts, approved_refs, patient_context)
    threads = [threading.Thread(target=lambda p=p: out.__setitem__(p, _safe(p, "medical", *args))) for p in (NEMOTRON, MEDGEMMA)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    a, b = out[NEMOTRON], out[MEDGEMMA]
    return {"status": "ok", "nemotron": a.model_dump(), "medgemma": b.model_dump(), "metrics": _metrics(a, b, facts)}
