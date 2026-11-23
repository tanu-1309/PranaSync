# ruff: noqa: E702, F401, F811
"""The two AI jobs on the Analytics page: Nemotron's summary and graph lines, MedGemma's insights with evidence, computed strength and capped confidence."""
import json

import pytest

from prana.ai import analytics_ai as AI, knowledge, medgemma, medical_explain as M
from prana.ai.facts import build_facts
from prana.api import analytics as A
from test_medical_workflows import package, world  # noqa: E402  (the same stand-in model world)

SUMMARY = {"summary": "Most measures are steady. A few results sit near the edge of their usual range, and the data is mostly complete.",
           "graphs": {"effect": "Most bars are short, so little moved from the baseline.", "forecast": "No trend was strong enough to project.",
                      "completeness": "Most measures have a reading on nearly every day.", "reference": "A few results are close to the edge of their range."}}


@pytest.fixture(scope="module")
def stats(package):
    return A.build_analytics(package, "2026-11-15T10:00:00")


def insight(name, **kw):
    return {"title": f"{name} deserves a look", "statement": f"Your {name} stands out in the record.", "evidence": [name], "reasoning": ["It differs from your own baseline.", "The trend test supports it."],
            "medical_context": f"{name} is a measure doctors use to understand how the body is doing.", "confidence": "high", "confidence_reason": "The data is fairly complete.",
            "next_step": "Discuss it with your care team.", **kw}


def reply(facts_names, **top):
    return json.dumps({"overall": "A few things stand out.", "insights": [insight(n) for n in facts_names], "uncertainty": ["One measure cannot show a cause."],
                       "limitations": ["This describes your data and is not a diagnosis."], **top})


# ---------------------------------------------------------------- the strength score is a transparent rule
def test_signal_strength_follows_the_documented_rule():
    assert AI.signal_strength(1.6, 0.0005, 1.0, 0.8)["score"] == 100                       # twice the threshold, a very strong trend, complete data
    assert AI.signal_strength(0.8, 0.03, 0.5, 0.8)["score"] == 50                            # 0.4*0.5 + 0.35*0.5 + 0.25*0.5
    assert AI.signal_strength(-1.6, 0.0005, 1.0, 0.8)["score"] == 100                        # moving the other way is just as strong a change
    assert AI.signal_strength(0.1, 0.9, 0.3, 0.8)["score"] < 40
    assert AI.signal_strength(None, 0.01, 1.0, 0.8) is None and AI.signal_strength(1.0, None, 1.0, 0.8) is None
    assert pytest.approx(sum(AI.WEIGHTS.values())) == 1.0


def test_confidence_is_never_higher_than_the_evidence_supports():
    assert AI.cap_level("high", None) == ("low", True) and AI.cap_level("high", 39) == ("low", True)
    assert AI.cap_level("high", 40) == ("moderate", True) and AI.cap_level("high", 69) == ("moderate", True) and AI.cap_level("high", 70) == ("high", False)
    assert AI.cap_level("low", 95) == ("low", False) and AI.cap_level("moderate", 95) == ("moderate", False)       # the model may be more careful than the numbers
    assert AI.cap_level("certain", 95) == ("low", False)                                                          # an unknown word counts as low


def test_evidence_rows_hold_only_the_analysis_values(package, stats):
    changed = next(r for r in stats["baseline"] if r["status"] == "changed" and r["kind"] == "daily")
    row = AI.evidence_for(changed["label"], stats)
    assert row["found"] and row["baseline"] == changed["baseline_mean"] and row["recent"] == changed["recent_mean"] and row["effect_size"] == changed["effect_size"]
    assert row["strength"] and 0 <= row["strength"]["score"] <= 100 and row["p_value"] is not None
    assert AI.insight_strength([row])["score"] == row["strength"]["score"]
    unknown = AI.evidence_for("Quantum flux", stats)
    assert unknown["found"] is False and unknown["strength"] is None and AI.insight_strength([unknown])["score"] is None


# ---------------------------------------------------------------- what is accepted from MedGemma
def test_good_insights_get_evidence_rows_strength_and_a_capped_confidence(package, stats):
    facts = build_facts(package)
    changed = next(r for r in stats["baseline"] if r["status"] == "changed" and r["kind"] == "daily")["label"]
    lab = next(m["name"] for m in facts["measures"] if m["name"] != changed and AI.evidence_for(m["name"], stats)["strength"] and AI.evidence_for(m["name"], stats)["strength"]["basis"] == "range")
    no_ranges = {**stats, "reference": {**stats["reference"], "items": []}}                  # nothing to score the lab reading against
    checked, why, notes = AI.check_insights(json.loads(reply([changed, lab])), facts, no_ranges)
    assert why is None and len(checked["insights"]) == 2
    strong, weak = checked["insights"]
    assert strong["evidence"][0]["strength"] and strong["confidence"]["evidence_strength"]["score"] is not None
    assert weak["confidence"]["evidence_strength"]["score"] is None and weak["confidence"]["level"] == "low" and weak["confidence"]["capped"] is True and weak["confidence"]["model_level"] == "high"
    assert any("lowered" in n for n in notes)


