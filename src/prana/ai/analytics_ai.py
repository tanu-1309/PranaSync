"""The two AI jobs on the Analytics & Intelligence page, kept apart on purpose.

  NVIDIA Nemotron  writes the plain-language summary of the analysis and one short explanation for each graph. It sees only the numbers the graphs show.
  Google MedGemma  reads the patient's facts and gives a few ranked insights. Each insight says what made the model state it (the evidence and its steps),
                   how medical information helps read it, and how confident the analysis is.

Honest confidence. Two separate things are shown and never merged:
  * evidence strength: a score from 0 to 100 that CODE computes from the statistics behind the insight (how big the change is, how strong the trend test is,
    how complete the data is). It is a transparent rule of thumb, not a probability. Its inputs are shown next to it.
  * the model's confidence level (low, moderate, high) with its own reason. Code lowers it if the evidence strength does not support it.
Medical information: the model's explanation of what a measure means is labelled as the model's general knowledge. Only passages from the approved knowledge base are
shown as cited sources, and if there are none the page says so.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time

from prana.ai import assessment_store, guardrails, knowledge, llm, medgemma, model_router, shots
from prana.ai import medical_explain as M
from prana.ai.facts import allowed_numbers, build_facts, facts_json, numbers_ok
from prana.ai.narrative import parse
from prana.config import setting
from prana.ai.recommend import banned_hits

log = logging.getLogger("prana.analytics_ai")
VERSION = "3"
TASK_SUMMARY, TASK_INSIGHTS = "analytics_summary", "analytics_insights"
LEVELS = ("low", "moderate", "high")
NO_DIAGNOSIS = "This describes the patient's own data. It is not a diagnosis."
METHOD_NUMBERS = {"30", "60", "90", "150"}   # day counts the method itself uses (30 and 90-day projections, the 60-day baseline, the 150-day pattern window): naming them is not inventing a value

# ---------------------------------------------------------------- evidence strength (computed by code)
WEIGHTS = {"size_of_change": 0.40, "trend_test": 0.35, "data_coverage": 0.25}          # evidence of a CHANGE over time
RANGE_WEIGHTS = {"how_far_outside": 0.5, "repeat_readings": 0.5}                          # evidence about a reading against its usual range


def _norm(label: str) -> str:
    return re.sub(r"\s*\(.*\)$", "", str(label or "")).strip().lower()


def signal_strength(effect, p, coverage, threshold: float) -> dict | None:
    """0 to 100 from three things the statistics already hold. None if the measure has no baseline and trend (for example a single lab reading)."""
    if effect is None or p is None or coverage is None:
        return None
    size = min(abs(effect) / (2 * threshold), 1.0)                           # twice the 0.8 threshold counts as full size
    trend = 1.0 if p < 0.001 else 0.75 if p < 0.01 else 0.5 if p < 0.05 else 0.2
    data = max(0.0, min(float(coverage), 1.0))
    score = round(100 * (WEIGHTS["size_of_change"] * size + WEIGHTS["trend_test"] * trend + WEIGHTS["data_coverage"] * data))
    return {"score": score, "basis": "change", "size_of_change": round(size, 2), "trend_test": trend, "data_coverage": round(data, 2)}


def range_strength(flag, n) -> dict | None:
    """For a reading judged against its usual range (no baseline or trend): how far outside it is (outside 1.0, near the edge 0.6, inside 0) and how many readings there are (5 or more counts fully)."""
    if flag is None or n is None:
        return None
    far, repeat = {"outside": 1.0, "watch": 0.6}.get(flag, 0.0), min(float(n) / 5.0, 1.0)
    return {"score": round(100 * (RANGE_WEIGHTS["how_far_outside"] * far + RANGE_WEIGHTS["repeat_readings"] * repeat)), "basis": "range", "how_far_outside": far, "repeat_readings": round(repeat, 2)}


def evidence_for(name: str, stats: dict) -> dict:
    """What the statistics say about one measure the insight names, matched by name. Every value here comes from the analysis."""
    n = _norm(name)
    hit = lambda label: bool(n) and (n in _norm(label) or _norm(label) in n)   # noqa: E731
    ref = next((r for r in stats["reference"]["items"] if hit(r["label"])), None)
    bases = [r for r in stats["baseline"] if hit(r["label"]) and r["effect_size"] is not None]
    base = max(bases, key=lambda r: (r["status"] == "changed", abs(r["effect_size"])), default=None)
    tr = next((t for t in stats["trend"] if base and t["key"] == base["key"] and t["area"] == base["area"]), None)
    fc = next((f for f in stats["forecast"]["items"] if hit(f["label"]) and f.get("projection")), None)
    row = {"measure": (ref or base or {}).get("label") or name, "found": bool(ref or base)}
    if ref:
        row.update(value=f"{ref['value_text']} {ref['unit'] or ''}".strip(), reference=ref["reference_text"], category=ref["category"], measured=ref["as_of"])
    if base:
        row.update(baseline=base["baseline_mean"], recent=base["recent_mean"], change=base["change"], effect_size=base["effect_size"], result=base["status"], unit=base["unit"])
    if tr:
        row.update(trend=tr["trend"], p_value=tr["p_value"], observations=tr["n_observations"], coverage=tr["coverage"])
    if fc:
        p90 = next((x for x in fc["projection"] if x["days"] == 90), fc["projection"][-1])
        row["projection"] = {"days": p90["days"], "value": p90["value"], "low": p90["low"], "high": p90["high"]}
    row["strength"] = signal_strength(base and base["effect_size"], tr and tr["p_value"], tr and tr["coverage"], stats["charts"]["effect_threshold"]) if base and tr else None
    if row["strength"] is None and ref:
        row["strength"] = range_strength(ref["flag"], ref.get("n"))
    return row


def insight_strength(rows: list[dict]) -> dict:
    parts = [r["strength"] for r in rows if r.get("strength")]
    if not parts:
        return {"score": None, "why": "The statistics hold no baseline, trend or usual-range result for what this insight names, so no evidence strength is scored."}
    return {"score": round(sum(p["score"] for p in parts) / len(parts)), "signals_scored": len(parts), "weights": {"change_over_time": WEIGHTS, "against_usual_range": RANGE_WEIGHTS},
            "why": "Computed from the statistics: for a change over time, the size of the change, the strength of the trend test and how complete the data is; for a reading against its usual range, how far outside it is and how many readings there are. A rule of thumb, not a probability."}


def cap_level(model_level: str, score: int | None) -> tuple[str, bool]:
    """The confidence level the evidence supports. The model may choose a lower level, never a higher one."""
    ceiling = "low" if score is None or score < 40 else "moderate" if score < 70 else "high"
    level = model_level if model_level in LEVELS else "low"
    capped = LEVELS.index(level) > LEVELS.index(ceiling)
    return (ceiling if capped else level), capped


# ---------------------------------------------------------------- Nemotron: the summary and one line per graph
def stats_for_ai(stats: dict) -> dict:
    """Only the numbers the graphs and tiles show, as plain facts. No patient id."""
    o, area = stats["overview"], lambda a: str(a or "").split(" / ")[0]
    return {
        "overview": {k: o[k] for k in ("signals_in_scope", "signals_analysed", "signals_changed", "patterns_detected", "reference_outside", "reference_watch", "reference_within", "missing_items")}, "data_completeness_percent": None if o["data_completeness"] is None else round(100 * o["data_completeness"]),
        "effect_chart": {"threshold": stats["charts"]["effect_threshold"], "number_of_bars": len(stats["charts"]["effect_sizes"]), "bars_past_threshold": sum(1 for r in stats["charts"]["effect_sizes"] if r["effect_size"] is not None and r["effect_size"] >= stats["charts"]["effect_threshold"]), "bars": [{"measure": r["label"], "area": area(r["area"]), "effect_size": r["effect_size"], "result": r["status"]} for r in stats["charts"]["effect_sizes"]]},
        "completeness_chart": {"number_of_measures": len(stats["missing"]["series"]), "measures": [{"measure": s["label"], "percent_of_days_with_a_reading": None if s["share"] is None else round(100 * s["share"])} for s in stats["missing"]["series"]]},
        "forecast_chart": {"number_of_projections": len(stats["forecast"]["charts"]), "projections": [{"measure": c["label"], "unit": c["unit"], "projection": c["projection"]} for c in stats["forecast"]["charts"]]},
        "forecast_rule": stats["forecast"]["gate"],
        "reference_chart": {"number_listed": sum(1 for r in stats["reference"]["items"] if r["flag"] != "within"), "results": [{"measure": r["label"], "value": f"{r['value_text']} {r['unit'] or ''}".strip(), "range": r["reference_text"], "position": r["category"]} for r in stats["reference"]["items"] if r["flag"] != "within"]},
        "patterns": [{"area": area(m["area"]), "signals": m["pattern_signals"]} for m in stats["multi_signal"] if m["surfaced"]],
    }


SUMMARY_SYSTEM = """You write the plain-language summary of a patient's analytics page and one short explanation for each graph. You are given FACTS: only the numbers the graphs show.
HARD RULES
- Quote only numbers and measure names that appear in the FACTS, exactly as given. Never calculate, estimate, round or count a number: use the counts the FACTS give (for example number_of_bars), and do not count items yourself.
- Never diagnose, never advise on medicines, never reassure when something is outside its range or data is missing. Calm, short sentences a teenager could follow. No emojis.
- "effect size" is how far a measure moved from the patient's own baseline in baseline standard deviations. A bar past the threshold met the size rule. Positive means moving in the direction of concern.
- Explain what the result means for the patient in everyday words. Do not describe how the chart is drawn (not "the chart shows 15 bars"). Say percentages as whole percentages using the percent values given.
- If a graph has no data (for example no forecast passed the strict rule), say that in one sentence.
OUTPUT: return ONLY one JSON object, no markdown fences:
{"summary": "4 to 6 sentences about the whole analysis", "graphs": {"effect": "2 sentences", "forecast": "2 sentences", "completeness": "2 sentences", "reference": "2 sentences"}}"""


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def _bad_text(strings, allowed, check_numbers: bool = True) -> str | None:
    for t in strings:
        if check_numbers and (bad := numbers_ok(t, allowed)):
            return f"it used a number that is not in the data ({bad[0]})"
        if hits := [h for h in banned_hits(t) if h not in ("diagnos", "emergency")]:
            return f"it used a phrase that is not allowed ({hits[0]})"
        for rx, what in ((M.DIAGNOSIS_CLAIMS, "a diagnosis claim"), (M.MED_ADVICE, "medicine advice"), (M.FALSE_REASSURANCE, "false reassurance")):
            if h := M._hit(rx, t):
                return f"it contained {what} ({h!r})"
        if v := guardrails.new_violation(t):
            return v
    return None


def _key(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in (VERSION, *parts)).encode()).hexdigest()


def _result(task: str, status: str, **kw) -> dict:
    return {"workflow": task, "status": status, "model": None, "message": None, "cached": False, **kw}


def _model(res: dict) -> dict:
    return {k: res.get(k) for k in ("provider", "model_name", "model_version", "status", "latency_ms", "fallback_from")}


def summarize(pid: str, stats: dict, *, cached_only: bool = False) -> dict:
    """Nemotron's summary and graph explanations. Stored per patient and model; one generation at a time; a failure cools down. Never raises."""
    try:
        data = stats_for_ai(stats)
        key = _key(model_router.routes()["general"], llm.status(), hashlib.sha1(facts_json(data).encode()).hexdigest())
        if cached := assessment_store.get(pid, TASK_SUMMARY, "nemotron", key):
            return {**cached, "cached": True}
        if cached_only:
            return _result(TASK_SUMMARY, "not_generated", message="Nothing has been written for this record yet.")
        if not M.cloud_allowed(pid):
            return _result(TASK_SUMMARY, "blocked", message="This record has not been approved for use with an external AI model, so nothing was sent.")
        if (wait := M._cooling(pid, TASK_SUMMARY)) is not None:
            return {**wait, "workflow": TASK_SUMMARY}
        with M._LOCKS[(pid, TASK_SUMMARY)]:
            if cached := assessment_store.get(pid, TASK_SUMMARY, "nemotron", key):
                return {**cached, "cached": True}
            res = model_router.run("general", SUMMARY_SYSTEM, "FACTS:\n" + facts_json(data))
            parsed = parse(res.get("text") or "") if res["status"] == "ok" else None
            why = None
            if res["status"] != "ok":
                why = res.get("message") or "The AI model could not be reached."
            elif not parsed or not isinstance(parsed.get("summary"), str) or not isinstance(parsed.get("graphs"), dict) or not all(isinstance(parsed["graphs"].get(k), str) and parsed["graphs"][k].strip() for k in ("effect", "forecast", "completeness", "reference")):
                why = "the reply did not have the summary and the four graph explanations"
            else:
                bad = _bad_text(list(_strings(parsed)), allowed_numbers(data) | METHOD_NUMBERS)
                why = f"The AI's text did not pass the safety checks ({bad}), so it is not shown." if bad else None
            if why:
                M._FAILED_UNTIL[(pid, TASK_SUMMARY)] = time.monotonic() + M.COOLDOWN
                return _result(TASK_SUMMARY, "error", message=why, model=_model(res))
            out = _result(TASK_SUMMARY, "ok", summary=parsed["summary"], graphs={k: parsed["graphs"][k] for k in ("effect", "forecast", "completeness", "reference")}, model=_model(res),
                          generated_at=time.strftime("%Y-%m-%d %H:%M"), validation="passed: every number came from the graphs' data and no banned wording was used")
            assessment_store.put(pid, TASK_SUMMARY, "nemotron", key, res["model_name"], res.get("model_version", ""), out)
            return out
    except Exception as e:  # noqa: BLE001
        log.error("Analytics summary failed unexpectedly: %s", type(e).__name__)
        return _result(TASK_SUMMARY, "error", message="The summary could not be written just now.")


