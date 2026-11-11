# ruff: noqa: E702
"""Explainable risk model: three risk areas, any mix of parameters, never a percentage on screen.

How it works
  * One small gradient-boosted tree model per area (heart, diabetes, blood pressure), with a clinical direction fixed for every
    parameter (for example, a higher LDL can only raise heart risk, never lower it), so the explanation can never say something
    that points the wrong way.
  * Trained with parts of the record hidden at random (a whole document's worth at a time), so it still works when a person has
    uploaded only one document.
  * Every answer comes with the exact contribution of each parameter (TreeSHAP), so "why" is the model's own arithmetic, not a story.
  * The score is turned into a class (lower / moderate / higher) with cut-offs fixed at training time. The probability itself is
    not shown anywhere: the training data has no follow-up outcomes, so a percentage would claim more than it can back up.
  * "Evidence strength" is the share of the model's information that the uploaded documents supply, 0 to 100. It says how much the
    answer rests on, not how likely it is to be right.

The training answers are the diagnoses and treatments recorded in the training workbooks. They are not future outcomes, so this
estimates how closely a person's measurements resemble those of people who already carry the recorded condition.
"""
from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from prana.risk.params import AREA_LABEL, AREAS, GROUP_HELP, GROUPS, KEYS, group, label, unit

MODEL_DIR = Path(__file__).resolve().parents[3] / "models"
MODEL_FILE = MODEL_DIR / "risk_model.json"
MIN_EVIDENCE = 25.0          # below this, the answer is "not enough information" instead of a class

# +1: higher value can only raise the risk; -1: higher value can only lower it. Parameters not listed are not used for that area.
DIRECTION: dict[str, dict[str, int]] = {
    "heart": {"age": 1, "sex_male": 1, "fh_cardio": 1, "bmi": 1, "sbp": 1, "dbp": 1, "resting_hr": 1, "fasting_glucose": 1, "hba1c": 1, "ldl": 1,
              "hdl": -1, "total_chol": 1, "triglycerides": 1, "steps": -1, "active_minutes": -1, "smoking": 1, "alcohol": 1, "exercise_sessions": -1},
    "diabetes": {"age": 1, "bmi": 1, "fh_diabetes": 1, "fasting_glucose": 1, "hba1c": 1, "triglycerides": 1, "hdl": -1, "sbp": 1, "steps": -1,
                 "active_minutes": -1, "exercise_sessions": -1, "smoking": 1},
    "blood_pressure": {"age": 1, "bmi": 1, "fh_htn": 1, "sbp": 1, "dbp": 1, "resting_hr": 1, "alcohol": 1, "smoking": 1, "steps": -1,
                       "active_minutes": -1, "exercise_sessions": -1},
}
LGB = dict(n_estimators=160, learning_rate=0.05, num_leaves=7, max_depth=3, min_child_samples=15, reg_lambda=5.0, subsample=0.8, subsample_freq=1,
           colsample_bytree=0.9, verbose=-1, random_state=7)


def _matrix(rows: list[dict], area: str) -> pd.DataFrame:
    cols = list(DIRECTION[area])
    return pd.DataFrame([{c: r.get(c, np.nan) for c in cols} for r in rows], columns=cols, dtype=float)


def _fit(area: str, rows: list[dict], y: np.ndarray) -> lgb.Booster:
    X = _matrix(rows, area)
    cons = [DIRECTION[area][c] for c in X.columns]
    m = lgb.LGBMClassifier(**LGB, monotone_constraints=cons, monotone_constraints_method="advanced")
    m.fit(X, y)
    return m.booster_


def _score(booster: lgb.Booster, area: str, rows: list[dict]) -> np.ndarray:
    return booster.predict(_matrix(rows, area))


def _contrib(booster: lgb.Booster, area: str, rows: list[dict]) -> np.ndarray:
    """TreeSHAP contributions in log-odds, one column per parameter plus a final base-value column."""
    return booster.predict(_matrix(rows, area), pred_contrib=True)


def mask_groups(row: dict, hide: set[str]) -> dict:
    return {k: v for k, v in row.items() if group(k) not in hide}


