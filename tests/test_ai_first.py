# ruff: noqa: E702
"""The AI-first design: the AI writes all the text from facts, and nothing is shown unless it passes the checks.

A tiny local web server stands in for the model, so the real request code runs with no key and no internet.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from prana.ai import ai_chat, facts as F, llm, narrative
from prana.api.payload import build_payload
from prana.data import db
from prana.insight.pipeline import analyze_workbook


class Fake(BaseHTTPRequestHandler):
    replies: list = []
    seen: list = []
    status = 200

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append(body)
        self.send_response(Fake.status); self.send_header("Content-Type", "application/json"); self.end_headers()
        reply = Fake.replies.pop(0) if Fake.replies else "{}"
        self.wfile.write(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def package(workbooks):
    return build_payload(*analyze_workbook(workbooks["t2d"]))


@pytest.fixture()
def model(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.replies, Fake.seen, Fake.status = [], [], 200
    cfg = {"PRANA_LLM": "1", "PRANA_LLM_URL": f"http://127.0.0.1:{srv.server_port}/v1", "PRANA_LLM_MODEL": "stand-in", "PRANA_LLM_KEY": "k"}
    monkeypatch.setattr(llm, "setting", lambda n, d=None: cfg.get(n, d))
    eng = create_engine(f"sqlite:///{tmp_path / 'ai.db'}", future=True)
    monkeypatch.setattr(db, "_engine", eng)
    db.init_db()
    narrative._FAILED_UNTIL.clear()
    yield cfg
    srv.shutdown(); eng.dispose()


def good_text(facts) -> dict:
    """A well-formed AI document that quotes only numbers from the facts."""
    m = facts["measures"][0]
    return {"headline": "Your record is mostly steady.", "overview": f"Your {m['name']} is {m['recent']}.", "top": [{"title": "Most important", "text": "One sentence."}], "clinician_summary": "Values are summarised from the record.",
            "cards": [{"title": t, "big": "Steady", "text": "A calm sentence."} for t in ("How you're doing", "Heart health", "Diabetes risk", "Your next step")],
            "findings": [{"area": "Metabolic health", "title": "A finding", "text": "Some words."}], "levels": "Some levels are outside their usual range.", "outlook": "Trends look steady.",
            "risk": {"heart": "An estimate for groups of people.", "diabetes": "A screening score."}, "watch": {"Blood pressure": "Steady."},
            "suggestions": [{"group": "raise", "title": "Ask about it", "why": "It is worth a conversation.", "ask": "Should this be rechecked?"}], "questions_for_doctor": ["What should I track?"]}


# ---------------------------------------------------------------- facts and the number rule
def test_facts_hold_the_values_the_ai_may_quote(package):
    f = F.build_facts(package)
    assert {"patient", "measures", "trends", "patterns", "medicines", "risk_areas"} <= f.keys()
    assert f["measures"] and all({"name", "recent", "category", "usual_reference"} <= m.keys() for m in f["measures"])
    assert len(F.facts_json(f)) < 20000                                        # small enough to send on every generation


def test_only_numbers_from_the_facts_are_allowed(package):
    f = F.build_facts(package)
    allowed = F.allowed_numbers(f)
    first = f["measures"][0]["recent"].split()[0]
    assert F.numbers_ok(f"Your level is {first}.", allowed) == []
    assert F.numbers_ok("That is about 3 months and 10 years.", allowed) == []     # small whole numbers are fine
    assert F.numbers_ok("Your level is 987.65.", allowed) == ["987.65"]              # an invented decimal is not
    assert F.numbers_ok("You are 55555 years old.", allowed) == ["55555"]


# ---------------------------------------------------------------- the checks on the AI document
def test_validation_accepts_good_text_and_rejects_bad_text(package):
    f = F.build_facts(package)
    assert narrative.validate(good_text(f), f) is None
    bad = good_text(f); bad["overview"] = "Your HbA1c is 12.34 %."
    assert "not in the record" in narrative.validate(bad, f)
    bad = good_text(f); bad["levels"] = "You have diabetes."
    assert "not allowed" in narrative.validate(bad, f)
    bad = good_text(f); del bad["cards"]
    assert "cards" in narrative.validate(bad, f)
    bad = good_text(f); bad["top"] = [{"title": "t", "text": "x"}] * 4        # Home may carry at most three important points
    assert "important points" in narrative.validate(bad, f)
    bad = good_text(f); bad["suggestions"] = [{"title": "t"}]
    assert "incomplete" in narrative.validate(bad, f)


def test_parse_keeps_a_complete_object_followed_by_a_stray_brace():
    assert narrative.parse('{"a": {"b": 1}}}') == {"a": {"b": 1}}
    assert narrative.parse('{"a": 1') is None and narrative.parse('{"a": }}') is None


def test_parse_handles_fences_and_rejects_non_json():
    assert narrative.parse('```json\n{"a": 1}\n```') == {"a": 1}
    assert narrative.parse('Here you go: {"a": 1} thanks') == {"a": 1}
    assert narrative.parse("no json here") is None and narrative.parse("[1, 2]") is None


# ---------------------------------------------------------------- generation, storage and failure
def test_the_text_is_generated_once_stored_and_reused(model, package):
    Fake.replies = [json.dumps(good_text(F.build_facts(package)))]
    first = narrative.narrative_for("P1", package)
    assert first["available"] and first["headline"] and first["model"] == "openai:stand-in" and len(Fake.seen) == 1
    sent = Fake.seen[0]["messages"]
    assert "FACTS:" in sent[1]["content"] and "Never diagnose" in sent[0]["content"]
    again = narrative.narrative_for("P1", package)
    assert again["available"] and len(Fake.seen) == 1                                  # reused: no second model call
    changed = json.loads(json.dumps(package)); changed["profile"]["age"] = 61
    Fake.replies = [json.dumps(good_text(F.build_facts(changed)))]
    assert narrative.narrative_for("P1", changed)["available"] and len(Fake.seen) == 2    # the facts changed, so it is written again


def test_when_the_model_is_off_there_is_no_template_to_fall_back_on(monkeypatch, tmp_path, package):
    from sqlalchemy import create_engine
    monkeypatch.setattr(llm, "setting", lambda n, d=None: d)
    eng = create_engine(f"sqlite:///{tmp_path / 'off.db'}", future=True)
    monkeypatch.setattr(db, "_engine", eng); db.init_db()
    r = narrative.narrative_for("P1", package)
    assert r["available"] is False and "not switched on" in r["reason"] and "headline" not in r
    eng.dispose()


def test_a_failing_model_is_reported_and_not_hammered(model, package):
    Fake.status = 429
    r = narrative.narrative_for("P1", package)
    assert r["available"] is False and "rate limit" in r["reason"]
    calls = len(Fake.seen)
    assert narrative.narrative_for("P1", package)["available"] is False and len(Fake.seen) == calls   # cooling down: no new call


def test_text_that_fails_the_checks_is_never_shown_or_stored(model, package):
    bad = good_text(F.build_facts(package)); bad["overview"] = "Your level is 456.78."
    Fake.replies = [json.dumps(bad)]
    r = narrative.narrative_for("P1", package)
    assert r["available"] is False and "safety checks" in r["reason"] and db.get_narrative("P1", narrative.facts_hash(F.build_facts(package))) is None
    narrative._FAILED_UNTIL.clear(); Fake.replies = ["this is not json"]
    assert "not valid JSON" in narrative.narrative_for("P1", package)["reason"]


# ---------------------------------------------------------------- the chatbot
def test_the_chat_answer_comes_from_the_model_and_is_checked(model, package):
    first = F.build_facts(package)["measures"][0]["recent"].split()[0]
    Fake.replies = [json.dumps({"answer": f"**Your level** is {first}.\n\n- A point.", "follow_ups": ["What else?", "x" * 5], "pages": ["Outlook", "Not a page"]})]
    out = ai_chat.answer("how am I doing?", package, {"turns": [{"q": "earlier question", "a": "earlier answer"}]})
    assert out["ai"] and out["intent"] == "ai" and out["answer"][0].startswith("**Your level**") and out["sources"] == [{"label": "Outlook", "link": "#/insights/outlook"}]
    assert out["suggestions"] == ["What else?", "xxxxx"] and out["state"]["turns"][-1]["q"] == "how am I doing?"
    sent = Fake.seen[0]["messages"][1]["content"]
    assert "FACTS:" in sent and "earlier question" in sent and "how am I doing?" in sent


@pytest.mark.parametrize("bad", ['{"answer": "Your level is 987.65."}', '{"answer": "You have diabetes."}', '{"answer": ""}', "not json", '{"nothing": 1}'])
def test_a_chat_answer_that_breaks_a_check_is_dropped(model, package, bad):
    Fake.replies = [bad]
    assert ai_chat.answer("question", package, {}) is None


def test_a_rail_stopping_an_answer_is_told_apart_from_a_model_that_failed(model, package):
    why: list = []
    Fake.replies = ['{"answer": "You have diabetes."}']
    assert ai_chat.answer("question", package, {}, why) is None and why == ["withheld"]          # the model answered and a rail stopped it
    why = []
    Fake.replies = ["not json"]
    assert ai_chat.answer("question", package, {}, why) is None and why == []                    # nothing to blame on a rail


# ---------------------------------------------------------------- the server
@pytest.fixture()
def site(model, workbooks, monkeypatch):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from prana.api import auth, server
    monkeypatch.setattr(server, "_index", lambda: {"T2D": workbooks["t2d"]})
    monkeypatch.setattr(server, "GUEST_ID", "T2D")
    monkeypatch.setattr(auth, "_fails", {})
    server._CHAT_HITS.clear(); server._NARRATIVE_HITS.clear()
    with TestClient(server.app) as c:
        yield c, server


def test_the_narrative_endpoint_needs_sign_in_and_returns_the_ai_text(site, package):
    c, server = site
    assert c.get("/api/narrative").status_code == 401
    c.post("/api/guest")
    Fake.replies = [json.dumps(good_text(F.build_facts(server._patient("T2D"))))]
    r = c.get("/api/narrative").json()
    assert r["available"] and r["cards"] and "generated_at" in r
    assert c.get("/api/narrative").json()["available"] and len(Fake.seen) == 1             # stored: no second model call


def test_safety_questions_are_fixed_code_and_never_reach_the_model(site):
    c, _ = site
    c.post("/api/guest")
    for q, intent in (("I have chest pain", "safety_emergency"), ("Should I stop my medicine?", "safety_medicine"), ("Do I have diabetes?", "safety_diagnosis")):
        assert c.post("/api/chat", json={"message": q}).json()["intent"] == intent
    assert Fake.seen == []


def test_other_questions_are_answered_by_the_ai_or_say_it_is_unavailable(site):
    c, server = site
    c.post("/api/guest")
    Fake.replies = [json.dumps({"answer": "You are doing steadily.", "follow_ups": ["Tell me more"], "pages": ["Home"]})]
    r = c.post("/api/chat", json={"message": "how am I doing?"}).json()
    assert r["intent"] == "ai" and r["ai"] is True and r["answer"] == ["You are doing steadily."]
    Fake.status = 500
    r = c.post("/api/chat", json={"message": "how am I doing?"}).json()
    assert r["intent"] == "ai_unavailable" and "clinical view" in " ".join(r["answer"]) and r["sources"][0]["link"] == "#/clinical"


def test_the_chat_says_so_when_a_safety_check_stops_the_answer_and_not_that_the_model_was_busy(site):
    c, _ = site
    c.post("/api/guest")
    Fake.replies = [json.dumps({"answer": "You have diabetes and I promise it will get better."})]
    r = c.post("/api/chat", json={"message": "how are my numbers looking?"}).json()
    assert r["intent"] == "ai_withheld" and "stand behind" in " ".join(r["answer"]) and "busy" not in " ".join(r["answer"])


def test_large_decimals_may_be_rounded_but_small_ones_may_not(package):
    f = {"x": "BP 140.9 and HbA1c 6.32"}
    allowed = F.allowed_numbers(f)
    assert F.numbers_ok("about 141", allowed) == [] and F.numbers_ok("HbA1c 6.32", allowed) == []
    assert F.numbers_ok("HbA1c about 6.3", allowed) == ["6.3"] and F.numbers_ok("HbA1c 13", allowed) == ["13"]
