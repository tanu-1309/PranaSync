"""All the written text in the portal (headline, overview, findings, explanations, suggestions, risk and trend narratives) is written by an AI model.

Code supplies only facts (src/prana/ai/facts.py). The AI returns one JSON document. Before anything is shown it is checked:
every number must come from the facts, no diagnosis or medicine instruction may appear, and the structure must be complete. If the model is off, busy,
out of quota or fails a check, the portal says so and shows the statistical findings, which need no AI. There are no rule templates to fall back on.
The result is stored per patient and reused until the facts change, so the model is called once per record, not once per page view.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import defaultdict

from prana.ai import llm
from prana.ai import guardrails
from prana.ai.facts import allowed_numbers, build_facts, facts_json, numbers_ok
from prana.ai.recommend import banned_hits
from prana.data import db

log = logging.getLogger("prana.narrative")
VERSION = "3"   # change this when the prompt changes, so stored text is rewritten
COOLDOWN = 60   # seconds to wait after a failure before calling the model again (protects a free quota)

SYSTEM = """You write the text of a patient's health-record portal. You are Prana, a calm, warm assistant. You are given FACTS about one patient as JSON.
Everything you write must come from those facts. A separate program has already done all calculations.

HARD RULES
- Quote only numbers, dates and measure names that appear in the facts, exactly as given. Never calculate a new number, never estimate, never round differently.
- Never diagnose. Do not write "you have <condition>". Describe what the data shows and what is worth raising with the care team.
- Never tell the patient to start, stop, change or skip a medicine, or to change a dose.
- Risk comes ONLY from risk_areas in the facts: a class (lower, moderate or higher) per area, the main reasons and the missing parameters. Never give a percentage, a chance, or a time horizon such as 10 years: there is no backing for one. A class is not a diagnosis or a forecast. Say what is missing when it matters.
- If a risk area says not enough information, say that, and name the missing parameters.
- Be honest about what is steady, what is outside its usual range, and what is missing. Be calm and clear, never alarming, never falsely reassuring.
- Plain language a teenager could follow. Short sentences. No jargon in the patient text. No emojis. Vary your wording; do not sound like a template.
- WHERE THINGS GO. Home is a short summary of only the most important information. Put detail on the page it belongs to and do not repeat it on Home:
  Home = "headline", "overview" (at most 2 short sentences), "cards", and "top" (at most 3 items, only what matters most).
  Trends page = "findings". Labs page = "levels". Outlook page = "outlook", "risk", "watch", "suggestions" and "questions_for_doctor".
- Use only these links when you mention a page: Home, Trends, Labs, Medicines, Outlook, Statistical findings.

OUTPUT: return ONLY one JSON object, no markdown fences, with exactly these keys:
{
 "headline": "one sentence, at most 14 words, that sums up where the patient stands",
 "overview": "at most 2 short plain sentences for the patient: only the single most important point",
 "top": [ {"title": "short", "text": "one sentence"} ],   (1 to 3 items: only the most important things on Home, most important first)
 "clinician_summary": "4 to 6 sentences in clinical language for a clinician, citing the key values",
 "cards": [ {"title": "How you're doing", "big": "2 to 4 words", "text": "one sentence"},
            {"title": "Heart health", "big": "short, e.g. the in-100 figure or Not scored", "text": "one sentence"},
            {"title": "Diabetes risk", "big": "short", "text": "one sentence"},
            {"title": "Your next step", "big": "2 to 4 words", "text": "one sentence"} ],
 "findings": [ {"area": "name of a health area from the facts", "title": "short title", "text": "2 to 4 sentences: what changed, since when, and why it may matter"} ],
 "levels": "2 to 3 sentences on which measures sit outside their usual range and which are fine",
 "outlook": "2 to 3 sentences on where the trends are heading, only if the facts give a projection or a direction",
 "risk": {"heart": "2 to 3 sentences", "diabetes": "2 to 3 sentences"},
 "watch": { "<measure name exactly as in trends>": "1 to 2 sentences about that measure" },
 "suggestions": [ {"group": "raise or watch or data or habits", "title": "short", "why": "1 to 2 sentences from the facts", "ask": "one question the patient can ask the care team"} ],
 "questions_for_doctor": ["3 to 6 short questions"]
}
Write one item in "findings" for each health area that has something to say, one entry in "watch" for each item in "trends", and 3 to 8 suggestions."""

REQUIRED = {"headline": str, "overview": str, "top": list, "clinician_summary": str, "cards": list, "findings": list, "levels": str, "outlook": str, "risk": dict, "watch": dict,
            "suggestions": list, "questions_for_doctor": list}
_LOCKS: dict[str, threading.Lock] = defaultdict(threading.Lock)
_FAILED_UNTIL: dict[str, float] = {}


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def parse(text: str) -> dict | None:
    """The JSON object in the model's reply, or None."""
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        d = json.loads(t[a:b + 1])
    except ValueError:
        try:
            d, _ = json.JSONDecoder().raw_decode(t[a:])   # a small model sometimes adds a stray closing brace after a complete object: keep the complete object
        except ValueError:
            return None
    return d if isinstance(d, dict) else None