def augment(rows: list[dict], y: np.ndarray, copies: int, rng: np.random.Generator):
    """Add copies of each row with whole documents hidden at random."""
    out_rows, out_y = list(rows), list(y)
    for r, t in zip(rows, y):
        for _ in range(copies):
            hide = {g for g in GROUPS if rng.random() < 0.5}
            out_rows.append(mask_groups(r, hide)); out_y.append(t)
    return out_rows, np.array(out_y)


def train(table: pd.DataFrame, copies: int = 4, seed: int = 7) -> dict:
    """Fit the three models on the training table and work out the class cut-offs, importances and attribution scale."""
    rng = np.random.default_rng(seed)
    rows = [{k: v for k, v in r.items() if k in KEYS and pd.notna(v)} for r in table.to_dict("records")]
    card: dict = {"areas": {}, "n_patients": len(rows), "copies": copies}
    boosters = {}
    for area in AREAS:
        y = table[f"y_{area}"].to_numpy(dtype=int)
        aug_rows, aug_y = augment(rows, y, copies, rng)
        b = _fit(area, aug_rows, aug_y)
        boosters[area] = b
        full = _score(b, area, rows)                    # scores on complete records fix the class cut-offs
        prev = float(y.mean())
        sh = _contrib(b, area, rows)[:, :-1]
        cols = list(DIRECTION[area])
        imp = {c: float(np.abs(sh[:, i]).mean()) for i, c in enumerate(cols)}
        nonzero = np.abs(sh)[np.abs(sh) > 1e-6]
        card["areas"][area] = {"prevalence": round(prev, 4), "cut_moderate": round(prev * 0.8, 4), "cut_higher": round(min(0.6, max(prev * 2.2, 0.3)), 4),
                               "importance": imp, "effect_cuts": [float(np.quantile(nonzero, 0.5)), float(np.quantile(nonzero, 0.85))],
                               "label_definition": LABEL_DEFINITION[area], "complete_score_range": [round(float(full.min()), 4), round(float(full.max()), 4)]}
    return {"boosters": boosters, "card": card}


LABEL_DEFINITION = {
    "heart": "history or medicines in the workbook mention high cholesterol or a heart or stroke condition",
    "diabetes": "history or medicines in the workbook mention diabetes or prediabetes",
    "blood_pressure": "history or medicines in the workbook mention high blood pressure",
}


def save(bundle: dict) -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for area, b in bundle["boosters"].items():
        b.save_model(str(MODEL_DIR / f"risk_{area}.txt"))
    MODEL_FILE.write_text(json.dumps(bundle["card"], indent=1), encoding="utf-8")


_cache: dict = {}


def load() -> dict | None:
    if "b" in _cache:
        return _cache["b"]
    if not MODEL_FILE.exists():
        return None
    card = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
    try:
        boosters = {a: lgb.Booster(model_file=str(MODEL_DIR / f"risk_{a}.txt")) for a in AREAS}
    except Exception:
        return None
    _cache["b"] = {"boosters": boosters, "card": card}
    return _cache["b"]


def _words(effect: float, cuts: list[float]) -> str:
    a = abs(effect)
    return "a large" if a >= cuts[1] else "a moderate" if a >= cuts[0] else "a small"


def _value_text(key: str, v: float) -> str:
    if key in ("sex_male", "fh_cardio", "fh_htn", "fh_diabetes"):
        return {"sex_male": "male" if v >= 0.5 else "female"}.get(key, "yes" if v >= 0.5 else "no")
    if key == "smoking":
        return ("never", "former", "current")[int(round(v))]
    return f"{v:.1f}".rstrip("0").rstrip(".") + (f" {unit(key)}" if unit(key) not in ("", "0/1", "0-2") else "")


