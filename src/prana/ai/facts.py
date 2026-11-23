"""The facts the AI is given about one patient, and the rule that keeps it honest.

Code does only the arithmetic here (the values, baselines, trend directions, projections and the published risk formulas were computed before
this point). The AI reads these facts and writes all the text. It may quote only numbers that appear in the facts: `numbers_ok` checks that.
"""
from __future__ import annotations

import json
import re

NUM = re.compile(r"\d+(?:\.\d+)?")
SMALL_OK = 12   # small whole numbers ("3 months", "2 of 28", "10 years") are allowed even when they are not in the facts


def _norm(n: str) -> str:
    return str(float(n)).rstrip("0").rstrip(".") if "." in n else str(int(n))


def build_facts(p: dict) -> dict:
    """Compact, plain facts about this patient for the AI. No instructions and no prose, only values."""
    pr, o = p.get("profile", {}), p.get("outlook", {})
    ref = p.get("reference", {}).get("items", [])
    facts: dict = {
        "patient": {"age": pr.get("age"), "sex": pr.get("sex"), "family_history": pr.get("family"), "allergies": pr.get("allergies"),
                    "record_from": p["window"][0], "record_to": p["window"][1]},
        "measures": [{"name": i["label"].split(" (")[0], "recent": f"{i['value_text']} {i['unit']}".strip(), "category": i["category"], "usual_reference": i["reference_text"],
                      "against_own_baseline": i.get("change") or "not tracked", "guide_only": bool(i.get("soft"))} for i in ref],
        "trends": [{"measure": w["label"], "status": w["category"], "direction": w["direction"], "change": w["change"],
                    "projection_in_3_months": ({"value": w["projection"]["value"], "likely_range": [w["projection"]["low"], w["projection"]["high"]]} if w.get("projection") else None)}
                   for w in o.get("watch", {}).get("items", [])],
        "patterns": [],
        "medicines": [{"name": m["name"], "dose": m["dose"], "frequency": m["freq"], "for": m["for"], "status": m["status"], "since": m["start"], "stopped": m.get("end")} for m in p.get("meds", [])],
        "history_on_record": [{"date": e["d"], "what": e["text"]} for e in p.get("events", []) if e["t"] == "history"],
        "recent_symptoms": [{"date": e["d"], "what": e["text"]} for e in sorted((e for e in p.get("events", []) if e["t"] == "symptoms"), key=lambda e: e["d"], reverse=True)[:5]],
        "missing_information": [],
        "data_quality": {k: p.get("quality", {}).get(k) for k in ("vitals_days", "wearable_days", "vitals_blank_cells", "wearable_blank_cells", "lab_unit_conversions")},
    }
    names = {m["id"]: m["name"] for m in p.get("meds", [])}
    per_med: dict[str, list[float]] = {}
    for a in p.get("adherence", []):
        per_med.setdefault(names.get(a["med"], a["med"]), []).append(a["pct"])
    facts["adherence"] = [{"medicine": k, "average_percent_of_doses_taken": round(sum(v) / len(v)), "records": len(v)} for k, v in per_med.items()]
    for sc in p.get("scenarios", []):
        if sc.get("status") == "not_applicable":
            continue
        facts["patterns"].append({
            "area": sc["title"], "result": sc["status_text"], "pattern_found": bool(sc["surfaced"]), "pattern_started": sc.get("pattern_start"),
            "signals_that_moved": [{"measure": e.get("label", "").split(" (")[0], "from": e.get("first", e.get("baseline_mean")), "to": e.get("last", e.get("recent_mean"))} for e in sc.get("evidence", [])[:6]],
            "linked_history": [c["text"] for c in sc.get("context", []) if c.get("type") != "symptoms"][:3]})
        facts["missing_information"] += [{"item": m["item"], "why": m["reason"]} for m in sc.get("missing_data", [])]
    try:                                   # the three-area risk model: a class, the reasons and what is missing, never a probability
        from prana.risk import service as risk_service
        facts["risk_areas"] = risk_service.brief(p["id"]) if p.get("id") else []
    except Exception:                      # the model files may be absent on a fresh checkout; the rest of the facts stand on their own
        facts["risk_areas"] = []
    return facts


def facts_json(facts: dict) -> str:
    return json.dumps(facts, ensure_ascii=False, separators=(",", ":"), default=str)


def allowed_numbers(facts: dict) -> set[str]:
    """Every number in the facts, plus the whole-number rounding of large decimals (140.9 may be written as 141). Small decimals such as an HbA1c of 6.32 are not rounded: 6 would mislead."""
    out = set()
    for n in NUM.findall(facts_json(facts)):
        out.add(_norm(n))
        if "." in n and float(n) >= 50:
            out.add(str(round(float(n))))
    return out


def numbers_ok(text: str, allowed: set[str]) -> list[str]:
    """Numbers in `text` that are neither in the facts nor small whole numbers. An empty list means the text is clean."""
    bad = []
    for n in NUM.findall(text):
        v = _norm(n)
        if v in allowed or ("." not in n and int(n) <= SMALL_OK):
            continue
        bad.append(n)
    return bad
