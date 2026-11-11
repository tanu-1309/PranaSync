"""The optional AI second reader for documents: it may only add values it can prove, and identity never leaves."""
import json

from prana.risk import extract, extract_ai

DOC = ("Patient: Alex Morgan   DOB 1970-02-03   Phone 519-555-0142\nAddress: 12 Elm Street\nReport date: 12 March 2026\n"
       "The three-month sugar marker was 6.1% this time.\nTC 245 mg/dL\nSystolic and diastolic were noted.\nFasting glucose: 112 mg/dL\n")


def fake(reply):
    def gen(system, user, max_tokens=0, timeout=None):
        fake.seen = user
        return json.dumps(reply)
    return gen


def test_identity_is_removed_before_anything_is_sent():
    safe = extract_ai.redact(DOC)
    assert "Alex" not in safe and "519-555" not in safe and "Elm Street" not in safe and "1970" not in safe
    assert "The three-month sugar marker was 6.1%" in safe and "TC 245 mg/dL" in safe and "Systolic and diastolic" not in safe      # lines without a digit are not sent


def test_only_values_that_can_be_proven_from_a_real_line_are_added(monkeypatch):
    reply = {"values": [
        {"param": "hba1c", "value": 6.1, "unit": "%", "line": "The three-month sugar marker was 6.1% this time."},            # real
        {"param": "total_chol", "value": 245, "unit": "mg/dL", "line": "TC 245 mg/dL"},                                            # real
        {"param": "ldl", "value": 150, "unit": "mg/dL", "line": "TC 245 mg/dL"},                                                   # the number is not on that line: invented
        {"param": "triglycerides", "value": 180, "unit": "mg/dL", "line": "Triglycerides 180 mg/dL"},                              # the line is not in the document
        {"param": "fasting_glucose", "value": 112, "unit": "mg/dL", "line": "Fasting glucose: 112 mg/dL"},                         # already found by the pattern reader: not asked for
        {"param": "hdl", "value": 5000, "unit": "mg/dL", "line": "TC 245 mg/dL"},                                                  # implausible and not on the line
    ]}
    monkeypatch.setattr(extract_ai.llm, "generate", fake(reply))
    out, note = extract_ai.second_pass(DOC, {"fasting_glucose"})
    assert {o["param"] for o in out} == {"hba1c", "total_chol"} and all(o["by_ai"] and o["source_text"] for o in out) and "check them" in note
    assert "Alex" not in fake.seen and "519-555" not in fake.seen


def test_units_are_converted_like_any_other_value(monkeypatch):
    doc = "Glycated haemoglobin came to 46 mmol/mol this time\n"
    monkeypatch.setattr(extract_ai.llm, "generate", fake({"values": [{"param": "hba1c", "value": 46, "unit": "mmol/mol", "line": doc.strip()}]}))
    out, _ = extract_ai.second_pass(doc, set())
    assert out and abs(out[0]["value"] - 6.4) < 0.1


def test_a_failing_model_never_breaks_reading_and_the_note_says_so(monkeypatch):
    def boom(*a, **k):
        raise TimeoutError()
    monkeypatch.setattr(extract_ai.llm, "generate", boom)
    out, note = extract_ai.second_pass(DOC, set())
    assert out == [] and "not available" in note


def test_the_second_reader_runs_inside_extract_only_when_asked_and_marks_what_it_added(monkeypatch):
    monkeypatch.setattr(extract_ai.llm, "generate", fake({"values": [{"param": "hba1c", "value": 6.1, "unit": "%", "line": "The three-month sugar marker was 6.1% this time."}]}))
    off = extract.extract("d.txt", DOC.encode(), use_ai=False)
    on = extract.extract("d.txt", DOC.encode(), use_ai=True)
    assert "hba1c" not in {o["param"] for o in off.observations} and "hba1c" in {o["param"] for o in on.observations}
    assert any(o.get("by_ai") for o in on.observations) and not any(o.get("by_ai") for o in off.observations) and any("second reader" in n for n in on.notes)
    assert on.text and "three-month" in on.text
