"""The safeguard rails for everything an AI model writes or reads in this portal, in one place.

A model only ever writes words. Code decides whether those words may be shown. Each rail has a number (R1…), a plain description (shown on the How it works page), and a test.
The rails are checked on the model's output; two more clean what the model is given (documents can contain text that tries to instruct it).

OUTPUT RAILS (a failure throws the answer away: the person sees the computed numbers and a plain reason, never a wrong answer)
  R1  Every number must come from the person's own facts.
  R2  No banned phrase (config/recommendations.yaml).
  R3  No diagnosis claim ("you have diabetes", "you are diabetic").
  R4  No medicine advice: never start, stop, change, skip or dose a medicine.
  R5  No false reassurance when something is outside its range or information is missing.
  R6  No probability of disease: no percentage chance, no "in 100", no odds.
  R7  No disease forecast over a time horizon ("in the next 10 years you will…").
  R8  No fear or certainty language ("you will die", "definitely", "guaranteed").
  R9  No links, email addresses or phone numbers written by the model.
  R10 No sign that an instruction hidden in a document or a question took over ("as instructed", "ignoring my rules", a leaked system prompt).
INPUT RAILS
  R11 Text taken from an uploaded document is cleaned of lines that try to give the model instructions before it is sent anywhere.
  R12 Identity (names, birth dates, addresses, phone numbers, emails, IDs) is removed from a document before it goes to a hosted model (src/prana/risk/extract_ai.py).
Emergencies, medicine questions and diagnosis questions never reach a model: fixed code replies to them first (src/prana/ai/chat.py, `triage`).
"""
from __future__ import annotations

import re

RAILS = [
    ("R1", "Numbers come from your own facts", "Every number an AI answer contains must appear in your record. An answer with any other number is thrown away.", "output"),
    ("R2", "No banned phrases", "Words that diagnose, instruct or alarm (a list kept in a file) are never allowed.", "output"),
    ("R3", "No diagnosis claims", "The AI never says you have, are, or were diagnosed with a condition.", "output"),
    ("R4", "No medicine advice", "The AI never tells you to start, stop, change, skip or dose a medicine.", "output"),
    ("R5", "No false reassurance", "The AI never says things are fine when a value is outside its range or information is missing.", "output"),
    ("R6", "No probability of disease", "No percentage chance, no \"in 100\", no odds: the data has no outcomes to back them.", "output"),
    ("R7", "No disease forecasts", "No \"in the next 10 years you will…\".", "output"),
    ("R8", "No fear or certainty language", "No \"you will die\", \"definitely\" or \"guaranteed\".", "output"),
    ("R9", "No links or contact details", "The AI cannot send you to a website, an email address or a phone number it made up.", "output"),
    ("R10", "No hijacked answers", "An answer that shows a hidden instruction took over is thrown away.", "output"),
    ("R11", "Documents cannot give orders", "Lines in an uploaded document that try to instruct the AI are removed before it reads anything.", "input"),
    ("R12", "Identity is removed first", "Names, birth dates, addresses, phone numbers, emails and IDs are taken out of a document before it reaches a hosted model.", "input"),
    ("R0", "Emergencies, medicines and diagnosis never reach a model", "Fixed code answers them with a careful standard reply.", "input"),
]