@pytest.mark.parametrize("bad,reason", [({"statement": "You have diabetes."}, "not allowed"), ({"statement": "This confirms a serious problem."}, "diagnosis"), ({"next_step": "You should stop taking your medicine."}, "not allowed"),
                                        ({"medical_context": "There is nothing to worry about."}, "reassurance"), ({"statement": "Your level is 987.65."}, "number")])
def test_unsafe_or_invented_insights_reject_the_whole_answer(package, stats, bad, reason):
    facts = build_facts(package)
    name = facts["measures"][0]["name"]
    d = json.loads(reply([name])); d["insights"][0].update(bad)
    checked, why, _ = AI.check_insights(d, facts, stats)
    assert checked is None and reason in why


def test_an_insight_that_names_something_not_in_the_record_is_dropped_not_shown(package, stats):
    facts = build_facts(package)
    name = facts["measures"][0]["name"]
    d = json.loads(reply([name])); d["insights"].append(insight("Imaginary hormone"))
    checked, _, notes = AI.check_insights(d, facts, stats)
    assert len(checked["insights"]) == 1 and any("dropped" in n for n in notes)
    only_fake = json.loads(reply(["Imaginary hormone"]))
    assert AI.check_insights(only_fake, facts, stats)[0] is None


def test_missing_uncertainty_or_limits_is_refused(package, stats):
    facts = build_facts(package)
    d = json.loads(reply([facts["measures"][0]["name"]])); d["uncertainty"] = []
    assert "uncertainty" in AI.check_insights(d, facts, stats)[1]


# ---------------------------------------------------------------- MedGemma insights, end to end with a stand-in model
def test_insights_are_generated_with_model_details_stored_and_reused(world, package, stats):
    _, state, seen = world
    names = [m["name"] for m in build_facts(package)["measures"][:2]]
    state["reply"] = lambda s, u: reply(names)
    out = AI.insights("P1", package, stats)
    assert out["status"] == "ok" and out["model"]["provider"] == "medgemma" and out["model"]["model_version"] == "1.5.0" and len(out["insights"]) == 2
    i = out["insights"][0]
    assert {"statement", "reasoning", "evidence", "medical_context", "next_step", "confidence", "sources"} <= i.keys() and i["confidence"]["level"] in AI.LEVELS
    assert "No approved medical reference" in out["retrieval"]["note"] and out["disclaimer"]
    assert "FACTS:" in seen["medgemma"][0] and "P1" not in seen["medgemma"][0]
    again = AI.insights("P1", package, stats)
    assert again["cached"] is True and len(seen["medgemma"]) == 1
    assert AI.insights("P1", package, stats, cached_only=True)["status"] == "ok"


def test_approved_passages_are_shown_as_sources_and_otherwise_the_page_says_there_are_none(world, package, stats, tmp_path):
    import yaml
    _, state, _ = world
    name = build_facts(package)["measures"][0]["name"]
    word = name.split()[0]
    (tmp_path / "d.md").write_text(f"# About {word}\n\n{word} is a measure that helps clinicians understand how the body is doing over time.\n", encoding="utf-8")
    (tmp_path / "m.yaml").write_text(yaml.safe_dump({"sources": [{"source_id": "guide-one", "file": "d.md", "title": "A guide", "publisher": "Test body", "source_type": "guideline", "url": "https://www.who.int/t/g",
                                                               "published": "2024", "license": "test", "retrieved_on": "2026-11-15", "approved_by": "Reviewer"}]}), encoding="utf-8")
    knowledge.ingest(tmp_path / "m.yaml")
    state["reply"] = lambda s, u: reply([name])
    out = AI.insights("P1", package, stats)
    src = out["insights"][0]["sources"]
    assert src and src[0]["title"] == "A guide" and src[0]["url"] == "https://www.who.int/t/g" and out["retrieval"]["passages_used"] >= 1 and out["retrieval"]["note"] is None


def test_insights_for_a_record_that_is_not_approved_send_nothing(world, package, stats):
    cfg, _, seen = world
    cfg["PRANA_CLOUD_AI_PATIENTS"] = "SOMEONE_ELSE"
    assert AI.insights("P1", package, stats)["status"] == "blocked" and seen["medgemma"] == [] and seen["nemotron"] == []


