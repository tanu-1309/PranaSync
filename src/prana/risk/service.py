"""Puts the pieces together for one person: their stored values (document by document), the model, and the page-ready result.

A person's picture is built from `observations`: every value read from every document they uploaded, each tied to its document. The newest
reading of each parameter wins. People from the training workbooks have their workbook values as the starting point; anything they upload later
replaces the matching value, so the same code serves both kinds of account.
"""
from __future__ import annotations

import csv
from datetime import date
from functools import lru_cache

from prana.config import DATA_DIR
from prana.data import db
from prana.risk import model
from prana.risk.params import EXTRA, GROUP_HELP, GROUPS, KEYS, label

TABLE = DATA_DIR / "risk" / "training_table.csv"


@lru_cache(maxsize=1)
def _training_rows() -> dict[str, dict[str, float]]:
    if not TABLE.exists():
        return {}
    out = {}
    with TABLE.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["patient_id"]] = {k: float(v) for k, v in r.items() if k in KEYS and v not in ("", None)}
    return out


def current_params(pid: str) -> tuple[dict[str, float], dict[str, str]]:
    """Latest value of each parameter, and which document it came from ('workbook' for the starting values)."""
    params = dict(_training_rows().get(pid, {}))
    source = {k: "workbook" for k in params}
    for o in db.read_observations(pid):
        params[o["param"]] = float(o["value"])
        source[o["param"]] = o["doc_id"]
    mine = db.get_profile(pid)                         # what the person typed on the Account page counts as their own statement
    if mine.get("age") not in (None, ""):
        params["age"], source["age"] = float(mine["age"]), "your profile"
    if mine.get("sex") in ("Male", "Female"):
        params["sex_male"], source["sex_male"] = (1.0 if mine["sex"] == "Male" else 0.0), "your profile"
    return params, source


def expected_sex(pid: str) -> str | None:
    """"Male" or "Female" when we know it (the person's own profile first, then the starting record or an earlier document), else None.
    A profile of Other or Prefer not to say means no sex check."""
    chosen = db.get_profile(pid).get("sex")
    if chosen in ("Male", "Female"):
        return chosen
    if chosen in ("Other", "Prefer not to say"):
        return None
    v = current_params(pid)[0].get("sex_male")
    return None if v is None else "Male" if v >= 0.5 else "Female"


def risk_for(pid: str) -> dict:
    params, source = current_params(pid)
    docs = {d["doc_id"]: d["filename"] for d in db.list_documents(pid)}
    result = model.public(model.predict(params))
    if not result.get("available"):
        return result
    for k in result["known"]:
        k["from"] = docs.get(source.get(k["key"], ""), "training workbook" if source.get(k["key"]) == "workbook" else source.get(k["key"], ""))
    result["documents"] = len(docs)
    result["extra_known"] = [{"key": k, "label": label(k), "text": model._value_text(k, v), "from": docs.get(source.get(k, ""), "")} for k, v in params.items() if k in EXTRA]    # read from uploads, not used by the three areas
    result["upload_help"] = [{"group": g, "help": GROUP_HELP[g]} for g in GROUPS]
    # what to upload next, across all three areas, best first
    gain: dict[str, int] = {}
    for a in result["areas"]:
        for s in a["ask_for"]:
            gain[s["group"]] = max(gain.get(s["group"], 0), s["adds"])
    result["next_uploads"] = [{"group": g, "help": GROUP_HELP[g], "adds": v} for g, v in sorted(gain.items(), key=lambda kv: -kv[1])]
    missing_all = {}
    for a in result["areas"]:
        for m in a["missing"]:
            missing_all[m["key"]] = m
    result["missing"] = list(missing_all.values())
    result["caveat"] = ("This estimates how closely your measurements resemble those of people with these conditions in the data the model learned from. "
                        "It is not a diagnosis, not a forecast, and has not been checked by a clinician.")
    return result


def risk_detail(pid: str) -> dict:
    """The deep view for a clinician: every value the model used and where it came from, and each one's push on each area (a share, never a probability)."""
    params, source = current_params(pid)
    docs = {d["doc_id"]: d["filename"] for d in db.list_documents(pid)}
    result = model.public(model.predict(params))
    if not result.get("available"):
        return result
    where = lambda k: docs.get(source.get(k, ""), "training workbook" if source.get(k) == "workbook" else source.get(k, ""))  # noqa: E731
    contrib = model.contributions(params)
    areas = []
    for a in result["areas"]:
        c = contrib[a["area"]]
        for r in c["rows"]:
            r["from"] = where(r["key"])
        areas.append({**c, "level_text": a["level_text"], "evidence_text": a["evidence_text"]})
    return {"available": True, "areas": areas, "known": [{**k, "from": where(k["key"])} for k in result["known"]],
            "note": "A share is how much of the total push on an area comes from that value. It is not a probability, and the model's score is never shown."}


def brief(pid: str) -> list[dict]:
    """The three areas in the fewest words, for the AI and the chat: class, how much evidence, the main reasons, what is missing. Never a probability."""
    try:
        r = risk_for(pid)
    except Exception:                      # no stored values for this person (or the tables are not there yet): the AI and chat simply say there is no class
        return []
    if not r.get("available"):
        return []
    return [{"area": a["label"], "class": a["level_text"], "evidence_strength": a["evidence_text"],
             "main_reasons": [{"parameter": d["label"], "value": d["value"], "effect": f"{'raises' if d['direction'] == 'raises' else 'lowers'} it, {d['strength']}"} for d in a["drivers"][:4]],
             "missing_parameters": [m["label"] for m in a["missing"][:5]]} for a in r["areas"]]


def registered_payload(pid: str) -> dict:
    """The smallest package the portal needs for someone who has uploaded documents but has no longitudinal workbook."""
    params, _ = current_params(pid)
    today = date.today().isoformat()
    age = params.get("age")
    sex = None if "sex_male" not in params else ("Male" if params["sex_male"] >= 0.5 else "Female")
    return {"id": pid, "mode": "uploads", "name": db.get_display_name(pid) or pid, "window": [today, today], "start": today,
            "profile": {"age": age, "sex": sex}, "quality": {}, "scenarios": [], "labels": {}, "series": {}, "labs": {}, "events": [], "meds": [],
            "adherence": [], "cycles": [], "reference": {"items": []}, "outlook": {}}
