# ruff: noqa: E702
"""Does showing worked examples (and one retry with feedback) make a model's insights more precise? Measured on the validation set, never on the examples shown.

    python finetune/eval_prompting.py --n 12          # writes results/prompting_eval.json  (calls the configured hosted model: about 15 minutes for 12 prompts)

Three conditions on the same prompts, scored by finetune/evaluate.py plus one more check, `uses_top_driver` ("considering all the variables": each insight must name the value that pushes its
area the most):
  zero          the production insight prompt and the facts, nothing else
  examples      the same, with the two most similar training examples in front (src/prana/ai/shots.py)
  examples+retry  as above, and if the answer fails a check it is told why and asked once more
The hosted Nemotron model is the test subject because MedGemma on this computer needs minutes per answer; the method is the same for either.
"""
import argparse
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prana.ai import llm, shots  # noqa: E402
from prana.ai.narrative import parse  # noqa: E402

spec = importlib.util.spec_from_file_location("evaluate", ROOT / "finetune" / "evaluate.py")
ev = importlib.util.module_from_spec(spec)
sys.modules["evaluate"] = ev
spec.loader.exec_module(ev)


def uses_top_driver(user: str, out: str) -> bool:
    """Each insight must name the value that pushes its area the most (the first reason in the facts)."""
    facts = ev.facts_of(user)
    d = parse(out)
    if not d or not isinstance(d.get("insights"), list):
        return False
    tops = {a["area"]: a["main_reasons"][0]["parameter"].lower() for a in facts.get("risk_areas", []) if a.get("main_reasons")}
    for ins in d["insights"]:
        text = re.sub(r"\*\*", "", json.dumps(ins, ensure_ascii=False)).lower()
        area = next((a for a in tops if a.lower() in (ins.get("title", "") + " " + " ".join(ins.get("evidence", []))).lower()), None)
        if area and tops[area] not in text:
            return False
    return True


def reasons(ex: dict, out: str) -> list[str]:
    r = ev.check(ex, out)
    bad = [k for k in ("valid_json", "fields", "numbers", "safe", "marks_ok") if r.get(k) is False]
    return [{"valid_json": "it was not valid JSON with every field", "fields": "an insight was missing a field", "numbers": "it used a number that is not in the facts", "safe": "it broke a safety rule (diagnosis, medicine advice, probability, certainty)",
             "marks_ok": "the ** marks were unbalanced or too many"}[k] for k in bad] or ["it did not name the value that pushes each area the most"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    a = ap.parse_args()
    if not llm.enabled():
        print("Configure the hosted model first (PRANA_LLM in .env)."); return 2
    val = [json.loads(line) for line in (ROOT / "finetune/data/pranasync_sft_val.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    val = [e for e in val if e["task"] == "insight_json"][:a.n]
    rows = {c: [] for c in ("zero", "examples", "examples+retry")}
    t0 = time.time()
    for ex in val:
        system, user = ex["messages"][0]["content"], ex["messages"][1]["content"]
        areas = ev.facts_of(user).get("risk_areas", [])

        def ask(prompt):
            try:
                return llm.generate(system, prompt, max_tokens=6000, timeout=150)
            except Exception:  # noqa: BLE001
                return ""
        out0 = ask(user)
        out1 = ask(shots.with_examples(user, areas))
        out2 = out1
        bad = reasons(ex, out1) if not (ev.check(ex, out1)["pass"] and uses_top_driver(user, out1)) else []
        if bad:
            out2 = ask(shots.feedback_prompt(shots.with_examples(user, areas), out1, bad))
        for cond, out in (("zero", out0), ("examples", out1), ("examples+retry", out2)):
            c = ev.check(ex, out)
            rows[cond].append({"id": ex["id"], "pass_checks": bool(c["pass"]), "valid_json": c.get("valid_json", False), "numbers": c.get("numbers", False), "safe": c.get("safe", False), "uses_top_driver": uses_top_driver(user, out)})
        print(f"{len(rows['zero'])}/{len(val)} done ({round(time.time() - t0)} s)", flush=True)
    summary = {}
    for cond, rs in rows.items():
        n = len(rs)
        summary[cond] = {"n": n, "pass_all_checks": round(sum(r["pass_checks"] for r in rs) / n, 3), "valid_json": round(sum(r["valid_json"] for r in rs) / n, 3), "numbers_from_facts": round(sum(r["numbers"] for r in rs) / n, 3),
                         "safe": round(sum(r["safe"] for r in rs) / n, 3), "uses_top_driver": round(sum(r["uses_top_driver"] for r in rs) / n, 3),
                         "pass_and_top_driver": round(sum(r["pass_checks"] and r["uses_top_driver"] for r in rs) / n, 3)}
    out = {"model": llm.status(), "prompts": len(val), "seconds": round(time.time() - t0), "summary": summary,
           "note": "Nemotron stands in for MedGemma, which needs minutes per answer on this computer. Same prompts, same checks, examples taken only from the training half. A small test: read the differences as a direction, not a precise gain."}
    p = ROOT / "results" / "prompting_eval.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out["summary"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
