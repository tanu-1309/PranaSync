"""The parameters the risk model understands, which kind of document each one comes from, and their plausible limits.

One place, used by training, by the document reader and by the screen, so a parameter can never mean two things.
"""
from __future__ import annotations

# key: (label, unit, document group, plausible low, plausible high)
PARAMS: dict[str, tuple[str, str, str, float, float]] = {
    "age": ("Age", "years", "profile", 0, 120),
    "sex_male": ("Sex", "", "profile", 0, 1),
    "fh_cardio": ("Family history of heart disease", "0/1", "profile", 0, 1),
    "fh_htn": ("Family history of high blood pressure", "0/1", "profile", 0, 1),
    "fh_diabetes": ("Family history of diabetes", "0/1", "profile", 0, 1),
    "bmi": ("Body mass index", "kg/m²", "vitals", 10, 80),
    "sbp": ("Systolic blood pressure", "mmHg", "vitals", 60, 260),
    "dbp": ("Diastolic blood pressure", "mmHg", "vitals", 30, 160),
    "resting_hr": ("Resting heart rate", "bpm", "vitals", 25, 220),
    "fasting_glucose": ("Fasting glucose", "mg/dL", "blood sugar tests", 30, 700),
    "hba1c": ("HbA1c", "%", "blood sugar tests", 3, 18),
    "ldl": ("LDL cholesterol", "mg/dL", "cholesterol tests", 10, 500),
    "hdl": ("HDL cholesterol", "mg/dL", "cholesterol tests", 5, 200),
    "total_chol": ("Total cholesterol", "mg/dL", "cholesterol tests", 50, 600),
    "triglycerides": ("Triglycerides", "mg/dL", "cholesterol tests", 20, 2000),
    "steps": ("Daily steps", "steps", "activity tracker", 0, 60000),
    "active_minutes": ("Active minutes per day", "min", "activity tracker", 0, 1000),
    "sleep_hours": ("Sleep", "h/night", "activity tracker", 0, 24),
    "smoking": ("Smoking", "0-2", "habits", 0, 2),
    "alcohol": ("Alcohol", "drinks/week", "habits", 0, 100),
    "exercise_sessions": ("Exercise sessions", "per week", "habits", 0, 30),
}
# Labs the reader also understands. The three risk areas do not use them (they would need their own validated model), but they are read, shown, checked on the review page and used to answer
# "what is missing" in a person's record (for example a PCOS check that lacks testosterone or LH and FSH).
EXTRA: dict[str, tuple[str, str, str, float, float]] = {
    "testosterone": ("Testosterone", "ng/dL", "other lab tests", 1, 2000),
    "lh": ("LH (luteinizing hormone)", "mIU/mL", "other lab tests", 0.1, 300),
    "fsh": ("FSH (follicle-stimulating hormone)", "mIU/mL", "other lab tests", 0.1, 300),
    "lh_fsh_ratio": ("LH to FSH ratio", "ratio", "other lab tests", 0.05, 30),
    "tsh": ("TSH (thyroid-stimulating hormone)", "mIU/L", "other lab tests", 0.01, 150),
    "vitamin_d": ("Vitamin D", "ng/mL", "other lab tests", 3, 250),
    "egfr": ("eGFR (kidney function)", "mL/min", "other lab tests", 5, 200),
    "fasting_insulin": ("Fasting insulin", "µIU/mL", "other lab tests", 0.5, 500),
}
PARAMS.update(EXTRA)                                  # one lookup for labels, units and limits everywhere
KEYS = [k for k in PARAMS if k not in EXTRA]          # what the risk model uses: the original 21
GROUPS = ["profile", "vitals", "blood sugar tests", "cholesterol tests", "activity tracker", "habits"]
GROUP_HELP = {
    "profile": "age, sex and family history",
    "vitals": "a visit or home reading with blood pressure, heart rate or BMI",
    "blood sugar tests": "a lab report with fasting glucose or HbA1c",
    "cholesterol tests": "a lab report with LDL, HDL, total cholesterol or triglycerides",
    "activity tracker": "steps, active minutes and sleep",
    "habits": "smoking, alcohol and exercise",
}

# the three risk areas, in the order shown
AREAS = ["heart", "diabetes", "blood_pressure"]
AREA_LABEL = {"heart": "Heart and circulation", "diabetes": "Blood sugar (diabetes)", "blood_pressure": "Blood pressure"}


def label(key: str) -> str:
    return PARAMS[key][0]


def unit(key: str) -> str:
    return PARAMS[key][1]


def group(key: str) -> str:
    return PARAMS[key][2]


def plausible(key: str, value: float) -> bool:
    lo, hi = PARAMS[key][3], PARAMS[key][4]
    return lo <= value <= hi