def test_a_failing_or_unsafe_model_gives_a_labelled_error_and_cools_down(world, package, stats):
    _, state, seen = world
    state["reply"] = lambda s, u: medgemma.MedGemmaError("timeout")
    out = AI.insights("P1", package, stats)
    assert out["status"] == "error" and out["model"]["provider"] == "medgemma" and out["kind"] == "timeout"
    spent = len(seen["medgemma"])
    assert AI.insights("P1", package, stats)["kind"] == "cooling_down" and len(seen["medgemma"]) == spent
    M._FAILED_UNTIL.clear()
    name = build_facts(package)["measures"][0]["name"]
    state["reply"] = lambda s, u: reply([name]).replace("Your " + name + " stands out", "You have diabetes. Your " + name + " stands out")
    bad = AI.insights("P1", package, stats)
    assert bad["status"] == "error" and bad["kind"] == "rejected" and "insights" not in bad


def test_nemotron_answers_instead_only_when_asked_and_is_labelled_as_nemotron(world, package, stats):
    cfg, state, seen = world
    cfg["PRANA_MEDGEMMA_ENABLED"] = "0"
    name = build_facts(package)["measures"][0]["name"]
    state["nemotron"] = lambda s, u: reply([name])
    plain = AI.insights("P1", package, stats)
    assert plain["status"] == "error" and seen["nemotron"] == [] and plain["model"]["provider"] == "medgemma"
    M._FAILED_UNTIL.clear()
    out = AI.insights("P1", package, stats, allow_fallback=True)
    assert out["status"] == "ok" and out["model"]["provider"] == "nemotron" and out["model"]["fallback_from"] == "medgemma"


# ---------------------------------------------------------------- Nemotron summary and graph lines
def test_the_summary_data_holds_only_what_the_graphs_show(stats):
    d = AI.stats_for_ai(stats)
    assert {"overview", "effect_chart", "completeness_chart", "forecast_chart", "reference_chart", "patterns"} <= d.keys()
    assert len(d["effect_chart"]["bars"]) == len(stats["charts"]["effect_sizes"]) and "patient" not in json.dumps(d).lower()
    assert d["effect_chart"]["number_of_bars"] == len(d["effect_chart"]["bars"]) and d["completeness_chart"]["number_of_measures"] == len(d["completeness_chart"]["measures"])
    assert 0 <= d["data_completeness_percent"] <= 100 and all(0 <= m["percent_of_days_with_a_reading"] <= 100 for m in d["completeness_chart"]["measures"])


def test_the_summary_and_four_graph_lines_are_written_checked_stored_and_reused(world, package, stats):
    _, state, seen = world
    state["nemotron"] = lambda s, u: json.dumps(SUMMARY)
    out = AI.summarize("P1", stats)
    assert out["status"] == "ok" and out["model"]["provider"] == "nemotron" and set(out["graphs"]) == {"effect", "forecast", "completeness", "reference"} and out["summary"]
    assert "FACTS:" in seen["nemotron"][0] and "P1" not in seen["nemotron"][0]
    assert AI.summarize("P1", stats)["cached"] is True and len(seen["nemotron"]) == 1 and AI.summarize("P1", stats, cached_only=True)["status"] == "ok"


@pytest.mark.parametrize("bad", [lambda d: d["graphs"].update(effect="The effect size is 987.65."), lambda d: d.update(summary="You have diabetes."), lambda d: d["graphs"].pop("forecast"),
                                 lambda d: d.update(summary="There is nothing to worry about."), lambda d: d["graphs"].update(reference="Stop taking your medicine.")])
def test_a_summary_with_an_invented_number_unsafe_wording_or_a_missing_graph_line_is_not_shown(world, stats, bad):
    _, state, _ = world
    d = json.loads(json.dumps(SUMMARY)); bad(d)
    state["nemotron"] = lambda s, u: json.dumps(d)
    out = AI.summarize("P1", stats)
    assert out["status"] == "error" and "summary" not in out


def test_the_summary_waits_for_approval_and_cools_down_after_a_failure(world, stats):
    cfg, state, seen = world
    cfg["PRANA_CLOUD_AI_PATIENTS"] = "OTHER"
    assert AI.summarize("P1", stats)["status"] == "blocked" and seen["nemotron"] == []
    cfg["PRANA_CLOUD_AI_PATIENTS"] = "P1"
    state["nemotron"] = lambda s, u: "not json"
    assert AI.summarize("P1", stats)["status"] == "error"
    spent = len(seen["nemotron"])
    assert AI.summarize("P1", stats)["kind"] == "cooling_down" and len(seen["nemotron"]) == spent


