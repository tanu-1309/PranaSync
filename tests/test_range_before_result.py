"""A usual range printed before the result must not be read as the result (it used to give 70 for a fasting glucose of 131)."""
from pathlib import Path

import pytest

from prana.risk.extract import extract

SAMPLES = Path(__file__).resolve().parents[1] / "sample_documents"


def test_a_usual_range_printed_before_the_result_is_not_taken_as_the_result():
    doc = (b"Lab report 12 October 2026   Patient age 54   Sex: Female\nFasting glucose (70-99 mg/dL)    131 mg/dL\nHbA1c (4.0-5.6 %)    6.6 %\n"
           b"LDL cholesterol (< 100 mg/dL)    171 mg/dL\nTriglycerides (target < 150)    205 mg/dL\n")
    got = {o["param"]: o["value"] for o in extract("r.txt", doc, use_ai=False).observations}
    assert got["fasting_glucose"] == 131 and got["hba1c"] == 6.6 and got["ldl"] == 171 and got["triglycerides"] == 205


def test_a_result_that_is_itself_in_brackets_is_still_read():
    got = {o["param"]: o["value"] for o in extract("r.txt", b"Fasting glucose (112 mg/dL) taken at 8 am\nHbA1c: 6.1 %\n", use_ai=False).observations}
    assert got["fasting_glucose"] == 112


@pytest.mark.skipif(not (SAMPLES / "G1_Full_workup_Kofi_all_values.pdf").exists(), reason="sample documents not generated (python scripts/make_sample_documents.py)")
def test_the_sample_documents_read_as_their_readme_says():
    g1 = {o["param"]: o["value"] for o in extract("g1.pdf", (SAMPLES / "G1_Full_workup_Kofi_all_values.pdf").read_bytes(), use_ai=False).observations}
    assert len(g1) >= 18 and g1["hba1c"] == 7.3 and g1["sbp"] == 148 and g1["steps"] == 3800
    g3 = {o["param"]: o["value"] for o in extract("g3.pdf", (SAMPLES / "G3_Range_printed_before_result_review_practice.pdf").read_bytes(), use_ai=False).observations}
    assert g3["fasting_glucose"] == 131 and g3["ldl"] == 171 and g3["hdl"] == 41
    g2 = {o["param"] for o in extract("g2.pdf", (SAMPLES / "G2_Unusual_wording_note_AI_second_reader.pdf").read_bytes(), use_ai=False).observations}
    assert "hba1c" not in g2 and "total_chol" not in g2                 # the pattern reader misses these: the optional AI second reader is what adds them
