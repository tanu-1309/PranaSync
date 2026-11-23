# ruff: noqa: E702
"""Routing between Nemotron and MedGemma: the right model for the task, honest labels, isolated failures, comparison only when switched on."""
import json
import time

import pytest

from prana.ai import llm, medgemma, model_router as R

FACTS = {"measures": [{"name": "HbA1c", "recent": "6.32 %"}]}
GOOD = {"analytical_findings": ["HbA1c is 6.32 %, and it is rising."], "medical_interpretations": ["HbA1c reflects average blood sugar."], "supporting_evidence": ["HbA1c 6.32 %"],
        "missing_information": ["Recent fasting glucose"], "recommended_next_steps": ["Discuss this with your care team."], "urgency": "requires_clinical_review",
        "uncertainty": ["One measure cannot show the cause."], "limitations": ["This describes your data and is not a diagnosis."]}


class Calls:
    def __init__(self):
        self.nemotron, self.medgemma = [], []


@pytest.fixture()
def env(monkeypatch):
    cfg = {"PRANA_MEDGEMMA_ENABLED": "1", "PRANA_MEDGEMMA_URL": "https://stand-in.example/v1", "PRANA_MEDGEMMA_KEY": "k", "PRANA_MEDGEMMA_VERSION": "1.5.0"}
    monkeypatch.setattr(R, "setting", lambda n, d=None: cfg.get(n, d))
    monkeypatch.setattr(medgemma, "setting", lambda n, d=None: cfg.get(n, d))
    calls, state = Calls(), {"nemotron": lambda s, u: json.dumps(GOOD), "medgemma": lambda s, u: json.dumps(GOOD), "delay": 0}
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "status", lambda: "openai:nvidia/nemotron-test")

    def gen(system, user, *a, **k):
        calls.nemotron.append(user)
        time.sleep(state["delay"])
        return state["nemotron"](system, user)

    def chat(system, user, max_tokens=None):
        calls.medgemma.append(user)
        time.sleep(state["delay"])
        return medgemma.ChatResult(text=state["medgemma"](system, user), model="google/medgemma-1.5-4b-it", latency_ms=5)

    monkeypatch.setattr(llm, "generate", gen)
    monkeypatch.setattr(medgemma, "chat", chat)
    return cfg, calls, state


def boom(kind):
    def f(system, user):
        if kind == "429":
            raise type("E", (Exception,), {"code": 429})()
        raise medgemma.MedGemmaError(kind)
    return f


# ---------------------------------------------------------------- routing and configuration
def test_general_tasks_go_to_nemotron_only(env):
    _, calls, _ = env
    r = R.run("general", "s", "hello")
    assert r["provider"] == "nemotron" and r["status"] == "ok" and r["text"] and r["model_name"] == "nvidia/nemotron-test" and calls.medgemma == []


def test_medical_tasks_go_to_medgemma_only_and_say_so(env):
    _, calls, _ = env
    r = R.run("medical", "s", "explain HbA1c")
    assert r["provider"] == "medgemma" and r["model_version"] == "1.5.0" and r["model_name"] == "google/medgemma-1.5-4b-it" and calls.nemotron == []
    s = R.run("medical", "s", "u", structured=True, facts=FACTS)
    assert s["status"] == "ok" and s["assessment"]["model_metadata"]["provider"] == "medgemma" and calls.nemotron == []


def test_the_configuration_is_respected(env):
    cfg, calls, _ = env
    cfg["PRANA_MEDICAL_MODEL"] = "nemotron"                 # medical tasks served by the primary model, labelled as Nemotron
    r = R.run("medical", "s", "u")
    assert r["provider"] == "nemotron" and calls.medgemma == []
    cfg["PRANA_MEDICAL_MODEL"] = "something-else"
    assert R.run("medical", "s", "u")["kind"] == "not_configured"
    cfg["PRANA_PRIMARY_MODEL"] = "other"
    assert R.run("general", "s", "u")["kind"] == "not_configured"
    assert R.routes()["general"] == "other"


def test_an_unknown_task_is_a_safe_failure(env):
    assert R.run("surgery", "s", "u")["status"] == "failed"


# ---------------------------------------------------------------- MedGemma switched off or failing
def test_medgemma_off_leaves_nemotron_working_and_medical_tasks_say_disabled(env):
    cfg, calls, _ = env
    cfg["PRANA_MEDGEMMA_ENABLED"] = "0"
    med = R.run("medical", "s", "u")
    assert med["status"] == "disabled" and med["provider"] == "medgemma" and med["text"] is None and calls.nemotron == []      # not silently answered by Nemotron
    assert R.run("general", "s", "u")["status"] == "ok"


