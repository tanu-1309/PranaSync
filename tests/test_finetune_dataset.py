"""The fine-tuning data: every answer is written by code, follows the portal's rules, and passes the portal's own checks."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from prana.risk import model

ROOT = Path(__file__).resolve().parents[1]
needs_model = pytest.mark.skipif(model.load() is None, reason="risk model not trained")


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "finetune" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@needs_model
def test_examples_of_every_kind_pass_the_scoring_checks():
    b, e = load("build_dataset"), load("evaluate")
    rows = b.risk_examples(6) + b.insight_examples(6) + [b.extraction_example(i) for i in range(6)] + b.safety_examples()[:6]
    assert {r["task"] for r in rows} == {"risk_explain", "insight_json", "extract_values", "safety"}
    for r in rows:
        res = e.check(r, r["messages"][2]["content"])
        assert res["pass"], (r["task"], res)
        assert [m["role"] for m in r["messages"]] == ["system", "user", "assistant"]


@needs_model
def test_insight_examples_use_the_production_prompt_the_exact_json_and_marked_key_words():
    b = load("build_dataset")
    ex = b.insight_examples(3)[0]
    from prana.ai import analytics_ai
    assert ex["messages"][0]["content"] == analytics_ai.INSIGHT_SYSTEM
    d = json.loads(ex["messages"][2]["content"])
    assert d["overall"] and len(d["insights"]) >= 1 and set(d["insights"][0]) == {"title", "statement", "evidence", "reasoning", "medical_context", "confidence", "confidence_reason", "next_step"}
    assert "**" in d["overall"] + d["insights"][0]["statement"] and "Also in Spanish" not in d["insights"][0]["medical_context"]
    assert d["uncertainty"] and d["limitations"] and "%" not in d["overall"]


def test_a_person_is_never_on_both_sides_of_the_split():
    b = load("build_dataset")
    rows = [{"group": f"p{i % 40}", "task": "x"} for i in range(400)]
    tr, va = b.split(rows)
    assert {r["group"] for r in tr}.isdisjoint({r["group"] for r in va}) and tr and va


def test_the_checks_catch_invented_numbers_probabilities_and_wrong_extractions():
    e = load("evaluate")
    ex = {"task": "risk_explain", "messages": [{}, {"content": 'FACTS: {"risk_areas":[{"value":"6.1 %"}]}'}, {"content": "ok"}], "meta": {}}
    assert e.check(ex, "Your HbA1c is 6.1 %, in the higher class.")["pass"]
    assert not e.check(ex, "Your HbA1c is 9.9 %.")["pass"]
    assert not e.check(ex, "You have a 30% chance of diabetes.")["pass"]
    xv = {"task": "extract_values", "messages": [{}, {"content": ""}, {"content": json.dumps({"values": [{"param": "hba1c", "value": 6.1}]})}], "meta": {}}
    assert e.check(xv, json.dumps({"values": [{"param": "hba1c", "value": 6.1}]}))["pass"]
    wrong = e.check(xv, json.dumps({"values": [{"param": "hba1c", "value": 7.1}]}))
    assert not wrong["pass"] and wrong["invented"] == 1
