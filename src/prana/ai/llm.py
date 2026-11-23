"""Optional language model for the chatbot (owner: Tanusree). OFF unless PRANA_LLM=1 and a provider is configured.

The model never decides anything and never writes a medical number. It has two small jobs:
  route()   pick the closest of our fixed questions when the rules did not understand the wording (only the typed question is sent)
  polish()  say an answer the rules already built in simpler words (the answer text, with the patient's numbers, is sent)
Every reworded answer is checked and the original is used instead if any check fails:
  - every number in the original must still appear (nothing dropped or changed), and no new number may appear
  - no banned phrase (diagnosis claims, medicine instructions)
  - not much longer than the original
Emergency, medicine and diagnosis replies are never sent to the model.

Providers (set in .env or the environment; see docs/LLM_SETUP.md):
  any OpenAI-compatible service (Ollama on your own computer, Groq, OpenRouter, Google Gemini's compatible endpoint, ...):
      PRANA_LLM=1  PRANA_LLM_URL=<base url>  PRANA_LLM_MODEL=<model name>  PRANA_LLM_KEY=<key, not needed for Ollama>
  Anthropic:
      PRANA_LLM=1  ANTHROPIC_API_KEY=<key>  (optional PRANA_LLM_MODEL)
  PRANA_LLM_TIMEOUT=<seconds> (default 25) for slow models on your own computer.
  PRANA_LLM_REWORD=1 turns rewording on. It is OFF by default: only route() runs, so no health data leaves the computer.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import urllib.error
import urllib.request

from prana.ai.recommend import banned_hits
from prana.config import setting

log = logging.getLogger("prana.llm")
ANTHROPIC_MODEL = "claude-sonnet-5-5"   # a good balance of quality and speed for wording; set PRANA_LLM_MODEL to claude-fable-5-1 for the most capable, or claude-haiku-5-5 for the fastest
NUM = re.compile(r"\d+(?:\.\d+)?")
THINK = re.compile(r"<think>.*?</think>", re.S)
SYSTEM = ("You are Prana, a warm, calm health-record assistant. Rewrite the answer below so it sounds natural and friendly, in short plain sentences a patient can follow. "
          "Rules you must follow exactly: keep every number, unit, date and measure name exactly as given; keep every fact, and do not add any fact, advice, diagnosis, "
          "prediction or number; never tell the patient to start, stop or change a medicine; keep every bullet as a bullet and every **bold** label as bold; "
          "keep a first line that starts with an underscore (it says how the question was read) unchanged; keep any reminder that this is not a diagnosis. "
          "Vary your wording naturally; do not start with a greeting or end with an offer to help; no emojis. Output only the rewritten answer.")
# Answers that are never reworded: safety replies must stay word for word, and the short fixed replies gain nothing.
NEVER_REWORD = ("safety_", "help", "fallback", "thanks")
ROUTE_SYSTEM = ("You are a router for a patient health portal. Pick the ONE numbered question that asks about the same thing as the patient's message. "
                "Use the words in [brackets] as hints. Reply with ONLY the number. Reply 0 only if the message is not about the patient's own health record (small talk, weather, jokes).\n"
                "Examples:\nMessage: how is my blood sugar doing -> 3\nMessage: any problems with my heart -> 2\nMessage: what pills do I take -> 10\nMessage: tell me a joke -> 0")


def provider() -> str | None:
    """'openai' (any OpenAI-compatible service), 'anthropic', or None when the model is off or not fully set up."""
    if setting("PRANA_LLM") != "1":
        return None
    if setting("PRANA_LLM_URL"):
        return "openai" if setting("PRANA_LLM_MODEL") else None
    return "anthropic" if setting("ANTHROPIC_API_KEY") else None


def enabled() -> bool:
    return provider() is not None


def status() -> str:
    """For the health check: which provider and model are active. Never includes a key or an address."""
    p = provider()
    return "off" if p is None else f"{p}:{setting('PRANA_LLM_MODEL') or ANTHROPIC_MODEL}"


def _timeout(default: float) -> float:
    """Seconds to wait for the model. A model on your own computer can take a while to load the first time: raise PRANA_LLM_TIMEOUT if needed."""
    try:
        return float(setting("PRANA_LLM_TIMEOUT") or default)
    except ValueError:
        return default


def _complete(system: str, user: str, max_tokens: int, timeout: float) -> str:
    """One request to the configured model; returns its text. Raises on any failure (callers fall back to the rules)."""
    if provider() == "openai":
        body = {"model": setting("PRANA_LLM_MODEL"), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "max_tokens": max_tokens, "temperature": 0}
        if setting("PRANA_LLM_REASONING"):   # e.g. "low" or "minimal": some hosted models spend the token budget on hidden thinking and cut the answer short
            body["reasoning_effort"] = setting("PRANA_LLM_REASONING")
        headers = {"Content-Type": "application/json"}
        if setting("PRANA_LLM_KEY"):
            headers["Authorization"] = "Bearer " + setting("PRANA_LLM_KEY")
        req = urllib.request.Request(setting("PRANA_LLM_URL").rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers=headers, method="POST")
        for attempt in range(RETRIES + 1):   # hosted free tiers often answer "busy" for a moment: try again a couple of times before giving up
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310  (the address comes from the server's own settings, never from a patient)
                    text = json.loads(r.read())["choices"][0]["message"].get("content") or ""   # a model that is out of tokens returns no content: treated as a failure
                break
            except urllib.error.HTTPError as e:
                if e.code not in (500, 502, 503, 504) or attempt == RETRIES:   # 429 (rate limit) is not retried: retrying would only use up more of the quota
                    raise
                time.sleep(RETRY_PAUSE * (attempt + 1))
    else:
        import anthropic
        msg = anthropic.Anthropic(api_key=setting("ANTHROPIC_API_KEY"), timeout=timeout).messages.create(
            model=setting("PRANA_LLM_MODEL") or ANTHROPIC_MODEL, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return THINK.sub("", text).strip()


RETRIES, RETRY_PAUSE = 2, 1.0   # two retries, waiting 1 s then 2 s
CHATTER = re.compile(r"rewrit|here is|here's|here’s|as an ai|sure[,!]|certainly", re.I)


def _bullets(text: str) -> int:
    return sum(1 for line in text.split("\n") if line.lstrip().startswith(("- ", "• ")))


# Words that carry the meaning of a health answer. A rewording may not ADD one that the original did not use: "within the lab's range" where the original said
# "above typical" keeps every number but flips the meaning, and the number check alone cannot see that.
MEANING_WORDS = ("within", "above", "below", "outside", "normal", "healthy", "safe", "worry", "concern", "serious", "dangerous", "urgent", "improving", "worsening",
                 "rising", "falling", "steady", "good news", "fine", "no problem", "nothing to")


def acceptable(original: str, rewritten: str) -> bool:
    """A reworded answer is used only if it keeps every number, adds none, keeps the bullets, adds no meaning-changing word, has no banned phrase or chatter,
    and has not lost or padded the content."""
    a, b = NUM.findall(original), NUM.findall(rewritten)
    lo, lr = original.lower(), rewritten.lower()
    return (bool(rewritten.strip()) and sorted(set(a)) == sorted(set(b)) and _bullets(original) == _bullets(rewritten)
            and not [w for w in MEANING_WORDS if w in lr and w not in lo]
            and not [x for x in banned_hits(rewritten) if x != "diagnos"] and not CHATTER.search(rewritten)
            and 0.55 * len(original) <= len(rewritten) <= 1.4 * len(original) + 80)


_CACHE: dict[str, list[str]] = {}   # reworded answers kept in memory only, so repeated questions are instant; cleared when the server restarts
CACHE_MAX = 256


def generate(system: str, user: str, max_tokens: int = 12000, timeout: float | None = None) -> str:
    """Ask the configured model for text. Raises on any failure; the caller decides what the patient sees instead."""
    return _complete(system, user, max_tokens, timeout or _timeout(90))


def reword_enabled() -> bool:
    return enabled() and setting("PRANA_LLM_REWORD") == "1"


BLOCK_LINE = "==="   # the model is asked to keep the answer's blocks and to separate them with this line, so each block can be checked on its own


def polish(paragraphs: list[str], intent: str | None = None) -> list[str]:
    """The answer reworded by the model for a natural, varied tone, block by block. A block that fails a check keeps its original wording, so one bad block
    never spoils the rest. Returns the original paragraphs when rewording is off, the model fails, or no block passed."""
    if not reword_enabled() or (intent or "").startswith(NEVER_REWORD):   # opt-in: it sends the answer text (with the patient's numbers) to the model
        return paragraphs
    key = hashlib.sha1((status() + "\n".join(paragraphs)).encode()).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    many = len(paragraphs) > 1
    ask = SYSTEM + (f" The answer has {len(paragraphs)} blocks separated by a line containing only {BLOCK_LINE}. Return exactly {len(paragraphs)} blocks in the same order, "
                    f"separated by the same line, and keep each block's meaning inside its own block." if many else "")
    try:
        text = _complete(ask, f"\n{BLOCK_LINE}\n".join(paragraphs), 3000, _timeout(40))   # generous: some hosted models spend part of this on hidden thinking
    except Exception as e:  # noqa: BLE001  (any failure: keep the rule-built answer)
        log.warning("AI wording skipped: the model call failed (%s %s)", type(e).__name__, getattr(e, "code", ""))   # e.g. 429 = too many requests, 503 = provider busy
        return paragraphs
    parts = [t.strip() for t in re.split(r"(?m)^\s*" + re.escape(BLOCK_LINE) + r"\s*$", text)] if many else [text.strip()]
    if len(parts) != len(paragraphs):
        log.warning("AI wording skipped: the model returned %d blocks, expected %d", len(parts), len(paragraphs))
        return paragraphs
    out = [new if acceptable(old, new) else old for old, new in zip(paragraphs, parts)]
    log.info("AI wording: %d of %d blocks passed every check", sum(x != y for x, y in zip(out, paragraphs)), len(paragraphs))
    if out == paragraphs:   # nothing passed: not remembered, so the next ask tries again
        return paragraphs
    if len(_CACHE) >= CACHE_MAX:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = out
    return out


def route(message: str, options: list[str], hints: dict[str, str] | None = None) -> str | None:
    """The fixed question closest to the patient's wording, or None. The model only chooses from our list; it never answers."""
    if not enabled():
        return None
    menu = "\n".join(f"{i}. {q}" + (f"  [{hints[q]}]" if hints and q in hints else "") for i, q in enumerate(options, 1))
    try:
        pick = _complete(ROUTE_SYSTEM, f"{menu}\n\nMessage: {message[:300]} ->", 8, _timeout(25))
    except Exception:  # noqa: BLE001
        return None
    m = re.fullmatch(r"\s*(?:question\s*)?(\d{1,2})\.?\s*", pick, re.I)
    return options[int(m.group(1)) - 1] if m and 1 <= int(m.group(1)) <= len(options) else None
