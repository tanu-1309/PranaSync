# ruff: noqa: E702
"""The medical knowledge base: strict ingestion, honest retrieval, references the AI may cite. The documents below are made up for the tests only."""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import yaml
from sqlalchemy import create_engine

from prana.ai import knowledge as K, medgemma
from prana.data import db

DIABETES = """# Blood sugar and HbA1c

HbA1c reflects average blood glucose over about three months. A higher HbA1c means blood sugar has been higher on average.

# Checking blood sugar

Fasting glucose is measured after not eating overnight. Repeated high fasting glucose readings are worth discussing with a healthcare professional.
"""
BP = """# Blood pressure

Blood pressure is the force of blood against artery walls, written as systolic over diastolic. Home blood pressure readings help show whether pressure stays high.

# Salt and pressure

Eating less salt can lower blood pressure in many people. Regular movement also supports healthy blood pressure.
"""
TERMS = """# HbA1c

HbA1c is the name of the glycated haemoglobin test. This entry defines the term only.
"""


def entry(sid, file, **kw):
    return {"source_id": sid, "file": file, "title": f"Title of {sid}", "publisher": "Test publisher", "source_type": "guideline", "url": f"https://www.who.int/test/{sid}",
            "published": "2024-05", "version": "2024", "license": "Made-up licence for the tests", "retrieved_on": "2026-11-15", "approved_by": "Test Reviewer", **kw}


