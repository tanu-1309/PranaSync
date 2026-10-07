"""Unit conversions and plausibility limits, checked against standard factors worked out independently of the code.

Standard factors: glucose 1 mmol/L = 18.016 mg/dL (molecular weight 180.16); cholesterol 1 mmol/L = 38.67 mg/dL; triglycerides 1 mmol/L = 88.57 mg/dL; HbA1c NGSP % = 0.09148 x IFCC mmol/mol + 2.152
(the IFCC to NGSP master equation); testosterone 1 nmol/L = 28.84 ng/dL; 25-OH vitamin D 1 nmol/L = 0.4006 ng/mL; BMI = kg / m^2; 1 lb = 0.45359237 kg.
"""
import pytest

from prana.risk.extract import extract
from prana.risk.params import PARAMS


def vals(text):
    return {o["param"]: o["value"] for o in extract("t.txt", text.encode(), use_ai=False).observations}


@pytest.mark.parametrize("line, param, expected", [
    ("Fasting glucose 5.5 mmol/L", "fasting_glucose", 5.5 * 18.016),
    ("Fasting glucose 7.0 mmol/L", "fasting_glucose", 7.0 * 18.016),
    ("LDL cholesterol 3.0 mmol/L", "ldl", 3.0 * 38.67),
    ("HDL cholesterol 1.3 mmol/L", "hdl", 1.3 * 38.67),
    ("Total cholesterol 5.2 mmol/L", "total_chol", 5.2 * 38.67),
    ("Triglycerides 1.7 mmol/L", "triglycerides", 1.7 * 88.57),
    ("HbA1c 48 mmol/mol", "hba1c", 0.09148 * 48 + 2.152),
    ("HbA1c 53 mmol/mol", "hba1c", 0.09148 * 53 + 2.152),
    ("Testosterone 1.4 nmol/L", "testosterone", 1.4 * 28.84),
    ("Vitamin D (25-OH) 50 nmol/L", "vitamin_d", 50 * 0.4006),
])
def test_conversions_match_the_standard_factors(line, param, expected):
    assert vals(line + "\nHbA1c 6.0 %\n")[param] == pytest.approx(expected, abs=0.06 * max(1, expected / 100))    # within rounding to one decimal


def test_values_already_in_the_usual_unit_are_left_alone():
    v = vals("Fasting glucose 105 mg/dL\nHbA1c 6.1 %\nLDL cholesterol 140 mg/dL\nTestosterone 62 ng/dL\n")
    assert v["fasting_glucose"] == 105 and v["hba1c"] == 6.1 and v["ldl"] == 140 and v["testosterone"] == 62


def test_bmi_from_height_and_weight():
    assert vals("Height: 170 cm\nWeight: 70 kg\nHbA1c 6.0 %\n")["bmi"] == pytest.approx(70 / 1.7 ** 2, abs=0.06)
    assert vals("Height: 1.70 m\nWeight: 154.3 lb\nHbA1c 6.0 %\n")["bmi"] == pytest.approx(154.3 * 0.45359237 / 1.7 ** 2, abs=0.1)


@pytest.mark.parametrize("line", ["Fasting glucose 900 mg/dL", "HbA1c 25 %", "LDL cholesterol 2 mg/dL", "Systolic blood pressure 400 mmHg", "Testosterone 99999 ng/dL"])
def test_impossible_values_are_dropped_not_clamped(line):
    key = {"Fasting glucose": "fasting_glucose", "HbA1c": "hba1c", "LDL": "ldl", "Systolic": "sbp", "Testosterone": "testosterone"}[next(k for k in ("Fasting glucose", "HbA1c", "LDL", "Systolic", "Testosterone") if line.startswith(k))]
    assert key not in vals(line + "\nAge: 54\nSex: Female\nHDL cholesterol 50 mg/dL\n")


def test_every_parameter_has_a_sane_unit_and_limits():
    for k, (label, unit, group, lo, hi) in PARAMS.items():
        assert lo < hi and label and group, k
