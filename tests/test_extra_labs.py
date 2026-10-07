"""Extra labs (testosterone, LH, FSH…): read from uploads, shown, used to answer "what is missing", and never changing the three risk classes."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from prana.api import risk_routes
from prana.api.server import _risk, app
from prana.data import db, docstore
from prana.risk import model
from prana.risk.extract import extract
from prana.risk.params import EXTRA, KEYS

needs_model = pytest.mark.skipif(model.load() is None, reason="risk model not trained")
PANEL = b"Hormone panel   Report date: 20 November 2026   Age: 54   Sex: Female\nTestosterone, total   62 ng/dL   (15-70)\nLH   14.2 mIU/mL\nFSH   5.1 mIU/mL\nTSH   2.4 mIU/L\nVitamin D (25-OH)   52 nmol/L\n"


def vals(data):
    return {o["param"]: o["value"] for o in extract("p.txt", data, use_ai=False).observations}


def test_extra_labs_are_read_with_units_converted_and_the_lh_fsh_ratio_worked_out():
    v = vals(PANEL)
    assert v["testosterone"] == 62 and v["lh"] == 14.2 and v["fsh"] == 5.1 and v["tsh"] == 2.4
    assert abs(v["vitamin_d"] - 20.8) < 0.1 and v["lh_fsh_ratio"] == 2.78                       # nmol/L converted; the ratio comes from LH and FSH
    assert abs(vals(b"Testosterone 1.4 nmol/L   (0.5-2.4)\n")["testosterone"] - 40.4) < 0.1
    assert vals(b"LH/FSH ratio 1.8   (normal below 2)\n") == {"lh_fsh_ratio": 1.8}                                  # a ratio line is not read as an LH value
    assert "testosterone" not in vals(b"Free testosterone 9 pg/mL\nHbA1c 6.1 %\n")               # free testosterone is a different test
    assert "testosterone" not in vals(b"Testosterone 99999 ng/dL\nHbA1c 6.1 %\n")                # an impossible value is dropped


def test_the_extra_labs_are_not_inputs_of_the_risk_model():
    assert set(EXTRA).isdisjoint(KEYS) and len(KEYS) == 21


@needs_model
def test_adding_extra_labs_never_changes_the_three_risk_classes():
    base = {"age": 54, "sex_male": 0, "sbp": 138, "dbp": 82, "bmi": 31, "fasting_glucose": 112, "hba1c": 6.1, "ldl": 150, "hdl": 45, "total_chol": 220}
    a = model.public(model.predict(base))
    b = model.public(model.predict({**base, "testosterone": 62, "lh": 14.2, "fsh": 5.1, "tsh": 2.4}))
    assert [(x["level"], x["evidence"]) for x in a["areas"]] == [(x["level"], x["evidence"]) for x in b["areas"]]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db.use_engine(create_engine(f"sqlite:///{tmp_path / 'm.db'}", future=True))
    db.init_db()
    docstore.use_engine(create_engine(f"sqlite:///{tmp_path / 'd.db'}", future=True))
    monkeypatch.setattr(docstore, "KEY_FILE", tmp_path / "key")
    monkeypatch.setattr(risk_routes, "UPLOAD_DIR", tmp_path / "uploads")
    _risk.hits.clear()
    return TestClient(app)


def test_a_missing_lab_stops_being_missing_once_a_document_holds_it_but_only_a_document(client):
    pid = client.post("/api/register", json={"name": "Dana", "password": "a-long-password-1"}).json()["id"]
    ask = lambda k, t: {"key": k, "item": t, "reason": "no result in the record"}  # noqa: E731
    db.save_record(pid, {"id": pid, "profile": {"age": 54, "sex": "Female"}, "window": ["2025-09-01", "2026-08-31"], "scenarios": [
        {"scenario": "pcos", "status": "known_context_stable", "missing_data": [ask("testosterone", "Testosterone lab result"), ask("lh_fsh_ratio", "LH and FSH lab results"), ask("fasting_insulin", "Fasting insulin")]}]})
    before = client.get("/api/me").json()["scenarios"][0]
    assert [m["key"] for m in before["missing_data"]] == ["testosterone", "lh_fsh_ratio", "fasting_insulin"] and "provided_data" not in before
    r = client.post("/api/documents", files={"file": ("panel.txt", PANEL)})
    assert r.status_code == 200, r.text
    after = client.get("/api/me").json()["scenarios"][0]
    assert [m["key"] for m in after["missing_data"]] == ["fasting_insulin"]                       # still missing: no document holds it
    assert {m["key"]: m["from"] for m in after["provided_data"]} == {"testosterone": "panel.txt", "lh_fsh_ratio": "panel.txt"}
    risk = client.get("/api/risk").json()
    assert {x["key"] for x in risk["extra_known"]} >= {"testosterone", "lh", "fsh", "lh_fsh_ratio", "tsh", "vitamin_d"} and all(x["from"] == "panel.txt" for x in risk["extra_known"])
    doc = client.get("/api/documents").json()["documents"][0]["id"]
    assert client.delete(f"/api/documents/{doc}").status_code == 200
    assert [m["key"] for m in client.get("/api/me").json()["scenarios"][0]["missing_data"]] == ["testosterone", "lh_fsh_ratio", "fasting_insulin"]     # delete the document and it is missing again


def test_the_25_in_vitamin_d_25_oh_is_not_read_as_the_result():
    assert vals(b"Vitamin D (25-OH)   52 nmol/L\n")["vitamin_d"] == pytest.approx(20.8, abs=0.1)
    assert vals(b"Vitamin D, 25-hydroxy 40 ng/mL\nHbA1c 6.1 %\n")["vitamin_d"] == 40


def test_a_pdf_table_with_vitamin_d_25_oh_reads_the_result_not_the_25():
    from pathlib import Path
    pdf = Path(__file__).resolve().parents[1] / "sample_documents" / "H1_PCOS_hormone_panel_testosterone_LH_FSH.pdf"      # each cell on its own line: the result is 21
    got = {o["param"]: o["value"] for o in extract("h.pdf", pdf.read_bytes(), use_ai=False).observations}
    assert got["vitamin_d"] == 21 and got["testosterone"] == 62 and got["lh_fsh_ratio"] == pytest.approx(2.78, abs=0.01)


def test_units_in_a_table_with_one_cell_per_line_are_kept_and_converted():
    table = chr(10).join(["Testosterone", "1.4", "nmol/L", "Vitamin D (25-OH)", "52", "nmol/L"]).encode()
    assert vals(table) == {"testosterone": pytest.approx(40.4, abs=0.1), "vitamin_d": pytest.approx(20.8, abs=0.1)}
