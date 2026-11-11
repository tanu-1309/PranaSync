"""Worked examples from the project's own data: nearest training examples only, never the validation half, other people only, and a clear format."""
import json
from pathlib import Path

import pytest

from prana.ai import shots

ROOT = Path(__file__).resolve().parents[1] / "finetune" / "data"
needs_data = pytest.mark.skipif(not (ROOT / "pranasync_sft_train.jsonl").exists(), reason="dataset not built (python finetune/build_dataset.py)")
AREAS = [{"area": "Blood pressure", "class": "Moderate", "evidence_strength": "good", "main_reasons": [], "missing_parameters": []},
         {"area": "Blood sugar (diabetes)", "class": "Higher", "evidence_strength": "good", "main_reasons": [], "missing_parameters": ["LDL cholesterol"]},
         {"area": "Heart and circulation", "class": "Higher", "evidence_strength": "fair", "main_reasons": [], "missing_parameters": []}]


@needs_data
def test_the_nearest_examples_look_alike_and_come_from_different_people():
    near = shots.nearest(AREAS, 2)
    assert len(near) == 2 and near[0]["group"] != near[1]["group"]
    want = shots._vector(AREAS)
    dist = [sum(abs(a - b) for a, b in zip(n["vec"], want)) for n in near]
    far = min(sum(abs(a - b) for a, b in zip(e["vec"], want)) for e in shots._pool("insight_json"))
    assert dist[0] == far                                                          # the closest one really is the closest


@needs_data
def test_examples_never_come_from_the_validation_half():
    val_groups = {json.loads(line)["group"] for line in (ROOT / "pranasync_sft_val.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()}
    assert not ({e["group"] for e in shots._pool("insight_json")} & val_groups)


@needs_data
def test_the_prompt_shows_correct_answers_in_the_right_format_and_ends_with_the_real_facts():
    p = shots.with_examples('FACTS: {"risk_areas": []}', AREAS)
    assert "EXAMPLE 1 INPUT" in p and "EXAMPLE 2 CORRECT ANSWER" in p and p.rstrip().endswith('FACTS: {"risk_areas": []}') and "Never copy a number" in p
    assert shots.with_examples("x", AREAS, task="no_such_task") == "x"            # nothing to show: the prompt is unchanged


def test_a_retry_names_exactly_what_failed():
    p = shots.feedback_prompt("FACTS", "old answer", ["it used a number that is not in the facts", "it broke a safety rule"])
    assert "REJECTED" in p and "- it used a number that is not in the facts" in p and "- it broke a safety rule" in p and p.startswith("FACTS")
