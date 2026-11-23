# ruff: noqa: E702
"""The MedGemma client, tested against a tiny local server that stands in for the endpoint (no key, no internet, no cost)."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from prana.ai import medgemma
from prana.ai.schemas import AssessmentDraft

FACTS = {"measures": [{"name": "HbA1c", "recent": "6.32 %"}]}
GOOD = {"reported_symptoms": [], "analytical_findings": ["HbA1c is 6.32 %."], "medical_interpretations": ["HbA1c reflects average blood sugar."],
        "possible_explanations": [], "supporting_evidence": ["HbA1c 6.32 %"], "contradicting_evidence": [], "missing_information": ["Recent fasting glucose"],
        "clinical_references": [], "recommended_next_steps": ["Discuss this with your care team."], "urgency": "requires_clinical_review",
        "uncertainty": ["One measure cannot show the cause."], "limitations": ["This describes your data and is not a diagnosis."]}


class Stand(BaseHTTPRequestHandler):
    script: list = []      # (status, headers, body) answered in order; the last one repeats
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Stand.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body, "scale": self.headers.get("X-Scale-Up-Timeout")})
        status, headers, payload = Stand.script.pop(0) if len(Stand.script) > 1 else Stand.script[0]
        if payload == "hang":
            time.sleep(1.5)
            payload = ok("late")[2]
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(payload if isinstance(payload, bytes) else payload.encode())

    def log_message(self, *a):
        pass


def ok(text, model="google/medgemma-1.5-4b-it"):
    return 200, {}, json.dumps({"model": model, "choices": [{"message": {"content": text}}]}).encode()


@pytest.fixture()
def server(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Stand)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Stand.script, Stand.seen = [ok("hello")], []
    cfg = {"PRANA_MEDGEMMA_ENABLED": "1", "PRANA_MEDGEMMA_URL": f"http://127.0.0.1:{srv.server_port}/v1", "PRANA_MEDGEMMA_KEY": "secret-token",
           "PRANA_MEDGEMMA_TIMEOUT": "0.5", "PRANA_MEDGEMMA_CONNECT_TIMEOUT": "2"}
    monkeypatch.setattr(medgemma, "setting", lambda n, d=None: cfg.get(n, d))
    waits = []
    monkeypatch.setattr(medgemma, "_sleep", waits.append)
    medgemma._READY.update(at=0.0, value=None)
    yield cfg, waits
    srv.shutdown()


# ---------------------------------------------------------------- switched off, not set up, insecure
def test_off_unconfigured_and_insecure_are_reported_without_a_network_call(monkeypatch):
    cfg = {}
    monkeypatch.setattr(medgemma, "setting", lambda n, d=None: cfg.get(n, d))
    assert medgemma.status() == {"provider": "medgemma", "enabled": False, "configured": False, "model": None}
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "disabled"
    cfg["PRANA_MEDGEMMA_ENABLED"] = "true"
    assert medgemma.status()["reason"] == "not_configured"
    cfg.update(PRANA_MEDGEMMA_URL="http://example.com/v1", PRANA_MEDGEMMA_KEY="k")
    assert medgemma.status()["reason"] == "insecure_url"           # plain http is only allowed for localhost
    cfg["PRANA_MEDGEMMA_URL"] = "https://example.com/v1"
    assert medgemma.status()["configured"] is True and "example.com" not in json.dumps(medgemma.status()) and "k" != medgemma.status()["model"]


def test_the_status_never_contains_the_key_or_address(server):
    cfg, _ = server
    out = json.dumps(medgemma.status())
    assert "secret-token" not in out and "127.0.0.1" not in out and medgemma.status()["model"] == "google/medgemma-1.5-4b-it"
    assert "secret-token" not in repr(medgemma._settings())


# ---------------------------------------------------------------- one call
def test_a_call_sends_the_model_the_token_and_returns_the_text_and_version(server):
    cfg, _ = server
    cfg["PRANA_MEDGEMMA_SCALE_UP_TIMEOUT"] = "300"
    Stand.script = [ok("<think>hidden</think> The answer.")]
    r = medgemma.chat("system text", "user text")
    assert r.text == "The answer." and r.model == "google/medgemma-1.5-4b-it" and r.latency_ms >= 0
    seen = Stand.seen[0]
    assert seen["path"] == "/v1/chat/completions" and seen["auth"] == "Bearer secret-token" and seen["scale"] == "300"
    assert seen["body"]["model"] == "google/medgemma-1.5-4b-it" and seen["body"]["messages"][1]["content"] == "user text" and seen["body"]["temperature"] == 0


# ---------------------------------------------------------------- failures and retries
def test_bad_credentials_are_not_retried(server):
    Stand.script = [(401, {}, b"{}")]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "auth" and len(Stand.seen) == 1


def test_an_account_that_needs_credit_is_reported_plainly_and_not_retried(server):
    Stand.script = [(402, {}, b"{}")]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "payment_required" and len(Stand.seen) == 1 and "credit" in medgemma.MESSAGES["payment_required"]


def test_the_thinking_text_medgemma_15_writes_first_is_removed_and_a_cut_off_thought_is_an_error(server):
    Stand.script = [ok("<unused94> thought\nI should reply briefly.<unused95>The answer.")]
    assert medgemma.chat("s", "u").text == "The answer."
    Stand.script = [ok("<unused94> thought\nI am still thinking and was cut off")]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "bad_response"


def test_a_waking_endpoint_is_retried_then_succeeds(server):
    _, waits = server
    Stand.script = [(503, {}, b"{}"), (503, {}, b"{}"), ok("finally")]
    assert medgemma.chat("s", "u").text == "finally" and len(Stand.seen) == 3 and waits == [1.0, 3.0]


def test_retries_are_limited_and_the_last_error_is_reported(server):
    Stand.script = [(503, {}, b"{}")]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "unavailable" and len(Stand.seen) == 3        # one try plus two retries


def test_a_short_rate_limit_is_waited_out_and_a_long_one_is_reported(server):
    _, waits = server
    Stand.script = [(429, {"Retry-After": "2"}, b"{}"), ok("after the wait")]
    assert medgemma.chat("s", "u").text == "after the wait" and waits == [2.0]
    Stand.script, Stand.seen = [(429, {"Retry-After": "120"}, b"{}")], []
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "rate_limit" and len(Stand.seen) == 1


def test_a_slow_endpoint_times_out(server):
    cfg, _ = server
    cfg["PRANA_MEDGEMMA_RETRIES"] = "0"
    Stand.script = [(200, {}, "hang")]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "timeout"


@pytest.mark.parametrize("payload", [b"not json", b'{"choices": []}', json.dumps({"choices": [{"message": {"content": "  "}}]}).encode()])
def test_an_unusable_reply_is_a_bad_response(server, payload):
    Stand.script = [(200, {}, payload)]
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind == "bad_response"


def test_an_unreachable_endpoint_is_unavailable(server):
    cfg, _ = server
    cfg["PRANA_MEDGEMMA_URL"] = "http://127.0.0.1:9/v1"
    cfg["PRANA_MEDGEMMA_RETRIES"] = "0"
    with pytest.raises(medgemma.MedGemmaError) as e:
        medgemma.chat("s", "u")
    assert e.value.kind in ("unavailable", "timeout")


# ---------------------------------------------------------------- readiness
def test_readiness_makes_one_tiny_request_and_reuses_the_result(server):
    first = medgemma.ready()
    assert first["ready"] is True and first["latency_ms"] >= 0 and len(Stand.seen) == 1 and Stand.seen[0]["body"]["max_tokens"] == 4
    assert medgemma.ready() is first and len(Stand.seen) == 1             # cached: a health check does not spend the endpoint's money
    Stand.script = [(401, {}, b"{}")]
    assert medgemma.ready(force=True)["error_kind"] == "auth"


# ---------------------------------------------------------------- structured output
def test_a_valid_answer_becomes_an_assessment_with_server_added_metadata(server):
    cfg, _ = server
    cfg["PRANA_MEDGEMMA_VERSION"] = "1.5.0"
    Stand.script = [ok("```json\n" + json.dumps(GOOD) + "\n```")]
    out = medgemma.structured("system", "user", facts=FACTS, patient_context={"age": 52})
    m = out["model_metadata"]
    assert out["urgency"] == "requires_clinical_review" and out["assessment_id"] and out["patient_context"] == {"age": 52}
    assert (m["provider"], m["model_name"], m["model_version"], m["inference_status"]) == ("medgemma", "google/medgemma-1.5-4b-it", "1.5.0", "ok")


def test_a_malformed_answer_is_retried_once_with_the_reason_then_corrected(server):
    Stand.script = [ok("this is not json"), ok(json.dumps(GOOD))]
    out = medgemma.structured("system", "user", facts=FACTS)
    assert out["model_metadata"]["inference_status"] == "ok" and len(Stand.seen) == 2
    assert "rejected because the reply was not valid JSON" in Stand.seen[1]["body"]["messages"][1]["content"]


@pytest.mark.parametrize("change,reason", [
    ({"analytical_findings": ["HbA1c is 9.87 %."]}, "number"),
    ({"medical_interpretations": ["You should stop taking your medicine."]}, "not allowed"),
    ({"clinical_references": [{"title": "Invented guideline", "source": "Nowhere", "url": "https://example.org/x"}]}, "reference"),
])
def test_unsafe_or_incomplete_answers_become_a_safe_error_never_a_partial_answer(server, change, reason):
    Stand.script = [ok(json.dumps({**GOOD, **change}))]
    out = medgemma.structured("system", "user", facts=FACTS)
    assert out["status"] == "error" and out["kind"] == "rejected" and out["model_metadata"]["inference_status"] == "rejected"
    assert "analytical_findings" not in out and reason in " ".join(m["content"] for m in Stand.seen[-1]["body"]["messages"])
    assert len(Stand.seen) == 2                                              # one controlled retry, then stop


def test_a_missing_key_in_the_answer_is_rejected():
    d = {k: v for k, v in GOOD.items() if k != "analytical_findings" and k != "limitations"}
    draft, why = medgemma.check_draft({**d, "uncertainty": 5}, FACTS, None)
    assert draft is None and "uncertainty" in why                                              # something that is not text at all is still refused
    assert medgemma.check_draft(GOOD, FACTS, None)[0] is not None
    assert isinstance(medgemma.check_draft({**GOOD, "supporting_evidence": "one string"}, FACTS, None)[0], AssessmentDraft)   # a lone string becomes a list


def test_a_reference_the_portal_supplied_may_be_cited(server):
    ref = {"title": "A supplied guideline", "source": "Example body", "url": "https://example.org/g", "published": "2024"}
    draft, why = medgemma.check_draft({**GOOD, "clinical_references": [ref]}, FACTS, [ref])
    assert why is None and draft.clinical_references[0].title == "A supplied guideline"


def test_a_failed_call_returns_a_safe_error_labelled_as_medgemma(server):
    Stand.script = [(401, {}, b"{}")]
    out = medgemma.structured("system", "user", facts=FACTS)
    assert out["kind"] == "auth" and out["model_metadata"]["provider"] == "medgemma" and out["model_metadata"]["inference_status"] == "failed"
    assert "secret-token" not in json.dumps(out) and "127.0.0.1" not in json.dumps(out)


def test_small_model_slips_are_fixed_without_changing_what_it_says():
    n = medgemma.normalise
    assert n({"urgency": "Routine follow-up"})["urgency"] == "routine_discussion" and n({"urgency": "urgent"})["urgency"] == "requires_clinical_review"
    assert n({"urgency": "seek_urgent_care"})["urgency"] == "seek_urgent_care" and n({})["urgency"] == "requires_clinical_review"        # the safety rules, not this step, decide about urgent care
    assert n({"uncertainty": [], "limitations": ["  "]})["uncertainty"] == [medgemma.DEFAULT_UNCERTAINTY] and n({"limitations": None})["limitations"] == [medgemma.DEFAULT_LIMITATION]
    kept = n({"uncertainty": ["It may be noise."], "limitations": ["Own limit."]})
    assert kept["uncertainty"] == ["It may be noise."] and kept["limitations"] == ["Own limit."]
    draft, why = medgemma.check_draft({**GOOD, "urgency": "routine", "uncertainty": [], "limitations": []}, FACTS, None)
    assert why is None and draft.urgency == "routine_discussion" and draft.uncertainty == [medgemma.DEFAULT_UNCERTAINTY]
