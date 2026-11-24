"""Masking of personal details, and the check that a document belongs to a person of the right sex.

Masking: the text we keep from an uploaded document (the text shown on the review page and the line each value was read from) has names, birth dates, addresses,
phone numbers, emails and IDs replaced with "[masked]" or "[name]". The values themselves (glucose, blood pressure, age, sex...) are kept: they are what the portal needs.
The uploaded original file is a different thing: it is kept sealed for the owner only (see docstore), so masking applies to what we extract and store as text.

Sex check: if the person's profile says Female or Male, a document that clearly states the other sex is refused with a message asking for the right file.
A document that does not state a sex is accepted, because we cannot tell. A profile of "Other" or "Prefer not to say" is not checked.
"""
from __future__ import annotations

import re

MASK = "[masked]"
NAME = "[name]"

_LABELS = (r"patient(?:['’]s)?[ \t]*name|full[ \t]*name|patient[ \t]*id|patient[ \t]*number|name|patient|dob|date[ \t]+of[ \t]+birth|birth[ \t]*date|born|"
           r"home[ \t]+address|mailing[ \t]+address|address|street|city|postal[ \t]*code|post[ \t]*code|zip(?:[ \t]*code)?|phone(?:[ \t]*(?:no|number))?|telephone|tel|mobile|cell|fax|"
           r"e-?mail|mrn|medical[ \t]+record(?:[ \t]*(?:no|number))?|health[ \t]*card(?:[ \t]*(?:no|number))?|ohip|ssn|social[ \t]+security(?:[ \t]*(?:no|number))?|"
           r"insurance(?:[ \t]*(?:no|number|id))?|policy(?:[ \t]*(?:no|number))?|member[ \t]*id|account[ \t]*(?:no|number)|"
           r"doctor|physician|referring(?:[ \t]+(?:doctor|physician))?|ordered[ \t]+by|provider|emergency[ \t]+contact|next[ \t]+of[ \t]+kin|guardian|spouse|id")
# "Label: value", "Label - value", "Label # value": everything after the label up to the end of the line (or the next table cell) is the identifying value
_INLINE = re.compile(rf"(?i)\b({_LABELS})(?:[ \t]*:[ \t]*|[ \t]+[-–][ \t]+|[ \t]*#[ \t]*)([^\n|]*)")
# a table row or a CSV line that starts with the label: "Patient Name | Jane Doe", "DOB, 1980-02-03"
_ROW = re.compile(rf"(?im)^([ \t]*(?:{_LABELS}))([ \t]*[|,;\t][ \t]*)([^|\n,;\t]+)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\d.])(?:\+?\d{1,2}[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_LONG = re.compile(r"(?<![\d.,])\d{7,}(?![\d.,])")
_POSTAL = re.compile(r"\b[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d\b")
_TITLED = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?[ \t]+[A-Z][a-zA-Z'’-]+(?:[ \t]+[A-Z][a-zA-Z'’-]+){0,2}")
_SKIP_NAME_TOKENS = {"new", "patient", "the", "and", "guest", "user", "test", "sample", "record"}


def _name_tokens(names) -> list[str]:
    toks = []
    for n in names or ():
        for t in re.split(r"[\s,]+", str(n or "")):
            t = t.strip(".-'’")
            if len(t) >= 3 and t.lower() not in _SKIP_NAME_TOKENS and t not in toks:
                toks.append(t)
    return toks


def mask_text(text: str, names=()) -> str:
    """The same text with identifying details replaced. Line by line, so the line a value came from can be masked the same way and still be found."""
    if not text:
        return text
    out = _INLINE.sub(lambda m: f"{m[0][:m.start(2) - m.start(0)]}{MASK}" if m[2].strip() else m[0], text)
    out = _ROW.sub(lambda m: f"{m[1]}{m[2]}{MASK}", out)
    out = _EMAIL.sub(MASK, out)
    out = _SSN.sub(MASK, out)
    out = _PHONE.sub(MASK, out)
    out = _POSTAL.sub(MASK, out)
    out = _LONG.sub(MASK, out)
    out = _TITLED.sub(NAME, out)
    toks = _name_tokens(names)
    if toks:
        out = re.sub(r"(?i)\b(?:" + "|".join(re.escape(t) for t in toks) + r")\b", NAME, out)
    return out


def mask_observations(observations: list[dict], names=()) -> None:
    """The line each value was read from may carry a name or an ID too. Changes the list in place."""
    for o in observations:
        if o.get("source_text"):
            o["source_text"] = mask_text(str(o["source_text"]), names)


# ---------------------------------------------------------------------------------------------- the sex check
_SEX_LINE = re.compile(r"(?i)\b(?:sex|gender)\b[^A-Za-z\n]{0,8}(male|female|man|woman|M|F)\b")
_TITLE = re.compile(r"\b(Mr|Mrs|Ms|Miss)\.?[ \t]+[A-Z]")
_NAME_LINE = re.compile(r"(?i)\b(?:patient|name)\b")


def _word(w: str) -> str:
    return "Male" if w.lower() in ("male", "man", "m") else "Female"


def document_sex(text: str, observations: list[dict] | None = None) -> str | None:
    """"Male", "Female" or None when the document does not say (or says both: then we cannot tell)."""
    found = set()
    for o in observations or ():
        if o.get("param") == "sex_male":
            found.add("Male" if float(o["value"]) >= 0.5 else "Female")
    for ln in (text or "").splitlines():
        for m in _SEX_LINE.finditer(ln):
            found.add(_word(m[1]))
        t = _TITLE.search(ln)
        if t and _NAME_LINE.search(ln):                      # "Patient: Mrs. Okafor": a title on the line that names the patient
            found.add("Male" if t[1] == "Mr" else "Female")
    return found.pop() if len(found) == 1 else None


def sex_mismatch(expected: str | None, text: str, observations: list[dict] | None = None) -> str | None:
    """A sentence for the person when the document is for the other sex, else None."""
    if expected not in ("Male", "Female"):
        return None
    got = document_sex(text, observations)
    if got is None or got == expected:
        return None
    return (f"This document is for a {got.lower()} patient, but your profile says {expected.lower()}. It was not added. "
            f"Please upload the file that belongs to you (if your profile is wrong, correct your sex on the Account page first).")
