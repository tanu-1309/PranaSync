"""The reviewable form of a document: what was read from it, what each value can be changed to, and how a correction is checked and recorded.

Only the values read from the document can be changed (and set aside if they are wrong). The text, the file's details and the times are never editable.
"""
from __future__ import annotations

from datetime import date, timezone

from prana.data import docstore
from prana.risk.model import _value_text
from prana.risk.params import PARAMS, label, plausible

CHOICES = {
    "sex_male": [(0, "Female"), (1, "Male")], "smoking": [(0, "Never"), (1, "Former"), (2, "Current")],
    "fh_cardio": [(0, "No"), (1, "Yes")], "fh_htn": [(0, "No"), (1, "Yes")], "fh_diabetes": [(0, "No"), (1, "Yes")],
}


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() if hasattr(d, "isoformat") else str(d)


def entry(o: dict) -> dict:
    p = o["param"]
    lab, unit, _g, lo, hi = PARAMS[p]
    v = float(o["value"])
    return {"param": p, "label": lab, "unit": unit if p not in CHOICES else "", "value": v, "original_value": v, "text": _value_text(p, v),
            "kind": "choice" if p in CHOICES else "number", "choices": [{"value": a, "label": b} for a, b in CHOICES.get(p, [])], "min": lo, "max": hi,
            "source_text": (o.get("source_text") or "")[:200], "observed_on": _iso(o.get("observed_on")), "edited": False, "ignored": False,
            "read_by": "AI" if o.get("by_ai") else "image" if o.get("by_ocr") else "patterns"}


def new_document(patient_id: str, doc_id: str, filename: str, size: int, sha256: str, ext: str, kind: str, observations: list[dict], notes: list[str], text: str) -> dict:
    t = docstore.now()
    return {"doc_id": doc_id, "patient_id": patient_id, "version": 1, "status": "needs_review",
            "source": {"filename": filename, "size_bytes": size, "type": ext.lstrip("."), "sha256": sha256, "kind": kind},
            "uploaded_at": t, "extracted_at": t, "reviewed_at": None, "extracted_text": text, "notes": notes,
            "values": [entry(o) for o in observations], "edit_history": [],
            "extraction": {"method": ("OCR (on this computer) + " if any(o.get("by_ocr") for o in observations) else "") + ("patterns + AI second reader" if any(o.get("by_ai") for o in observations) else "patterns"), "ai_values": [o["param"] for o in observations if o.get("by_ai")]}}


def rebuild_legacy(patient_id: str, main_doc: dict, obs: list[dict], text: str) -> dict:
    """A document uploaded before the document store existed: rebuilt from the main database (and the saved file, when it can be read again)."""
    up = main_doc["uploaded_at"]
    t = (up.replace(tzinfo=timezone.utc) if getattr(up, "tzinfo", None) is None else up).isoformat(timespec="seconds") if up else docstore.now()
    return {"doc_id": main_doc["doc_id"], "patient_id": patient_id, "version": 1, "status": "needs_review",
            "source": {"filename": main_doc["filename"], "size_bytes": main_doc["size"], "type": main_doc["filename"].rsplit(".", 1)[-1].lower(), "sha256": main_doc["sha256"], "kind": main_doc["kind"]},
            "uploaded_at": t, "extracted_at": t, "reviewed_at": None, "extracted_text": text or "", "notes": ["Uploaded before document review was available."] if not text else [],
            "values": [entry(o) for o in obs], "edit_history": []}


def active_observations(doc: dict) -> list[dict]:
    """The values that count: everything not set aside, in the form the main database stores."""
    out = []
    for v in doc["values"]:
        if v["ignored"]:
            continue
        on = v.get("observed_on")
        out.append({"param": v["param"], "value": float(v["value"]), "unit": PARAMS[v["param"]][1], "source_text": v["source_text"],
                    "observed_on": date.fromisoformat(on[:10]) if on else date.today()})
    return out


def apply_edits(doc: dict, edits: dict) -> list[str]:
    """Change values in `doc` in place. `edits` is {param: {"value": number or None, "ignore": bool}}. Returns the problems found; when there are any, `doc` is left unchanged."""
    by = {v["param"]: v for v in doc["values"]}
    problems, changes = [], []
    for p, e in edits.items():
        v = by.get(p)
        if v is None:
            problems.append(f"{p}: this value was not read from the document, so it cannot be changed.")
            continue
        ignore = bool(e.get("ignore", False))
        raw = e.get("value", v["value"])
        try:
            num = float(raw) if raw not in (None, "") else v["value"]
        except (TypeError, ValueError):
            problems.append(f"{label(p)}: please enter a number.")
            continue
        if num != num or num in (float("inf"), float("-inf")):
            problems.append(f"{label(p)}: please enter a number.")
            continue
        if p in CHOICES:
            if num not in [a for a, _ in CHOICES[p]]:
                problems.append(f"{label(p)}: please choose one of the listed options.")
                continue
        elif not plausible(p, num):
            lo, hi = PARAMS[p][3], PARAMS[p][4]
            problems.append(f"{label(p)}: {num:g} is outside what a real reading can be ({lo:g} to {hi:g}).")
            continue
        changes.append((v, num, ignore))
    if problems:
        return problems
    t = docstore.now()
    for v, num, ignore in changes:
        if num != v["value"]:
            doc["edit_history"].append({"at": t, "param": v["param"], "label": v["label"], "from": v["text"], "to": _value_text(v["param"], num)})
            v["value"], v["text"] = num, _value_text(v["param"], num)
        v["edited"] = v["value"] != v["original_value"]
        if ignore != v["ignored"]:
            doc["edit_history"].append({"at": t, "param": v["param"], "label": v["label"], "from": "used" if v["ignored"] else "set aside", "to": "set aside" if ignore else "used"})
            v["ignored"] = ignore
    doc["status"], doc["reviewed_at"] = "confirmed", t
    return []