# ---------------------------------------------------------------- MedGemma: insights with reasons, confidence and medical context
INSIGHT_SYSTEM = """You are the insight model of a patient health-record portal. You are given FACTS about one patient (already calculated by a separate statistics program) and sometimes REFERENCES.
Give exactly 3 insights, most important first. For each one say what made you state it, and how medical information helps read it.
HARD RULES
- Quote only numbers, dates, units and measure names that appear in the FACTS, exactly as given. Never calculate, estimate or round a number.
- You explain evidence. You never diagnose and never write that the patient has, is or was diagnosed with a condition. Never advise starting, stopping or changing a medicine or mention a dose.
- Never reassure when something is outside its range or information is missing. Say when data is missing.
- Changes that happen around the same time are not proof that one caused another. Say so.
- "evidence" lists the measures or patterns that support the insight. Copy each one exactly from "allowed_evidence_names" in the FACTS and use no other label. Do not state an insight the FACTS do not support.
- "reasoning" is exactly 2 short steps showing how the evidence leads to the statement (what changed, against what, since when).
- "medical_context" says what the measure or pattern means medically and why that helps interpret the finding. It is your general medical knowledge: do not present it as a cited source. Cite nothing, and do not quote any patient value that is not in the FACTS. You may mention a general guideline cut-off here and only here.
- "confidence" is "low", "moderate" or "high": how well the facts support the statement. "confidence_reason" says why in one sentence. Use "low" when the evidence is a single reading or the data is incomplete.
- Plain, calm language. No emojis. Keep every field short: the statement one sentence, the medical context two sentences. Think briefly: do not write long reasoning before the answer.
- Write so a patient understands the numbers: give each value with its unit and say in plain words what it shows (for example "an HbA1c of 6.32 %, above the usual range, reflects average blood sugar over the past two to three months"). Explain a medical word in a few plain words the first time you use it.
- Put **double asterisks** around the few words that matter most in a field: a measure with its value and unit, and the direction words (above, within, outside, rising, steady). At most 3 marked phrases per field, and mark nothing else.
OUTPUT: return ONLY one JSON object, no markdown fences:
{"overall": "1 to 2 sentences on what matters most",
 "insights": [{"title": "short", "statement": "1 to 2 sentences", "evidence": ["measure or pattern"], "reasoning": ["step", "step"], "medical_context": "2 to 3 sentences",
               "confidence": "low or moderate or high", "confidence_reason": "one sentence", "next_step": "one safe step such as discussing it with the care team; never a medicine change"}],
 "uncertainty": ["at least one"], "limitations": ["at least one"]}"""