@pytest.fixture()
def kb(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{tmp_path / 'kb.db'}", future=True)
    monkeypatch.setattr(db, "_engine", eng)
    K._INDEX.update(stamp=None, rows=[])
    (tmp_path / "diabetes.md").write_text(DIABETES, encoding="utf-8")
    (tmp_path / "bp.md").write_text(BP, encoding="utf-8")
    (tmp_path / "terms.md").write_text(TERMS, encoding="utf-8")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(yaml.safe_dump({"sources": [entry("diabetes-guide", "diabetes.md"), entry("bp-guide", "bp.md"),
                                                    entry("terms-set", "terms.md", source_type="terminology", version="2025-09")]}), encoding="utf-8")
    yield tmp_path, manifest
    eng.dispose()


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("change,problem", [
    ({"license": ""}, "license is missing"), ({"approved_by": " "}, "approved_by is missing"), ({"url": "http://www.who.int/x"}, "https"),
    ({"url": "https://random-blog.example.com/post"}, "allowed host"), ({"url": "https://evilwho.int/x"}, "allowed host"), ({"published": "May 2024"}, "published must be"),
    ({"retrieved_on": "2026-11"}, "retrieved_on"), ({"source_id": "A B"}, "source_id must"), ({"source_type": "blog"}, "source_type"),
    ({"source_type": "terminology", "version": ""}, "needs a version"), ({"file": "nope.md"}, "does not exist")])
def test_an_entry_that_breaks_a_rule_is_refused(kb, change, problem):
    base, _ = kb
    problems = K.validate_source({**entry("diabetes-guide", "diabetes.md"), **change}, base)
    assert any(problem in p for p in problems), problems


def test_a_good_entry_passes_and_subdomains_of_allowed_hosts_are_fine(kb):
    base, _ = kb
    assert K.validate_source(entry("diabetes-guide", "diabetes.md"), base) == []
    assert K.validate_source(entry("diabetes-guide", "diabetes.md", url="https://www.canada.ca/en/x"), base) == []


# ---------------------------------------------------------------- ingestion
def test_ingestion_stores_sources_passages_and_metadata_and_is_idempotent(kb):
    base, manifest = kb
    rep = {r["source_id"]: r for r in K.ingest(manifest)}
    assert all(r["status"] == "ingested" for r in rep.values()) and rep["diabetes-guide"]["passages"] >= 1
    s = K.stats()
    assert s["passages"] == sum(r["passages"] for r in rep.values()) and s["mode"] == "keyword" and len(s["sources"]) == 3
    one = next(x for x in s["sources"] if x["source_id"] == "diabetes-guide")
    assert one["url"] == "https://www.who.int/test/diabetes-guide" and one["published"] == "2024-05" and one["version"] == "2024" and one["approved_by"] == "Test Reviewer"
    assert {r["status"] for r in K.ingest(manifest)} == {"unchanged"}
    (base / "diabetes.md").write_text(DIABETES + "\n# New part\n\nA new paragraph about fasting glucose targets in the new edition.\n", encoding="utf-8")
    again = {r["source_id"]: r for r in K.ingest(manifest)}
    assert again["diabetes-guide"]["status"] == "ingested" and again["bp-guide"]["status"] == "unchanged"
    assert K.stats()["passages"] != s["passages"] and not K.validate_reference({"title": "Title of diabetes-guide", "url": "https://www.who.int/test/diabetes-guide", "passage": "A new paragraph about fasting glucose"})


def test_rejected_entries_do_not_stop_the_others(kb):
    base, manifest = kb
    doc = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    doc["sources"].insert(0, entry("bad-one", "bp.md", license=""))
    manifest.write_text(yaml.safe_dump(doc), encoding="utf-8")
    rep = {r["source_id"]: r for r in K.ingest(manifest)}
    assert rep["bad-one"]["status"] == "rejected" and rep["bp-guide"]["status"] == "ingested" and "bad-one" not in {x["source_id"] for x in K.stats()["sources"]}


def test_missing_manifest_and_empty_knowledge_base_are_harmless(kb, tmp_path):
    assert K.ingest(tmp_path / "nothing.yaml")[0]["status"] == "no_manifest"
    assert K.retrieve("blood pressure") == {"mode": "none", "results": []} and K.stats()["mode"] == "none"


def test_chunking_keeps_headings_and_a_sensible_size():
    parts = K.chunk(DIABETES)
    assert [s for s, _ in parts] == ["Blood sugar and HbA1c", "Checking blood sugar"]
    long = "# Big\n\n" + "\n\n".join(" ".join(["word"] * 100) for _ in range(5))
    assert all(len(t.split()) <= K.MAX_WORDS for _, t in K.chunk(long)) and len(K.chunk(long)) >= 2


# ---------------------------------------------------------------- retrieval
def test_retrieval_returns_the_relevant_passage_with_its_source_details(kb):
    _, manifest = kb
    K.ingest(manifest)
    out = K.retrieve("home blood pressure readings", k=2)
    top = out["results"][0]
    assert out["mode"] == "keyword" and top["passage_id"].startswith("bp-guide") and "Home blood pressure" in top["passage"]
    assert (top["url"], top["published"], top["version"], top["source"], top["use"]) == ("https://www.who.int/test/bp-guide", "2024-05", "2024", "Test publisher", "clinical_guidance")
    assert len(K.retrieve("blood pressure salt glucose HbA1c", k=1)["results"]) == 1
    assert K.retrieve("quantum chromodynamics")["results"] == []              # no overlap means no result, not the nearest guess


def test_guidance_and_terminology_are_kept_apart(kb):
    _, manifest = kb
    K.ingest(manifest)
    guid = K.retrieve("glycated haemoglobin test term")["results"]
    assert all(r["source_type"] != "terminology" for r in guid)
    terms = K.lookup_terms("glycated haemoglobin test")["results"]
    assert terms and terms[0]["source_type"] == "terminology" and terms[0]["use"] == "terminology_only"


def test_queries_contain_no_numbers_or_values(kb):
    assert K.safe_query("HbA1c 6.32 % in PC0159 on 2026-01-05 (user@example.com)") == "HbA1c in on"
    facts = {"trends": [{"measure": "Systolic BP 140", "status": "high"}], "measures": [{"name": "HbA1c", "recent": "6.32 %"}, {"name": "systolic bp"}]}
    q = K.query_for(facts)
    assert q == "Systolic BP, HbA1c" and not any(c.isdigit() for c in q.replace("HbA1c", ""))


# ---------------------------------------------------------------- embeddings
class EmbedServer(BaseHTTPRequestHandler):
    fail = False
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        EmbedServer.seen.append((self.path, self.headers.get("Authorization"), body["input"]))
        if EmbedServer.fail:
            self.send_response(500); self.end_headers(); return
        vecs = []
        for t in body["input"]:
            v = [0.0] * 32
            for w in K._tokens(t):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 32] += 1.0
            vecs.append(v)
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps({"data": [{"index": i, "embedding": v} for i, v in reversed(list(enumerate(vecs)))]}).encode())

    def log_message(self, *a):
        pass


