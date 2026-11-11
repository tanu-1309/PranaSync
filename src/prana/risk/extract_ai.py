"""An optional second reader for uploaded documents: the NVIDIA Nemotron model looks for values the pattern reader missed.

The pattern reader (extract.py) is exact and runs on this computer. It misses values written in unusual ways ("Our records show an A1c of 6.1%"). This second reader only ever ADDS
values the first one did not find, and only when it can prove each one:

  - the value must be printed on a line that really is in the document, and the number must be on that line (an invented number is dropped);
  - it must pass the same plausibility limits and unit conversions as every other value;
  - it is marked "read by AI" so the review page shows it and the person checks it.

Privacy: the document text is sent to the hosted model, so first the identity is taken out. Only lines that contain a digit are kept, lines that look like a name, birth date, address,
phone, email or ID are dropped, and long digit strings are masked. It is off unless PRANA_EXTRACT_AI=1 and the model is configured. See finetune/README.md and docs/ARCHITECTURE_UPLOAD.md.
"""
from __future__ import annotations

import logging
import re

from prana.ai import guardrails, llm
from prana.ai.narrative import parse
from prana.config import setting
from prana.risk.params import PARAMS, label, plausible

log = logging.getLogger("prana.extract_ai")
IDENTITY = re.compile(r"(?i)\b(name|patient|dob|date of birth|born|address|street|postal|zip|phone|tel|mobile|fax|email|e-mail|mrn|health card|ohip|ssn|sin|insurance|policy|id\s*[:#])\b|@|\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")
LONG_DIGITS = re.compile(r"\b\d{7,}\b")
MAX_CHARS = 6000
SYSTEM = ("You read one medical document and list the health values written in it. Return ONLY JSON: {\"values\": [{\"param\": name, \"value\": number, \"unit\": unit as printed, \"line\": the exact line of the document the value is on}]}. "
          "Use only the parameter names you are given. Copy the number and unit exactly as printed: do not convert, round or calculate. If a value is not written in the document, leave it out. Never guess.")


def enabled() -> bool:
    return setting("PRANA_EXTRACT_AI") == "1" and llm.enabled()


def redact(text: str) -> str:
    """The lines of the document that can hold a value, with anything identifying removed."""
    keep = []
    text, _removed = guardrails.clean_document_text(text)             # R11: a document cannot give the model orders
    for ln in text.splitlines():
        s = ln.strip()
        if not s or not re.search(r"\d", s) or IDENTITY.search(s):
            continue
        keep.append(LONG_DIGITS.sub("[number]", s)[:240])
    return "\n".join(keep)[:MAX_CHARS]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def second_pass(text: str, have: set[str], timeout: float = 25.0) -> tuple[list[dict], str | None]:
    """(values the model found that can be proven, a note for the person). Never raises: on any problem it returns ([], note)."""
    from prana.risk.extract import _convert        # imported here: extract.py imports this module
    missing = [k for k in PARAMS if k not in have and k not in ("age", "sex_male", "fh_cardio", "fh_htn", "fh_diabetes")]
    safe = redact(text)
    if not missing or not safe:
        return [], None
    ask = "ONLY these parameters: " + ", ".join(f"{k} ({label(k)})" for k in missing) + "\n\nDOCUMENT LINES:\n" + safe
    try:
        reply = llm.generate(SYSTEM, ask, max_tokens=2000, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        log.warning("second reader skipped: %s", type(e).__name__)
        return [], "The AI second reader was not available, so only the pattern reader was used."
    d = parse(reply)
    if not d or not isinstance(d.get("values"), list):
        return [], None
    lines = [_norm(x) for x in safe.splitlines()]
    out, seen = [], set(have)
    for it in d["values"]:
        try:
            p, raw, quote = str(it["param"]), float(it["value"]), _norm(str(it["line"]))
        except (KeyError, TypeError, ValueError):
            continue
        if p not in missing or p in seen or len(quote) < 4 or not any(quote in x for x in lines):
            continue                                                              # a parameter we did not ask for, a repeat, or evidence that is not in the document
        if not any(abs(float(n.replace(",", "")) - raw) < 1e-9 for n in re.findall(r"\d[\d,]*\.?\d*", quote)):
            continue                                                              # the number is not in the quoted evidence: an invented value
        v = _convert(p, raw, str(it.get("unit") or ""))
        if not plausible(p, v):
            continue
        seen.add(p)
        out.append({"param": p, "value": float(v), "unit": PARAMS[p][1], "source_text": quote[:160], "by_ai": True})
    note = f"The AI second reader found {len(out)} more value{'s' if len(out) != 1 else ''} the pattern reader missed. They are marked “read by AI”: please check them." if out else None
    return out, note
