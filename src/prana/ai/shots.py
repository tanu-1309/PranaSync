"""Worked examples from the project's own data, put in front of a model before it answers (what you can do for "tuning" without changing the model's weights).

Real fine-tuning changes the model; this teaches it in the prompt. For one person's facts it finds the two training examples whose three risk areas look most alike (same classes, same
amount of evidence) and shows them with their correct answers, in exactly the format the portal needs. The examples come only from the TRAINING half of finetune/data (never the validation
half used to score), and they are other people's facts, so nothing about the person leaks the other way.

Measured, not assumed: finetune/eval_prompting.py scores zero examples against two examples, with the same rails. See results/prompting_eval.json.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

TRAIN = Path(__file__).resolve().parents[3] / "finetune" / "data" / "pranasync_sft_train.jsonl"
CLASSES = ("Lower", "Moderate", "Higher", "Not enough information yet")
EVIDENCE = ("not enough", "limited", "fair", "good")


def _vector(areas: list[dict]) -> tuple:
    """Per area: which class and how much evidence, as numbers a distance can use."""
    out = []
    for a in sorted(areas, key=lambda x: x.get("area", "")):
        c = a.get("class", "")
        e = a.get("evidence_strength", "")
        out += [CLASSES.index(c) if c in CLASSES else 3, EVIDENCE.index(e) if e in EVIDENCE else 0, min(len(a.get("missing_parameters", [])), 5)]
    return tuple(out)


@lru_cache(maxsize=2)
def _pool(task: str) -> list[dict]:
    if not TRAIN.exists():
        return []
    pool = []
    for line in TRAIN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ex = json.loads(line)
        if ex["task"] != task:
            continue
        user = ex["messages"][1]["content"]
        try:
            facts = json.JSONDecoder().raw_decode(user[user.index("{"):])[0]
        except ValueError:
            continue
        areas = facts.get("risk_areas") or []
        if len(areas) == 3:
            pool.append({"vec": _vector(areas), "user": user, "answer": ex["messages"][2]["content"], "group": ex["group"]})
    return pool


def nearest(areas: list[dict], k: int = 2, task: str = "insight_json") -> list[dict]:
    """The k training examples closest to these risk areas, each from a different person."""
    want, seen, out = _vector(areas), set(), []
    for ex in sorted(_pool(task), key=lambda e: sum(abs(a - b) for a, b in zip(e["vec"], want))):
        if ex["group"] in seen:
            continue
        seen.add(ex["group"])
        out.append(ex)
        if len(out) == k:
            break
    return out


def with_examples(user_prompt: str, areas: list[dict], k: int = 2, task: str = "insight_json") -> str:
    """The prompt with worked examples in front. Unchanged when there are none to show."""
    shots = nearest(areas, k, task)
    if not shots:
        return user_prompt
    parts = ["WORKED EXAMPLES. They are other people, shown only so you can see the exact format, the plain wording, and which values to name. Never copy a number from them.\n"]
    for i, ex in enumerate(shots, 1):
        parts.append(f"EXAMPLE {i} INPUT:\n{ex['user']}\n\nEXAMPLE {i} CORRECT ANSWER:\n{ex['answer']}\n")
    parts.append("NOW THE REAL ONE. Use only its facts.\n" + user_prompt)
    return "\n".join(parts)


def feedback_prompt(user_prompt: str, previous: str, reasons: list[str]) -> str:
    """One more try: the same task, told exactly which checks the last answer failed."""
    return (f"{user_prompt}\n\nYOUR PREVIOUS ANSWER WAS REJECTED by the safety and format checks for these reasons:\n- " + "\n- ".join(reasons[:5])
            + "\n\nWrite the whole answer again, fixing exactly those problems. Quote only numbers that are in the facts. Return only the JSON.")