@pytest.fixture()
def embedder(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), EmbedServer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    EmbedServer.fail, EmbedServer.seen = False, []
    cfg = {"PRANA_EMBED_URL": f"http://127.0.0.1:{srv.server_port}/v1", "PRANA_EMBED_KEY": "embed-secret", "PRANA_EMBED_MODEL": "stand-in-embed"}
    monkeypatch.setattr(K, "setting", lambda n, d=None: cfg.get(n, d))
    yield cfg
    srv.shutdown()


def test_with_an_embeddings_endpoint_retrieval_is_hybrid_and_only_a_word_query_is_sent(kb, embedder):
    _, manifest = kb
    assert all(r["embedded"] for r in K.ingest(manifest))
    assert K.stats()["mode"] == "hybrid" and EmbedServer.seen[0][0] == "/v1/embeddings" and EmbedServer.seen[0][1] == "Bearer embed-secret"
    EmbedServer.seen.clear()
    out = K.retrieve("blood pressure readings at home 140 over 90", k=2)
    assert out["mode"] == "hybrid" and out["results"][0]["passage_id"].startswith("bp-guide")
    assert not any(c.isdigit() for c in EmbedServer.seen[0][2][0])           # no number ever left the server


def test_when_embeddings_fail_retrieval_still_works_by_keyword(kb, embedder):
    _, manifest = kb
    K.ingest(manifest)
    EmbedServer.fail = True
    out = K.retrieve("blood pressure salt")
    assert out["mode"] == "keyword" and out["results"]
    K._INDEX.update(stamp=None, rows=[])
    rep = K.ingest(manifest)                                                   # unchanged sources are skipped, so force a re-ingest by editing nothing: still no crash
    assert {r["status"] for r in rep} == {"unchanged"}


def test_an_insecure_embeddings_address_is_refused(kb, embedder):
    embedder["PRANA_EMBED_URL"] = "http://example.com/v1"
    with pytest.raises(K.EmbedError):
        K.embed(["x"])


# ---------------------------------------------------------------- references the AI may cite
def test_only_ingested_references_validate(kb):
    _, manifest = kb
    K.ingest(manifest)
    real = K.references_for_model(K.retrieve("blood pressure salt", k=1)["results"])[0]
    assert K.validate_reference(real) is None
    assert K.validate_references([real])[0] == [real]
    assert "not in the knowledge base" in K.validate_reference({"title": "Invented guideline", "url": "https://www.who.int/invented"})
    assert "quoted passage" in K.validate_reference({**real, "passage": "Salt is harmless for everyone."})
    ok, bad = K.validate_references([real, {"title": "Invented", "url": "https://www.who.int/x"}])
    assert ok == [real] and len(bad) == 1


def test_a_retrieved_reference_may_be_cited_by_the_model_and_an_invented_one_may_not(kb):
    _, manifest = kb
    K.ingest(manifest)
    real = K.references_for_model(K.retrieve("home blood pressure", k=1)["results"])
    draft = {"analytical_findings": ["Blood pressure is a measure."], "uncertainty": ["Unknown."], "limitations": ["Not a diagnosis."], "clinical_references": real}
    assert medgemma.check_draft(draft, None, real)[1] is None
    fake = [{"title": "Invented guideline", "source": "Nowhere", "url": "https://www.who.int/invented"}]
    assert "not supplied" in medgemma.check_draft({**draft, "clinical_references": fake}, None, real)[1]