def predict(params: dict[str, float]) -> dict:
    """Class, drivers, missing parameters and evidence strength for each area. `params` holds only what is known."""
    bundle = load()
    if bundle is None:
        return {"available": False, "reason": "The risk model has not been trained yet. Run scripts/train_risk_model.py."}
    known = {k: float(v) for k, v in params.items() if k in KEYS}
    out = {"available": True, "areas": [], "known": [{"key": k, "label": label(k), "text": _value_text(k, v), "group": group(k)} for k, v in known.items()]}
    for area in AREAS:
        card, b = bundle["card"]["areas"][area], bundle["boosters"][area]
        cols = list(DIRECTION[area])
        imp = card["importance"]
        total = sum(imp.values()) or 1.0
        have = sum(imp[c] for c in cols if c in known)
        evidence = round(100 * have / total)
        missing = sorted((c for c in cols if c not in known), key=lambda c: -imp[c])
        miss_groups: dict[str, float] = {}
        for c in missing:
            miss_groups[group(c)] = miss_groups.get(group(c), 0) + imp[c]
        ask = [{"group": g, "help": GROUP_HELP[g], "adds": round(100 * v / total)} for g, v in sorted(miss_groups.items(), key=lambda kv: -kv[1]) if v / total >= 0.03]
        item = {"area": area, "label": AREA_LABEL[area], "evidence": evidence,
                "evidence_text": "not enough" if evidence < MIN_EVIDENCE else "limited" if evidence < 50 else "fair" if evidence < 75 else "good",
                "missing": [{"key": c, "label": label(c), "group": group(c)} for c in missing if imp[c] / total >= 0.02],
                "ask_for": ask, "drivers": []}
        if evidence < MIN_EVIDENCE:
            item.update(level="unknown", level_text="Not enough information yet")
            out["areas"].append(item)
            continue
        row = {k: known[k] for k in cols if k in known}
        score = float(_score(b, area, [row])[0])
        contrib = _contrib(b, area, [row])[0][:-1]
        level = "higher" if score >= card["cut_higher"] else "moderate" if score >= card["cut_moderate"] else "lower"
        order = np.argsort(-np.abs(contrib))
        for i in order:
            c = cols[i]
            if c not in known or abs(contrib[i]) < 1e-6:
                continue
            up = contrib[i] > 0
            item["drivers"].append({"key": c, "label": label(c), "value": _value_text(c, known[c]), "direction": "raises" if up else "lowers",
                                    "strength": _words(contrib[i], card["effect_cuts"])[2:],
                                    "text": f"{label(c)} ({_value_text(c, known[c])}) {'pushes this up' if up else 'pushes this down'}, {_words(contrib[i], card['effect_cuts'])[2:]} effect compared with the typical person in the training data"})
            if len(item["drivers"]) == 4:
                break
        item.update(level=level, level_text={"lower": "Lower", "moderate": "Moderate", "higher": "Higher"}[level], _score=score)
        out["areas"].append(item)
    return out


def contributions(params: dict[str, float]) -> dict[str, dict]:
    """For a clinician: every known parameter's push on each area, as a share of the total push (never the score itself), plus how much attention the model gives each parameter."""
    bundle = load()
    if bundle is None:
        return {}
    known = {k: float(v) for k, v in params.items() if k in KEYS}
    out = {}
    for area in AREAS:
        card, b = bundle["card"]["areas"][area], bundle["boosters"][area]
        cols = list(DIRECTION[area])
        imp = card["importance"]
        total = sum(imp.values()) or 1.0
        evidence = round(100 * sum(imp[c] for c in cols if c in known) / total)
        miss = [{"key": c, "label": label(c), "group": group(c), "attention": round(100 * imp[c] / total)} for c in sorted((c for c in cols if c not in known), key=lambda c: -imp[c]) if imp[c] / total >= 0.01]
        entry = {"area": area, "label": AREA_LABEL[area], "evidence": evidence, "available": evidence >= MIN_EVIDENCE, "rows": [], "missing": miss}
        if entry["available"]:
            row = {k: known[k] for k in cols if k in known}
            contrib = _contrib(b, area, [row])[0][:-1]
            absum = sum(abs(contrib[i]) for i, c in enumerate(cols) if c in known) or 1.0
            for i in np.argsort(-np.abs(contrib)):
                c = cols[i]
                if c not in known:
                    continue
                entry["rows"].append({"key": c, "label": label(c), "group": group(c), "value": _value_text(c, known[c]), "direction": "raises" if contrib[i] > 0 else "lowers" if contrib[i] < 0 else "neutral",
                                      "strength": _words(contrib[i], card["effect_cuts"])[2:], "share": round(100 * abs(contrib[i]) / absum), "attention": round(100 * imp[c] / total),
                                      "monotone": "higher raises" if DIRECTION[area][c] > 0 else "higher lowers" if DIRECTION[area][c] < 0 else "none"})
        out[area] = entry
    return out


def public(result: dict) -> dict:
    """Remove the raw score: it is kept inside the server and never sent to the page."""
    for a in result.get("areas", []):
        a.pop("_score", None)
    return result