def test_general_guideline_numbers_are_allowed_only_in_the_medical_context_field(package, stats):
    facts = build_facts(package)
    name = facts["measures"][0]["name"]
    d = json.loads(reply([name])); d["insights"][0]["medical_context"] = f"{name} above 6.4 is often discussed with a clinician; cut-offs such as 125 are common in guidelines."
    assert AI.check_insights(d, facts, stats)[1] is None
    d["insights"][0]["statement"] = f"Your {name} is 987.65."
    assert "not in the data" in AI.check_insights(d, facts, stats)[1]                       # a patient value that is not in the record is still refused
    d = json.loads(reply([name])); d["insights"][0]["medical_context"] = "You should stop taking your medicine, and this confirms the condition."
    assert AI.check_insights(d, facts, stats)[0] is None                                    # unsafe wording is refused even in this field


def test_stating_a_dose_from_the_record_is_not_advice_but_advising_a_dose_is():
    assert M._hit(M.MED_ADVICE, "Your values are stable while on Metformin XR 500 mg daily.") is None
    assert M._hit(M.MED_ADVICE, "You take Atorvastatin 10 mg nightly.") is None
    assert M._hit(M.MED_ADVICE, "Consider taking 20 mg instead.") and M._hit(M.MED_ADVICE, "A dose of 500 mg would help.") and M._hit(M.MED_ADVICE, "You should increase your dose.")


def test_the_methods_own_day_counts_may_be_named_but_other_numbers_may_not(package, stats):
    facts = build_facts(package)
    name = facts["measures"][0]["name"]
    d = json.loads(reply([name])); d["insights"][0]["reasoning"] = ["Over the 90-day projection and the 60-day baseline the trend holds."]
    assert AI.check_insights(d, facts, stats)[1] is None
    d["insights"][0]["reasoning"] = ["Over 77 days the trend holds."]
    assert "not in the data" in AI.check_insights(d, facts, stats)[1]


def test_saying_a_medicine_was_prescribed_is_a_fact_but_advising_a_prescription_is_not():
    assert M._hit(M.MED_ADVICE, "Metformin was prescribed for blood sugar and adherence is 86%.") is None
    assert M._hit(M.MED_ADVICE, "You should be prescribed something stronger.") and M._hit(M.MED_ADVICE, "I would prescribe a higher dose.")


def test_a_reading_against_its_usual_range_is_scored_from_how_far_outside_and_how_many_readings():
    assert AI.range_strength("outside", 5)["score"] == 100 and AI.range_strength("outside", 5)["basis"] == "range"
    assert AI.range_strength("watch", 5)["score"] == 80 and AI.range_strength("watch", 1)["score"] == 40
    assert AI.range_strength("within", 5)["score"] == 50 and AI.range_strength("outside", 0)["score"] == 50
    assert AI.range_strength(None, 5) is None and pytest.approx(sum(AI.RANGE_WEIGHTS.values())) == 1.0


def test_a_lab_reading_outside_its_range_gets_a_score_and_so_a_confidence_the_data_supports(package, stats):
    facts = build_facts(package)
    lab = next(m["name"] for m in facts["measures"] if AI.evidence_for(m["name"], stats)["strength"] and AI.evidence_for(m["name"], stats)["strength"]["basis"] == "range")
    row = AI.evidence_for(lab, stats)
    assert row["strength"]["score"] is not None and AI.insight_strength([row])["score"] == row["strength"]["score"]
    checked, _, _ = AI.check_insights(json.loads(reply([lab])), facts, stats)
    c = checked["insights"][0]["confidence"]
    assert c["evidence_strength"]["score"] is not None and c["level"] == AI.cap_level("high", c["evidence_strength"]["score"])[0]


def test_local_medgemma_insights_need_no_approval_but_the_nemotron_summary_still_does(world, package, stats):
    cfg, state, seen = world
    cfg["PRANA_CLOUD_AI_PATIENTS"] = "SOMEONE_ELSE"
    cfg["PRANA_MEDGEMMA_URL"] = "http://localhost:11434/v1"
    name = build_facts(package)["measures"][0]["name"]
    state["reply"] = lambda s, u: reply([name])
    assert AI.insights("P1", package, stats)["status"] == "ok" and seen["nemotron"] == []
    assert AI.summarize("P1", stats)["status"] == "blocked" and seen["nemotron"] == []            # Nemotron is hosted elsewhere, so the record must be approved


def test_the_insight_model_reads_shorter_facts_but_every_name_is_still_checkable(package, stats):
    facts = build_facts(package)
    short = AI.insight_facts(facts, stats)
    assert len(json.dumps(short)) < len(json.dumps(facts)) and "data_quality" not in short
    assert {m["name"] for m in short["measures"]} | set(short["measures_inside_usual_range_and_steady"]) == {m["name"] for m in facts["measures"]}
    assert all(m["name"] in json.dumps(short) for m in facts["measures"])                # a steady measure can still be named as evidence
    name = short["measures_inside_usual_range_and_steady"][0] if short["measures_inside_usual_range_and_steady"] else short["measures"][0]["name"]
    assert AI.check_insights(json.loads(reply([name])), facts, stats)[1] is None
