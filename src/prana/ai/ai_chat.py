"""Prana's answers, written by the AI model from the patient's facts.

Only the safety gate is fixed code: emergencies, medicine/dose questions and diagnosis requests get the fixed careful replies
(prana.ai.chat.triage). Everything else is the model's answer, built from the same facts as the rest of the portal and checked
before it is shown: every number must come from the facts and no banned phrase may appear.
"""
from __future__ import annotations

import logging

from prana.ai import llm
from prana.ai import guardrails
from prana.ai.facts import allowed_numbers, build_facts, facts_json, numbers_ok
from prana.ai.narrative import parse

log = logging.getLogger("prana.chat")
PAGES = {"Home": "#/", "Trends": "#/records/trends", "Labs": "#/records/labs", "Medicines": "#/records/medicines", "Outlook": "#/insights/outlook", "Statistical findings": "#/clinical/statistics", "History and notes": "#/records/history"}
MAX_TURNS = 4

SYSTEM = """You are Prana, the assistant inside a patient's health-record portal. Answer the patient's question using ONLY the FACTS JSON about this patient.
A separate program has already done every calculation.

RULES
- Quote only numbers, dates and names that appear in the facts, exactly as given. Never calculate or estimate a new number.
- You can explain what the record shows, give the risk class for heart, blood sugar and blood pressure (from risk_areas) with the reasons and missing parameters, never a percentage, say where trends are heading when the facts give a projection or direction,
  list medicines on record, say what is missing, and suggest questions for the care team.
- Never diagnose ("you have ..."). Never tell the patient to start, stop, change or skip a medicine or dose; say to ask the pharmacist or prescriber.
- Risk classes describe how closely the patient's measurements resemble those of people with the condition in the data the model learned from. They are not diagnoses, not forecasts and never a percentage.
- If the facts do not contain the answer, say so plainly and say what the record does have. Never guess.
- Short, warm, plain language. Use **bold** for key labels and "- " bullets for lists when helpful. No emojis.
- You may point to a page from this list: Home, Trends and labs, Analytics and outlook, Clinical view, How it works, Account, Upload documents.

Return ONLY one JSON object: {"answer": "your answer", "follow_ups": ["up to 3 short next questions"], "pages": ["page names you pointed to"]}"""


def answer(message: str, payload: dict, state: dict | None = None, why: list | None = None) -> dict | None:
    """A checked AI answer in the portal's chat format, or None when the model is off, fails, or breaks a check."""
    if not llm.enabled():
        return None
    facts = build_facts(payload)
    turns = [t for t in (state or {}).get("turns", []) if isinstance(t, dict)][-MAX_TURNS:]
    history = "\n".join(f"Patient: {str(t.get('q', ''))[:300]}\nPrana: {str(t.get('a', ''))[:600]}" for t in turns)
    user = f"FACTS:\n{facts_json(facts)}\n\n" + (f"CONVERSATION SO FAR:\n{history}\n\n" if history else "") + f"PATIENT'S QUESTION:\n{message[:500]}"
    try:
        text = llm.generate(SYSTEM, user, 3000, 60)
    except Exception as e:  # noqa: BLE001
        log.warning("AI answer failed (%s %s)", type(e).__name__, getattr(e, "code", ""))
        return None
    d = parse(text)
    if not d or not isinstance(d.get("answer"), str) or not d["answer"].strip():
        return None
    allowed = allowed_numbers(facts)
    if numbers_ok(d["answer"], allowed) or guardrails.first_violation(d["answer"], None, check_numbers=False):
        log.warning("AI answer rejected by the safety checks")
        if why is not None:
            why.append("withheld")          # the model answered and a rail stopped it: not the same as a model that was busy
        return None
    paras = [p.strip() for p in d["answer"].split("\n\n") if p.strip()]
    follow = [str(f)[:90] for f in (d.get("follow_ups") or [])[:3] if isinstance(f, str) and not numbers_ok(f, allowed)]
    pages = [{"label": n, "link": PAGES[n]} for n in (d.get("pages") or []) if isinstance(n, str) and n in PAGES][:3]
    return {"intent": "ai", "answer": paras, "sources": pages, "suggestions": follow, "ai": True,
            "state": {"turns": (turns + [{"q": message[:300], "a": d["answer"][:600]}])[-MAX_TURNS:]}}