def insight_facts(facts: dict, stats: dict) -> dict:
    """The facts shown to the insight model, shortened so it reads less and answers sooner: measures inside their usual range and steady are listed by name only. Checks still use the full facts."""
    odd = {_norm(r["label"]) for r in stats["reference"]["items"] if r["flag"] != "within"}
    keep, rest = [], []
    for m in facts["measures"]:
        (keep if _norm(m["name"]) in odd or m.get("against_own_baseline") not in (None, "stable", "not tracked") else rest).append(m)
    out = {k: v for k, v in facts.items() if k != "data_quality"}
    out["measures"], out["measures_inside_usual_range_and_steady"] = keep, [m["name"] for m in rest]
    names = [m["name"] for m in facts["measures"]] + [t["measure"] for t in facts.get("trends", [])] + [p["area"] for p in facts.get("patterns", [])] + [m["name"] for m in facts.get("medicines", [])]
    names += ["risk_areas"] + [a["area"] for a in facts.get("risk_areas", [])]
    out["allowed_evidence_names"] = list(dict.fromkeys(names))          # the only strings an insight may list as evidence, so a small model does not invent its own labels
    return out


def check_insights(d: dict, facts: dict, stats: dict) -> tuple[dict | None, str | None, list[str]]:
    """(checked result, None, adjustments) or (None, reason, []). Unsupported insights are dropped; unsafe wording rejects the whole answer."""
    if not isinstance(d, dict) or not isinstance(d.get("overall"), str) or not isinstance(d.get("insights"), list) or not d["insights"]:
        return None, "the reply did not have an overall line and insights", []
    for k in ("uncertainty", "limitations"):
        if not isinstance(d.get(k), list) or not [x for x in d[k] if isinstance(x, str) and x.strip()]:
            return None, f"'{k}' was missing", []
    # Every number must come from the record, except in "medical_context": that field is the model's general medical knowledge (it may mention guideline cut-offs), is labelled as
    # such on the page, and is still checked for diagnosis claims, medicine advice and false reassurance.
    general = [i["medical_context"] for i in d["insights"] if isinstance(i, dict) and isinstance(i.get("medical_context"), str)]
    rest = [t for t in _strings(d) if t not in general]
    if bad := _bad_text(rest, allowed_numbers(facts) | METHOD_NUMBERS) or _bad_text(general, set(), check_numbers=False):
        return None, bad, []
    corpus, kept, notes = facts_json(facts).lower(), [], []
    for i in d["insights"]:
        ok = isinstance(i, dict) and all(isinstance(i.get(k), str) and i[k].strip() for k in ("title", "statement", "medical_context", "confidence_reason", "next_step")) \
            and isinstance(i.get("reasoning"), list) and i["reasoning"] and all(isinstance(x, str) for x in i["reasoning"]) \
            and isinstance(i.get("evidence"), list) and i["evidence"] and all(isinstance(x, str) and x.lower() in corpus for x in i["evidence"])
        if not ok:
            notes.append("An insight was dropped because it was incomplete or named something that is not in the record.")
            continue
        rows = [evidence_for(e, stats) for e in i["evidence"]]
        strength = insight_strength(rows)
        level, capped = cap_level(str(i.get("confidence", "")).lower(), strength["score"])
        kept.append({"title": i["title"], "statement": i["statement"], "reasoning": i["reasoning"], "evidence": rows, "medical_context": i["medical_context"], "next_step": i["next_step"],
                     "confidence": {"level": level, "model_level": str(i.get("confidence", "")).lower(), "reason": i["confidence_reason"], "capped": capped, "evidence_strength": strength}})
        if capped:
            notes.append(f"The confidence for '{i['title']}' was lowered to {level}, because the statistics behind it do not support more.")
    if not kept:
        return None, "none of the insights was supported by the record", []
    return {"overall": d["overall"], "insights": kept, "uncertainty": [x for x in d["uncertainty"] if isinstance(x, str)], "limitations": [x for x in d["limitations"] if isinstance(x, str)]}, None, notes


