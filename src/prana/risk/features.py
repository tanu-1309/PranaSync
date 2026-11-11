"""Turn a loaded patient workbook into the model's parameters (used for training and for uploaded workbooks)."""
from __future__ import annotations

import pandas as pd

from prana.risk.params import plausible

FAMILY = {"fh_cardio": ("cardiovascular", "heart", "cardiac"), "fh_htn": ("hypertension", "blood pressure"), "fh_diabetes": ("diabetes",)}
SMOKE = {"never": 0, "former": 1, "current": 2}


def _mean(df: pd.DataFrame, col: str):
    if df is None or df.empty or col not in df:
        return None
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    return float(s.mean()) if len(s) else None


def _lab(labs: pd.DataFrame, key: str):
    """Most recent value of a lab."""
    if labs is None or labs.empty or "test_key" not in labs:
        return None
    s = labs[labs["test_key"] == key].dropna(subset=["value"]).sort_values("date")
    return float(s["value"].iloc[-1]) if len(s) else None


def from_record(rec) -> dict[str, float]:
    """Parameters from a PatientRecord: averages for daily signals, latest value for labs. Missing stays missing."""
    p = rec.profile
    out: dict[str, float | None] = {}
    age = pd.to_numeric(p.get("Age"), errors="coerce")
    out["age"] = None if pd.isna(age) else float(age)
    sex = str(p.get("Sex", "")).strip().lower()
    out["sex_male"] = 1.0 if sex.startswith("m") else 0.0 if sex.startswith("f") else None
    fh = str(p.get("Family History", "")).lower()
    for k, words in FAMILY.items():
        out[k] = 1.0 if any(w in fh for w in words) else 0.0
    v, w, labs, hab = rec.get("vitals"), rec.get("wearable"), rec.get("labs"), rec.get("habits")
    out.update(bmi=_mean(v, "bmi"), sbp=_mean(v, "sbp"), dbp=_mean(v, "dbp"), resting_hr=_mean(v, "resting_hr"),
               steps=_mean(w, "steps"), active_minutes=_mean(w, "active_minutes"), sleep_hours=_mean(w, "sleep_hours"),
               fasting_glucose=_lab(labs, "fasting_glucose"), hba1c=_lab(labs, "hba1c"), ldl=_lab(labs, "ldl_cholesterol"),
               hdl=_lab(labs, "hdl_cholesterol"), total_chol=_lab(labs, "total_cholesterol"), triglycerides=_lab(labs, "triglycerides"),
               alcohol=_mean(hab, "alcohol"), exercise_sessions=_mean(hab, "exercise_sessions"))
    if hab is not None and not hab.empty and "smoking" in hab:
        h = hab.sort_values("date") if "date" in hab else hab
        s = h["smoking"].astype(str).str.strip().str.lower().map(SMOKE).dropna()
        out["smoking"] = float(s.iloc[-1]) if len(s) else None        # the most recent week's answer
    else:
        out["smoking"] = None
    return {k: v for k, v in out.items() if v is not None and plausible(k, v)}


def labels_from_record(rec) -> dict[str, int]:
    """What the workbook's own history and medicines record: used only as the training answer, never as a model input."""
    hist = rec.get("history")
    text = " ".join(hist["finding"].astype(str).str.lower()) if not hist.empty and "finding" in hist else ""
    meds = rec.get("medications")
    ind = " ".join(meds["indication"].astype(str).str.lower()) if not meds.empty and "indication" in meds else ""
    return {
        "blood_pressure": int("hypertension" in text or "blood pressure management" in ind),
        "diabetes": int("diabetes" in text or "prediabetes" in text or "glycemic management" in ind),
        "heart": int(any(w in text for w in ("hyperlipid", "dyslipid", "coronary", "myocardial", "angina", "heart", "stroke", "cardiovascular")) or "lipid management" in ind),
    }
