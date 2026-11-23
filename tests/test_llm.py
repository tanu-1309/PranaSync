# ruff: noqa: E702
"""The optional language model: provider settings, the request it sends, and the checks that protect patients from its mistakes.

A tiny local web server stands in for the provider, so the real request code runs without a key or an internet connection.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from prana.ai import chat, llm


class Fake(BaseHTTPRequestHandler):
    reply = "3"
    seen: list = []
    status = 200
    statuses: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        self.send_response(Fake.statuses.pop(0) if Fake.statuses else Fake.status); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"content": Fake.reply}}]}).encode())

    def log_message(self, *a):
        pass


@pytest.fixture()
def provider(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.seen, Fake.reply, Fake.status, Fake.statuses = [], "3", 200, []
    llm._CACHE.clear()
    cfg = {"PRANA_LLM": "1", "PRANA_LLM_URL": f"http://127.0.0.1:{srv.server_port}/v1", "PRANA_LLM_MODEL": "test-model", "PRANA_LLM_KEY": "secret-key", "PRANA_LLM_REWORD": "1"}
    monkeypatch.setattr(llm, "setting", lambda n, d=None: cfg.get(n, d))
    yield cfg
    srv.shutdown()


def test_off_by_default_and_needs_a_complete_setup(monkeypatch):
    for cfg in ({}, {"PRANA_LLM": "1"}, {"PRANA_LLM": "1", "PRANA_LLM_URL": "http://x/v1"}, {"PRANA_LLM_URL": "http://x/v1", "PRANA_LLM_MODEL": "m"}):
        monkeypatch.setattr(llm, "setting", lambda n, d=None, c=cfg: c.get(n, d))
        assert not llm.enabled() and llm.status() == "off"
    assert llm.route("anything", chat.CANONICAL) is None and llm.polish(["Your HbA1c is 5.8 %."]) == ["Your HbA1c is 5.8 %."]


def test_status_never_reveals_the_key_or_address(provider):
    assert llm.status() == "openai:test-model" and "secret" not in llm.status() and "127.0.0.1" not in llm.status()


def test_route_sends_only_the_typed_question_and_picks_one_of_our_questions(provider):
    Fake.reply = "3"
    assert llm.route("any news on my sugar?", chat.CANONICAL) == chat.CANONICAL[2]
    sent = Fake.seen[0]
    assert sent["path"] == "/v1/chat/completions" and sent["auth"] == "Bearer secret-key" and sent["body"]["model"] == "test-model"
    assert "any news on my sugar?" in sent["body"]["messages"][1]["content"]


@pytest.mark.parametrize("reply,expected", [("0", None), ("99", None), ("abc", None), ("The answer is 3", None), ("Question 2.", 1), (" 11 ", 10), ("<think>hmm</think>4", 3)])
def test_route_accepts_only_a_clean_choice_from_the_list(provider, reply, expected):
    Fake.reply = reply
    got = llm.route("whatever", chat.CANONICAL)
    assert got == (None if expected is None else chat.CANONICAL[expected])


def test_polish_keeps_a_faithful_rewording(provider):
    Fake.reply = "Your HbA1c is 5.8 %, as shown in your latest result."
    out = llm.polish(["Your HbA1c is 5.8 %."])
    assert out == ["Your HbA1c is 5.8 %, as shown in your latest result."]


@pytest.mark.parametrize("bad", ["Your HbA1c is 6.8 %.", "Your HbA1c is 5.8 %. You should stop taking metformin.", "Your HbA1c is 5.8 % and 7 other things.", ""])
def test_polish_throws_away_a_rewording_that_changes_a_number_or_breaks_a_rule(provider, bad):
    Fake.reply = bad
    assert llm.polish(["Your HbA1c is 5.8 %."]) == ["Your HbA1c is 5.8 %."]


def test_rewording_is_off_unless_asked_for_so_no_health_data_leaves_the_computer(provider):
    del provider["PRANA_LLM_REWORD"]
    assert llm.polish(["Your HbA1c is 5.8 %."]) == ["Your HbA1c is 5.8 %."] and Fake.seen == []
    assert llm.route("sugar", chat.CANONICAL) is not None      # question matching still works, and sends only the question


def test_provider_errors_never_reach_the_patient(provider, monkeypatch):
    Fake.status = 500
    assert llm.route("sugar", chat.CANONICAL) is None and llm.polish(["Your HbA1c is 5.8 %."]) == ["Your HbA1c is 5.8 %."]
    provider["PRANA_LLM_URL"] = "http://127.0.0.1:9/v1"          # nothing is listening
    assert llm.route("sugar", chat.CANONICAL) is None


def test_hints_are_sent_with_the_menu_and_a_routed_question_is_shown_to_the_patient(provider, workbooks, monkeypatch, tmp_path):
    Fake.reply = "3"
    llm.route("sugar?", chat.CANONICAL, chat.CANONICAL_HINTS)
    menu = Fake.seen[-1]["body"]["messages"][1]["content"]
    assert "[diabetes, blood sugar, glucose, HbA1c]" in menu and menu.rstrip().endswith("sugar? ->")


@pytest.mark.parametrize("bad", ["Here's a rewritten version: Nothing has changed.", "Sure! Nothing has changed.", "Fine.", "A" * 400])
def test_polish_rejects_chatter_lost_content_and_padding_even_when_there_are_no_numbers(provider, bad):
    Fake.reply = bad
    original = ["Nothing has moved away from your own usual in a lasting way. No group of related measurements has changed together."]
    assert llm.polish(original) == original


def test_safety_replies_are_never_sent_for_rewording_even_if_rewording_is_on(provider):
    for intent in ("safety_emergency", "safety_medicine", "safety_diagnosis", "help", "fallback", "thanks"):
        assert llm.polish(["Call your local emergency number."], intent) == ["Call your local emergency number."]
    assert Fake.seen == []


def test_a_rewording_that_drops_a_bullet_is_rejected():
    original = "**Your medicines:**\n- Metformin 500 mg\n- Atorvastatin 10 mg"
    assert not llm.acceptable(original, "Your medicines are metformin 500 mg and atorvastatin 10 mg.")
    assert llm.acceptable(original, "**Your medicines:**\n- Metformin, 500 mg\n- Atorvastatin, 10 mg")


def test_an_accepted_rewording_is_remembered_so_the_same_answer_is_instant(provider):
    Fake.reply = "Your HbA1c is 5.8 %, as shown in your latest result."
    first = llm.polish(["Your HbA1c is 5.8 %."], "measure")
    seen = len(Fake.seen)
    Fake.reply = "Something else entirely 1 2 3."
    assert llm.polish(["Your HbA1c is 5.8 %."], "measure") == first and len(Fake.seen) == seen


def test_a_rejected_rewording_is_not_remembered(provider):
    Fake.reply = "Your HbA1c is 9.9 %."
    assert llm.polish(["Your HbA1c is 5.8 %."], "measure") == ["Your HbA1c is 5.8 %."]
    Fake.reply = "Your HbA1c is 5.8 %, as shown in your latest result."
    assert llm.polish(["Your HbA1c is 5.8 %."], "measure") == ["Your HbA1c is 5.8 %, as shown in your latest result."]


def test_the_default_model_for_anthropic_is_a_current_one(monkeypatch):
    monkeypatch.setattr(llm, "setting", lambda n, d=None: {"PRANA_LLM": "1", "ANTHROPIC_API_KEY": "k"}.get(n, d))
    assert llm.status() == "anthropic:claude-sonnet-5-5"


def test_a_rewording_that_flips_the_meaning_is_rejected_even_when_every_number_matches():
    original = "Your HbA1c is 6.32 % (above typical). Usual: below 5.7 %."
    assert not llm.acceptable(original, "Your HbA1c is 6.32 %, which is within the usual range of below 5.7 %.")
    assert not llm.acceptable(original, "Good news: your HbA1c is 6.32 %, nothing to worry about. Usual: below 5.7 %.")
    assert llm.acceptable(original, "Your HbA1c is 6.32 %, which is above typical. The usual level is below 5.7 %.")


def test_a_busy_provider_is_retried_and_then_works(provider, monkeypatch):
    monkeypatch.setattr(llm, "RETRY_PAUSE", 0)
    Fake.statuses, Fake.reply = [503, 503], "3"
    assert llm.route("sugar?", chat.CANONICAL) == chat.CANONICAL[2] and len(Fake.seen) == 3


def test_a_provider_that_stays_busy_falls_back_without_error(provider, monkeypatch):
    monkeypatch.setattr(llm, "RETRY_PAUSE", 0)
    Fake.status = 503
    assert llm.route("sugar?", chat.CANONICAL) is None and len(Fake.seen) == llm.RETRIES + 1
    assert llm.polish(["Your HbA1c is 5.8 %."], "measure") == ["Your HbA1c is 5.8 %."]


def test_a_wrong_request_is_not_retried(provider, monkeypatch):
    monkeypatch.setattr(llm, "RETRY_PAUSE", 0)
    Fake.status = 404
    assert llm.route("sugar?", chat.CANONICAL) is None and len(Fake.seen) == 1