def _medical_information(kept: list[dict]) -> tuple[list[dict], dict]:
    """Approved passages for each insight (looked up with the measure names only, no numbers), and one overall note on what the knowledge base could offer."""
    total = 0
    for i in kept:
        found = knowledge.retrieve(knowledge.safe_query(" ".join(e["measure"] for e in i["evidence"])), k=2)
        guidance = [{k: r[k] for k in ("title", "source", "url", "published", "version", "section", "passage")} for r in found["results"]]
        i["sources"] = guidance
        total += len(guidance)
    return kept, {"passages_used": total, "note": None if total else "No approved medical reference is loaded for these topics, so the explanation above is the model's general knowledge, not a cited source."}


def insights(pid: str, payload: dict, stats: dict, *, cached_only: bool = False, allow_fallback: bool = False) -> dict:
    """MedGemma's insights. Stored per patient, model and version; one generation at a time; a failure cools down. Never raises."""
    try:
        facts = build_facts(payload)
        provider = model_router.routes()["medical"]
        route = "nemotron" if allow_fallback and not medgemma.status()["configured"] else provider
        key = _key(route, M._model_identity(), hashlib.sha1(facts_json(facts).encode()).hexdigest(), hashlib.sha1(json.dumps(knowledge.stats()["sources"], default=str, sort_keys=True).encode()).hexdigest())
        if cached := assessment_store.get(pid, TASK_INSIGHTS, route, key):
            return {**cached, "cached": True}
        if cached_only:
            return _result(TASK_INSIGHTS, "not_generated", message="No insights have been generated for this record yet.")
        if not M.may_send(pid, route):
            return _result(TASK_INSIGHTS, "blocked", message="This record has not been approved for use with an external AI model, so nothing was sent.")
        if (wait := M._cooling(pid, TASK_INSIGHTS)) is not None:
            return {**wait, "workflow": TASK_INSIGHTS}
        with M._LOCKS[(pid, TASK_INSIGHTS)]:
            if cached := assessment_store.get(pid, TASK_INSIGHTS, route, key):
                return {**cached, "cached": True}
            user = f"FACTS:\n{facts_json(insight_facts(facts, stats))}"
            if setting("PRANA_AI_SHOTS") == "1":          # worked examples from our own data in front of the facts (off until finetune/eval_prompting.py shows it helps)
                user = shots.with_examples(user, facts.get("risk_areas") or [])
            prompt, notes, res, why = user, [], {}, None
            for _ in range(2):
                res = model_router.run("medical", INSIGHT_SYSTEM, prompt, allow_fallback=allow_fallback)
                if res["status"] != "ok":
                    break
                parsed = parse(res.get("text") or "")
                checked, why, notes = check_insights(parsed, facts, stats) if parsed else (None, "the reply was not valid JSON", [])
                if checked:
                    kept, retrieval = _medical_information(checked["insights"])
                    out = _result(TASK_INSIGHTS, "ok", **{**checked, "insights": kept}, retrieval=retrieval, model=_model(res), safety={"adjustments": notes},
                                  generated_at=time.strftime("%Y-%m-%d %H:%M"), disclaimer=NO_DIAGNOSIS)
                    assessment_store.put(pid, TASK_INSIGHTS, res["provider"], key, res["model_name"], res.get("model_version", ""), out)
                    return out
                log.warning("Analytics insights rejected: %s", why)
                prompt = f"{user}\n\nYour previous reply was rejected because {why}. Return only the corrected JSON object."
            else:
                res = {**res, "status": "rejected", "message": medgemma.MESSAGES["rejected"], "kind": "rejected"}
            M._FAILED_UNTIL[(pid, TASK_INSIGHTS)] = time.monotonic() + M.COOLDOWN
            return _result(TASK_INSIGHTS, "error", kind=res.get("kind"), message=res.get("message") or medgemma.MESSAGES["unavailable"], detail=why if res.get("kind") == "rejected" else None, model=_model(res))
    except Exception as e:  # noqa: BLE001
        log.error("Analytics insights failed unexpectedly: %s", type(e).__name__)
        return _result(TASK_INSIGHTS, "error", message=medgemma.MESSAGES["unavailable"])