def validate(d: dict, facts: dict) -> str | None:
    """None when the text is acceptable, otherwise a short reason."""
    for k, typ in REQUIRED.items():
        if not isinstance(d.get(k), typ) or not d.get(k):
            return f"missing or malformed '{k}'"
    if len(d["cards"]) < 4 or not all(isinstance(c, dict) and {"title", "text"} <= c.keys() for c in d["cards"]):
        return "the four summary cards are incomplete"
    if not all(isinstance(s, dict) and {"title", "why"} <= s.keys() for s in d["suggestions"]):
        return "a suggestion is incomplete"
    if not all(isinstance(t, dict) and {"title", "text"} <= t.keys() for t in d["top"]) or len(d["top"]) > 3:
        return "the important points are incomplete"
    allowed = allowed_numbers(facts)
    for s in _strings(d):
        bad = numbers_ok(s, allowed)
        if bad:
            return f"a number that is not in the record ({bad[0]})"
        hits = [x for x in banned_hits(s) if x not in ("diagnos", "emergency")]
        if hits:
            return f"a phrase that is not allowed ({hits[0]})"
        if v := guardrails.new_violation(s):
            return v
    return None


def facts_hash(facts: dict) -> str:
    return hashlib.sha1((VERSION + facts_json(facts)).encode()).hexdigest()


def narrative_for(pid: str, payload: dict) -> dict:
    """The AI-written text for this patient: stored text if the facts are unchanged, otherwise a fresh generation. Never raises."""
    facts = build_facts(payload)
    h = facts_hash(facts)
    cached = db.get_narrative(pid, h)
    if cached:
        return {"available": True, **cached}
    if not llm.enabled():
        return {"available": False, "reason": "The AI model is not switched on, so no AI-written text is available. The statistical findings below are unaffected."}
    if time.monotonic() < _FAILED_UNTIL.get(pid, 0):
        return {"available": False, "reason": "The AI model could not be reached a moment ago. Please try again in a minute."}
    with _LOCKS[pid]:
        cached = db.get_narrative(pid, h)   # another request may have finished while this one waited
        if cached:
            return {"available": True, **cached}
        try:
            text = llm.generate(SYSTEM, "FACTS:\n" + facts_json(facts))
        except Exception as e:  # noqa: BLE001
            _FAILED_UNTIL[pid] = time.monotonic() + COOLDOWN
            code = getattr(e, "code", "")
            log.warning("AI text not generated: the model call failed (%s %s)", type(e).__name__, code)
            return {"available": False, "reason": f"The AI model could not be reached ({'rate limit reached' if code == 429 else 'busy or unavailable'}). Please try again in a minute."}
        d = parse(text)
        why = "the reply was not valid JSON" if d is None else validate(d, facts)
        if why:
            _FAILED_UNTIL[pid] = time.monotonic() + COOLDOWN
            log.warning("AI text rejected: %s", why)
            return {"available": False, "reason": f"The AI's text did not pass the safety checks ({why}), so it is not shown."}
        d["generated_at"] = time.strftime("%Y-%m-%d %H:%M")
        d["model"] = llm.status()
        db.save_narrative(pid, h, llm.status(), d)
    return {"available": True, **d}