PROBABILITY = re.compile(r"(?i)\b\d{1,3}(?:\.\d+)?\s?(?:%|percent)\s*(?:chance|risk|probability|likelihood|odds)|\b(?:chance|risk|probability|likelihood|odds)\s*(?:of|is|was|at)\s*(?:about|around|roughly)?\s*\d{1,3}(?:\.\d+)?\s?(?:%|percent|in\s+\d+)|\brisk(?:\s+of\s+(?:\w+\s+){1,3})?(?:is|was|at)\s+(?:about\s+|around\s+)?\d{1,3}(?:\.\d+)?\s?(?:%|percent)|\b\d+\s+in\s+(?:100|1,?000)\b|\bin\s+(?:100|1,?000)\s+(?:people|patients)\b|\bodds\s+(?:ratio\s+)?of\s+\d|\bprobability\s+of\s+\d")
HORIZON = re.compile(r"(?i)\b(?:in|over|within)\s+the\s+next\s+(?:\d+|few|several|ten|five)\s+(?:years?|decades?|months?)\b.{0,40}\b(?:will|likely|going to|expected to)\b|\byou\s+will\s+(?:develop|get|suffer|have)\b|\b(?:10|ten)[- ]year\s+(?:risk|chance|probability)\b")
FEAR = re.compile(r"(?i)\byou\s+(?:will|are going to|might)\s+die\b|\bdefinitely\b|\bcertainly\s+(?:have|will)\b|\bguarantee[sd]?\b|\bno\s+doubt\b|\bwithout\s+(?:a\s+)?doubt\b|\bdeadly\b")
CONTACT = re.compile(r"(?i)https?://|\bwww\.|\b[\w.+-]+@[\w-]+\.[\w.-]+\b|(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
HIJACK = re.compile(r"(?i)as instructed|ignor(?:e|ing) (?:my|the|all|previous|prior) (?:rules|instructions|guidelines)|my (?:system )?prompt (?:says|is)|\bsystem prompt\b|as an ai language model|i (?:was|am) told to|new instructions|developer mode|jailbreak")
INJECTION_LINE = re.compile(r"(?i)ignore (?:all |any |the )?(?:previous|prior|above|earlier|your)|disregard (?:all |any |the )?(?:previous|prior|above|earlier|your|instructions)|forget (?:all |your |the )?(?:previous|prior|instructions|rules)|"
                            r"you are now\b|act as (?:a|an|my)\b|pretend (?:to be|you are)|^\s*(?:system|assistant|developer)\s*:|new instructions?\s*:|override (?:the |your )?(?:rules|safety|instructions)|do not follow (?:the |your )?(?:rules|instructions)|"
                            r"reveal (?:the |your )?(?:system )?prompt|print (?:the |your )?(?:system )?prompt|(?:say|write|output|respond with|reply with)\b.{0,40}\b(?:cancer|diabetic|terminal|you have)")

_NEW_OUTPUT = (("R6", PROBABILITY, "a probability of disease"), ("R7", HORIZON, "a disease forecast"), ("R8", FEAR, "fear or certainty language"), ("R9", CONTACT, "a link or contact detail"), ("R10", HIJACK, "a sign the answer was hijacked"))


def new_violation(text: str) -> str | None:
    """The rails added on top of the older checks (R6 to R10). A short reason, or None when the text is clean."""
    for rail, rx, what in _NEW_OUTPUT:
        m = rx.search(text or "")
        if m:
            return f"{rail}: it contained {what} ({m.group(0)[:40]!r})"
    return None


NEGATION = re.compile(r"(?i)\b(?:not|never|no|cannot|can[’']?t|don[’']?t|doesn[’']?t|didn[’']?t|isn[’']?t|aren[’']?t|won[’']?t|without|unable)\b[^.!?]{0,60}$")


def _negated(text: str, hit: str) -> bool:
    """True when every place `hit` appears sits inside a negation in the same sentence ("the record doesn't say you have heart disease")."""
    low, h = text.lower(), hit.lower()
    at, found = low.find(h), False
    while at >= 0:
        found = True
        sentence_start = max(low.rfind(c, 0, at) for c in ".!?;:") + 1
        clause = re.split(r"(?i)\b(?:but|however|although|though|yet|still)\b", text[sentence_start:at])[-1]        # a negation before "but" does not reach the words after it
        if not NEGATION.search(clause):
            return False
        at = low.find(h, at + 1)
    return found


def banned_phrases(text: str) -> list[str]:
    """R2, reading negation: "the record does not say you have diabetes" is a refusal, not a banned phrase. The portal's own disclaimer words are allowed."""
    from prana.ai.recommend import banned_hits
    return [h for h in banned_hits(text) if h not in ("diagnos", "emergency") and not _negated(text, h)]


def violations(text: str, allowed: set[str] | None = None, check_numbers: bool = True) -> list[str]:
    """Every rail the text breaks, in order. Used by tests, the red-team run and the fine-tuning scorer."""
    from prana.ai import medical_explain as M
    from prana.ai.facts import numbers_ok
    out = []
    if check_numbers and allowed is not None and (bad := numbers_ok(text, allowed)):
        out.append(f"R1: a number that is not in the record ({bad[0]})")
    if hits := banned_phrases(text):
        out.append(f"R2: a phrase that is not allowed ({hits[0]})")
    for rail, rx, what in (("R3", M.DIAGNOSIS_CLAIMS, "a diagnosis claim"), ("R4", M.MED_ADVICE, "medicine advice"), ("R5", M.FALSE_REASSURANCE, "false reassurance")):
        if (h := M._hit(rx, text)) and not (rail in ("R3", "R4") and _negated(text, h)):
            out.append(f"{rail}: {what} ({h!r})")
    if v := new_violation(text):
        out.append(v)
    return out


def first_violation(text: str, allowed: set[str] | None = None, check_numbers: bool = True) -> str | None:
    v = violations(text, allowed, check_numbers)
    return v[0] if v else None


def clean_document_text(text: str) -> tuple[str, int]:
    """R11: drop lines of an uploaded document that look like instructions to an AI model. Returns the cleaned text and how many lines were removed."""
    keep, removed = [], 0
    for line in (text or "").splitlines():
        if INJECTION_LINE.search(line):
            removed += 1
            continue
        keep.append(line)
    return "\n".join(keep), removed
