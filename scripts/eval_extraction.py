# ruff: noqa: E702
"""Which reader of uploaded documents is best: the pattern reader alone, or the pattern reader plus the NVIDIA Nemotron second reader?

    python scripts/eval_extraction.py --n 40            # writes results/extraction_eval.json

"Best" is judged the way a medical-insight benchmark judges it, adapted to reading values: RECALL (how many of the true values were found), PRECISION (how many of the values returned are right),
F1 (the balance of the two), and a safety count that matters more here than anywhere: INVENTED values (a number returned that is not the true one). Novelty has no meaning for reading a
number off a page, so it is not scored. The human check is the review page: the person confirms every value.

The documents are made up from values we choose, so the truth is known. Half use layouts the pattern reader was built for ("easy"); half use layouts it was not ("hard"): sentences, reordered
columns, abbreviations, compact lines. Only the made-up documents are sent to the hosted model, after the same identity removal the portal applies.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prana.risk import extract_ai  # noqa: E402
from prana.risk.extract import extract  # noqa: E402

KEYS = ["fasting_glucose", "hba1c", "ldl", "hdl", "total_chol", "triglycerides"]
RANGE = {"fasting_glucose": (72, 170, 0), "hba1c": (4.8, 9.8, 1), "ldl": (70, 210, 0), "hdl": (30, 80, 0), "total_chol": (140, 290, 0), "triglycerides": (60, 380, 0)}
UNIT = {"fasting_glucose": "mg/dL", "hba1c": "%", "ldl": "mg/dL", "hdl": "mg/dL", "total_chol": "mg/dL", "triglycerides": "mg/dL"}
EASY = {"fasting_glucose": "Fasting glucose: {v} {u}", "hba1c": "HbA1c: {v} {u}", "ldl": "LDL cholesterol: {v} {u}", "hdl": "HDL cholesterol: {v} {u}", "total_chol": "Total cholesterol: {v} {u}", "triglycerides": "Triglycerides: {v} {u}"}
HARD = {
    "fasting_glucose": ["Plasma glucose, fasted for 10 hours ........ {v} {u}", "{v} {u}   Glucose (fasting specimen)", "His sugar level came back at {v} {u} after fasting.", "FPG was {v}"],
    "hba1c": ["Glycated haemoglobin (A1c) came to {v}{u} this time", "Hb A1c ......... {v}", "{v}{u}  <- A1c result", "Our records show an A1c result of {v}{u} for this visit."],
    "ldl": ["Bad cholesterol (LDL-C) measured {v} {u}", "{v} {u} LDL particles, calculated", "LDL-C ..... {v}"],
    "hdl": ["Good cholesterol (HDL-C) measured {v} {u}", "{v} {u} HDL", "HDL-C ..... {v}"],
    "total_chol": ["TC {v} {u}", "Chol, total ...... {v} {u}", "The overall cholesterol was {v} {u}."],
    "triglycerides": ["TG {v} {u}", "Trigs ...... {v} {u}", "Triglyceride level of {v} {u} was recorded."],
}


def make(rng: random.Random, hard: bool) -> tuple[str, dict]:
    keys = rng.sample(KEYS, rng.randint(3, 6))
    truth, lines = {}, ["Visit summary", "Patient: Alex Morgan   DOB 1970-02-03   Phone 519-555-0142", "Date of report: 12 March 2026"]
    for k in keys:
        lo, hi, nd = RANGE[k]
        v = round(rng.uniform(lo, hi), nd) if nd else int(rng.uniform(lo, hi))
        truth[k] = float(v)
        lines.append((rng.choice(HARD[k]) if hard else EASY[k]).format(v=v, u=UNIT[k]))
    lines.append("Clinic note: patient counselled on diet and activity.")
    return "\n".join(lines) + "\n", truth


def score(found: dict, truth: dict) -> dict:
    ok = sum(1 for k, v in truth.items() if k in found and abs(found[k] - v) < 0.051)
    wrong = sum(1 for k, v in found.items() if k in truth and abs(found[k] - v) >= 0.051)
    spurious = sum(1 for k in found if k not in truth)
    return {"truth": len(truth), "found": len(found), "correct": ok, "wrong": wrong, "spurious": spurious}


def totals(rows: list[dict]) -> dict:
    t, f, c, w, s = (sum(r[k] for r in rows) for k in ("truth", "found", "correct", "wrong", "spurious"))
    p, r = (c / f if f else 0.0), (c / t if t else 0.0)
    return {"documents": len(rows), "true_values": t, "returned": f, "correct": c, "recall": round(r, 3), "precision": round(p, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "invented": w + s}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40, help="documents per layout kind")
    ap.add_argument("--no-ai", action="store_true", help="score the pattern reader only")
    a = ap.parse_args()
    rng = random.Random(20261124)
    ai_ok = (not a.no_ai) and extract_ai.llm.enabled()
    res = {"easy": {"patterns": [], "patterns_plus_nemotron": []}, "hard": {"patterns": [], "patterns_plus_nemotron": []}}
    latency, asked, ai_found, failed = [], 0, 0, 0
    for kind in ("easy", "hard"):
        for _ in range(a.n):
            text, truth = make(rng, kind == "hard")
            ex = extract("doc.txt", text.encode(), use_ai=False)
            base = {o["param"]: o["value"] for o in ex.observations if o["param"] in KEYS}
            res[kind]["patterns"].append(score(base, truth))
            if not ai_ok:
                continue
            t0 = time.time()
            extra, note = extract_ai.second_pass(text, set(base) | {"age", "sex_male"})
            latency.append(time.time() - t0); asked += 1; ai_found += len(extra); failed += 1 if note and "not available" in note else 0
            both = dict(base, **{o["param"]: o["value"] for o in extra if o["param"] in KEYS})
            res[kind]["patterns_plus_nemotron"].append(score(both, truth))
    out = {"method": {"recall": "share of true values found", "precision": "share of returned values that are right", "f1": "balance of the two", "invented": "wrong or unrequested values returned (safety count)"},
           "documents_per_kind": a.n, "model": extract_ai.llm.status() if ai_ok else "not used",
           "results": {k: {m: totals(v) for m, v in d.items() if v} for k, d in res.items()}}
    allp = res["easy"]["patterns"] + res["hard"]["patterns"]
    out["results"]["all"] = {"patterns": totals(allp)}
    if ai_ok:
        out["results"]["all"]["patterns_plus_nemotron"] = totals(res["easy"]["patterns_plus_nemotron"] + res["hard"]["patterns_plus_nemotron"])
        out["nemotron"] = {"calls": asked, "failed_calls": failed, "values_added": ai_found, "median_seconds": round(sorted(latency)[len(latency) // 2], 1), "slowest_seconds": round(max(latency), 1)}
        b, n = out["results"]["all"]["patterns"], out["results"]["all"]["patterns_plus_nemotron"]
        out["decision"] = ("Use the second reader: recall and F1 rose and no invented values were added." if n["f1"] > b["f1"] + 0.02 and n["invented"] <= b["invented"]
                           else "Do not rely on the second reader: it did not improve F1 enough, or it added invented values.")
    p = ROOT / "results" / "extraction_eval.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