def test_a_medgemma_failure_is_labelled_medgemma_and_never_answered_by_nemotron(env):
    _, calls, state = env
    state["medgemma"] = boom("timeout")
    r = R.run("medical", "s", "u")
    assert (r["provider"], r["status"], r["kind"]) == ("medgemma", "failed", "timeout") and "medical AI model" in r["message"] and calls.nemotron == []


def test_fallback_happens_only_when_asked_and_keeps_the_real_label(env):
    _, calls, state = env
    state["medgemma"] = boom("unavailable")
    r = R.run("medical", "s", "u", allow_fallback=True)
    assert r["provider"] == "nemotron" and r["fallback_from"] == "medgemma" and r["status"] == "ok" and len(calls.nemotron) == 1
    state["nemotron"] = lambda s, u: "x"
    assert R.run("medical", "s", "u")["provider"] == "medgemma"        # without the request, no fallback


def test_each_models_failure_is_isolated_from_the_other(env):
    _, _, state = env
    state["nemotron"] = boom("429")
    assert R.run("general", "s", "u")["kind"] == "rate_limit"
    assert R.run("medical", "s", "u")["status"] == "ok"
    state["nemotron"], state["medgemma"] = (lambda s, u: "fine"), boom("auth")
    assert R.run("general", "s", "u")["status"] == "ok" and R.run("medical", "s", "u")["kind"] == "auth"


def test_nemotron_structured_output_goes_through_the_same_checks(env):
    _, _, state = env
    state["nemotron"] = lambda s, u: json.dumps({**GOOD, "analytical_findings": ["HbA1c is 9.87 %."]})
    r = R.run("general", "s", "u", structured=True, facts=FACTS)
    assert r["status"] == "rejected" and "number" in r["detail"] and r["assessment"] is None


def test_nemotron_off_is_reported_as_disabled(env, monkeypatch):
    monkeypatch.setattr(llm, "enabled", lambda: False)
    assert R.run("general", "s", "u")["status"] == "disabled"


# ---------------------------------------------------------------- comparison mode
def test_comparison_is_off_by_default_and_runs_neither_model(env):
    _, calls, _ = env
    assert R.compare("s", "u")["status"] == "disabled" and calls.nemotron == [] and calls.medgemma == []


def test_comparison_runs_both_models_at_once_and_reports_mechanical_checks(env):
    cfg, calls, state = env
    cfg["PRANA_MODEL_COMPARISON_ENABLED"] = "true"
    state["delay"] = 0.3
    state["medgemma"] = lambda s, u: json.dumps({**GOOD, "urgency": "routine_discussion", "analytical_findings": ["HbA1c is 6.32 %, and it is falling."], "missing_information": ["Recent fasting glucose", "Waist size"]})
    t = time.monotonic()
    out = R.compare("s", "u", facts=FACTS)
    assert time.monotonic() - t < 0.55 and len(calls.nemotron) == 1 and len(calls.medgemma) == 1        # in parallel, one call each
    m = out["metrics"]
    assert out["status"] == "ok" and m["validation"] == {"nemotron": "valid", "medgemma": "valid"} and "6.32" in m["shared_numbers"]
    assert m["urgency"] == {"nemotron": "requires_clinical_review", "medgemma": "routine_discussion"}
    assert m["missing_information"]["only_medgemma"] == ["waist size"] and 0 < m["word_overlap"] < 1
    assert any("urgency" in c for c in m["possible_contradictions"]) and any("rising" in c for c in m["possible_contradictions"])
    assert "Neither model is treated as medically correct" in m["note"] and m["facts_check"] == {"nemotron": [], "medgemma": []}


def test_comparison_keeps_one_result_when_the_other_model_fails(env):
    cfg, _, state = env
    cfg["PRANA_MODEL_COMPARISON_ENABLED"] = "1"
    state["medgemma"] = boom("timeout")
    out = R.compare("s", "u", facts=FACTS)
    assert out["nemotron"]["status"] == "ok" and out["medgemma"]["kind"] == "timeout"
    assert out["metrics"]["validation"] == {"nemotron": "valid", "medgemma": "timeout"} and "word_overlap" not in out["metrics"]


def test_comparison_reports_unsupported_claims_instead_of_hiding_them(env):
    cfg, _, state = env
    cfg["PRANA_MODEL_COMPARISON_ENABLED"] = "1"
    state["nemotron"] = lambda s, u: json.dumps({**GOOD, "analytical_findings": ["HbA1c is 9.87 %."]})
    m = R.compare("s", "u", facts=FACTS)["metrics"]
    assert m["validation"]["nemotron"] == "content_rejected" and "number" in m["unsupported_claims_detected"]["nemotron"] and m["unsupported_claims_detected"]["medgemma"] is None
