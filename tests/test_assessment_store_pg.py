"""The new tables on a real PostgreSQL server (JSONB, upsert). Skipped unless you point it at one:

    PRANA_TEST_PG_URL=postgresql+psycopg2://user:pass@127.0.0.1:5433/dbname python -m pytest tests/test_assessment_store_pg.py -q

It works in its own scratch schema and drops it afterwards, so no existing table or row is touched.
"""
import os

import pytest
import yaml
from sqlalchemy import create_engine, text

from prana.ai import assessment_store, knowledge
from prana.data import db

URL = os.getenv("PRANA_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set PRANA_TEST_PG_URL to run against PostgreSQL")
SCHEMA = "prana_phase8_scratch"


@pytest.fixture()
def pg(monkeypatch):
    admin = create_engine(URL, future=True)
    with admin.begin() as c:
        c.execute(text(f"drop schema if exists {SCHEMA} cascade"))
        c.execute(text(f"create schema {SCHEMA}"))
    eng = create_engine(URL, future=True, connect_args={"options": f"-csearch_path={SCHEMA}"})
    monkeypatch.setattr(db, "_engine", eng)
    assessment_store._ready.clear()
    yield eng
    eng.dispose()
    with admin.begin() as c:
        c.execute(text(f"drop schema if exists {SCHEMA} cascade"))
    admin.dispose()


def test_assessments_upsert_and_cache_key_on_postgresql(pg):
    assert assessment_store.get("P1", "t", "medgemma", "k1") is None            # no table yet: nothing stored, no error
    assessment_store.put("P1", "t", "medgemma", "k1", "model-a", "1.0", {"x": 1})
    assert assessment_store.get("P1", "t", "medgemma", "k1") == {"x": 1} and assessment_store.get("P1", "t", "medgemma", "other") is None
    assessment_store.put("P1", "t", "medgemma", "k2", "model-a", "1.1", {"x": 2})      # replaces the row for the same patient, task and provider
    assessment_store.put("P1", "t", "nemotron", "k3", "model-b", "", {"x": 3})         # a different provider has its own row
    assert assessment_store.get("P1", "t", "medgemma", "k1") is None and assessment_store.get("P1", "t", "medgemma", "k2") == {"x": 2} and assessment_store.get("P1", "t", "nemotron", "k3") == {"x": 3}
    with pg.connect() as c:
        assert c.execute(text("select count(*) from ai_assessments")).scalar() == 2
        assert c.execute(text("select data_type from information_schema.columns where table_schema = :s and column_name = 'payload'"), {"s": SCHEMA}).scalar() == "jsonb"


def test_knowledge_tables_work_on_postgresql(pg, tmp_path):
    (tmp_path / "d.md").write_text("# Blood pressure\n\nBlood pressure is the force of blood against artery walls. Home readings help.\n", encoding="utf-8")
    (tmp_path / "m.yaml").write_text(yaml.safe_dump({"sources": [{"source_id": "bp-guide", "file": "d.md", "title": "BP", "publisher": "Test", "source_type": "guideline", "url": "https://www.who.int/t",
                                                               "published": "2024", "license": "test", "retrieved_on": "2026-11-15", "approved_by": "Reviewer"}]}), encoding="utf-8")
    knowledge._INDEX.update(stamp=None, rows=[])
    assert knowledge.ingest(tmp_path / "m.yaml")[0]["status"] == "ingested"
    assert knowledge.retrieve("blood pressure readings")["results"][0]["passage_id"] == "bp-guide#0"
    assert knowledge.validate_reference({"title": "BP", "url": "https://www.who.int/t"}) is None
