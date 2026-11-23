"""A small, controlled medical knowledge base the AI can cite.

What it is: documents a person has approved, split into passages, each stored with where it came from (publisher, web address, publication date, version,
licence, retrieval date, who approved it, and a hash of the file). The AI is shown passages from here and may cite only references built from them.

What it is not: a web search. Nothing is fetched from the internet by this module. A document enters only through `ingest`, from a local file listed in a
manifest, and only if its web address is https on an allowed host (config/knowledge_sources.yaml), its licence and approver are named, and its dates are valid.
The knowledge base starts EMPTY. Until documents are added, retrieval returns nothing and the AI is given no references.

Guidance and terminology are kept apart. Guidelines and government publications may be cited to explain a finding. Terminology standards (ICD-11, SNOMED CT,
LOINC) are used only to explain what a term means, never as clinical guidance.

Retrieval: BM25 keyword ranking always works. If an embeddings endpoint is configured (PRANA_EMBED_URL, PRANA_EMBED_KEY, PRANA_EMBED_MODEL) passages also get
vectors and the two rankings are fused ("hybrid"). Without one it is keyword retrieval, and it says so (`mode`). Vectors are compared in Python, which is plenty
for a curated set of a few thousand passages and works on PostgreSQL and SQLite alike; pgvector can replace the comparison later without changing the callers.

Privacy: the only text that ever leaves for an embeddings endpoint is a query built from measure and pattern names with every number removed (`safe_query`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import yaml
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, delete, func, insert, select

from prana.config import CONFIG_DIR, DATA_DIR, setting
from prana.data import db

log = logging.getLogger("prana.knowledge")
kmeta = MetaData()
sources = Table(
    "knowledge_sources", kmeta,
    Column("source_id", String(64), primary_key=True), Column("title", Text, nullable=False), Column("publisher", String(120), nullable=False),
    Column("source_type", String(20), nullable=False), Column("url", Text, nullable=False), Column("published", String(20), nullable=False),
    Column("version", String(40)), Column("license", Text, nullable=False), Column("retrieved_on", String(20), nullable=False),
    Column("approved_by", String(80), nullable=False), Column("content_sha256", String(64), nullable=False), Column("ingested_at", db.TS, server_default=func.now()))
passages = Table(
    "knowledge_passages", kmeta,
    Column("passage_id", String(80), primary_key=True), Column("source_id", String(64), nullable=False, index=True), Column("ordinal", Integer, nullable=False),
    Column("section", Text), Column("text", Text, nullable=False), Column("embedding", db.JSONT), Column("embed_model", String(120)))

DEFAULT_MANIFEST = DATA_DIR / "knowledge" / "manifest.yaml"
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
FULL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TOKEN = re.compile(r"[a-z0-9]+")
STOP = frozenset("a an and are as at be by for from has have in is it of on or that the this to was were with your you can may not".split())
TARGET_WORDS, MAX_WORDS = 150, 220
MIN_COSINE = 0.35
_LOCK = threading.Lock()
_INDEX: dict = {"stamp": None, "rows": []}


def rules() -> dict:
    with open(CONFIG_DIR / "knowledge_sources.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def kinds(group: str) -> tuple[str, ...]:
    return tuple(rules()["types"][group])


def init() -> None:
    """Create the two tables if they are missing. Existing tables and rows are never touched."""
    kmeta.create_all(db.engine())


# ---------------------------------------------------------------- source validation
def validate_source(meta: dict, base: Path | None = None) -> list[str]:
    """Every reason this entry may not be ingested. An empty list means it may."""
    p: list[str] = []
    r = rules()
    for k in ("source_id", "title", "publisher", "source_type", "url", "published", "license", "retrieved_on", "approved_by", "file"):
        if not str(meta.get(k) or "").strip():
            p.append(f"{k} is missing")
    if p:
        return p
    if not ID.match(str(meta["source_id"])):
        p.append("source_id must be 3 to 64 lowercase letters, digits, dashes or underscores")
    allowed = {t for g in r["types"].values() for t in g}
    if meta["source_type"] not in allowed:
        p.append(f"source_type must be one of {sorted(allowed)}")
    u = urlsplit(str(meta["url"]))
    host = (u.hostname or "").lower()
    if u.scheme != "https":
        p.append("url must be https")
    elif not any(host == h or host.endswith("." + h) for h in r["allowed_hosts"]):
        p.append("url is not on an allowed host (config/knowledge_sources.yaml)")
    if not DATE.match(str(meta["published"])):
        p.append("published must be YYYY, YYYY-MM or YYYY-MM-DD")
    if not FULL_DATE.match(str(meta["retrieved_on"])):
        p.append("retrieved_on must be YYYY-MM-DD")
    if meta["source_type"] in r["types"]["terminology"] and not str(meta.get("version") or "").strip():
        p.append("a terminology standard needs a version")
    f = Path(str(meta["file"]))
    f = f if f.is_absolute() or base is None else base / f
    if not f.is_file():
        p.append("the file does not exist")
    return p


# ---------------------------------------------------------------- splitting into passages
def chunk(text: str) -> list[tuple[str, str]]:
    """(section heading, passage) pairs: split at headings, then at paragraph breaks into passages of roughly 150 words."""
    out: list[tuple[str, str]] = []
    section, buf, words = "", [], 0

    def flush():
        nonlocal buf, words
        body = " ".join(buf).strip()
        if len(body) >= 20:
            out.append((section, body))
        buf, words = [], 0

    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            flush()
            section = block.lstrip("# ").strip().splitlines()[0]
            rest = "\n".join(block.splitlines()[1:]).strip()
            block = rest
            if not block:
                continue
        n = len(block.split())
        if words and words + n > MAX_WORDS:
            flush()
        buf.append(" ".join(block.split()))
        words += n
        if words >= TARGET_WORDS:
            flush()
    flush()
    return out


# ---------------------------------------------------------------- embeddings (optional)
class EmbedError(Exception):
    pass


def embed_enabled() -> bool:
    return bool(setting("PRANA_EMBED_URL") and setting("PRANA_EMBED_KEY") and setting("PRANA_EMBED_MODEL"))


def embed(texts: list[str], timeout: float = 30.0) -> list[list[float]]:
    """Vectors from an OpenAI-style /embeddings endpoint. Raises EmbedError. https is required unless the address is local."""
    if not embed_enabled():
        raise EmbedError("no embeddings endpoint is set up")
    base = setting("PRANA_EMBED_URL").rstrip("/")
    u = urlsplit(base)
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")):
        raise EmbedError("the embeddings address must be https")
    req = urllib.request.Request(base + "/embeddings", data=json.dumps({"model": setting("PRANA_EMBED_MODEL"), "input": texts}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {setting('PRANA_EMBED_KEY')}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310  (the address comes from the server's own settings)
            data = sorted(json.loads(r.read().decode())["data"], key=lambda d: d["index"])
        vecs = [[float(x) for x in d["embedding"]] for d in data]
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        raise EmbedError(type(e).__name__) from None
    if len(vecs) != len(texts) or len({len(v) for v in vecs}) != 1:
        raise EmbedError("unexpected reply")
    return vecs


# ---------------------------------------------------------------- ingestion
def _read_manifest(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}
    return list(doc.get("sources") or [])


def ingest(manifest: Path | None = None) -> list[dict]:
    """Ingest every approved entry of the manifest. One report row per entry: ingested, unchanged, or rejected with the reasons. Never partial."""
    path = Path(manifest or DEFAULT_MANIFEST)
    if not path.is_file():
        return [{"source_id": None, "status": "no_manifest", "problems": [f"{path.name} not found"]}]
    init()
    report = []
    for meta in _read_manifest(path):
        sid = str(meta.get("source_id") or "?")
        problems = validate_source(meta, path.parent)
        if problems:
            report.append({"source_id": sid, "status": "rejected", "problems": problems})
            continue
        f = Path(meta["file"])
        f = f if f.is_absolute() else path.parent / f
        raw = f.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        with db.engine().begin() as con:
            old = con.execute(select(sources.c.content_sha256).where(sources.c.source_id == sid)).scalar()
        if old == sha:
            report.append({"source_id": sid, "status": "unchanged"})
            continue
        parts = chunk(raw.decode("utf-8"))
        if not parts:
            report.append({"source_id": sid, "status": "rejected", "problems": ["the file has no usable text"]})
            continue
        vecs, model, note = [None] * len(parts), None, None
        if embed_enabled():
            try:
                vecs = [v for i in range(0, len(parts), 32) for v in embed([t for _, t in parts[i:i + 32]])]
                model = setting("PRANA_EMBED_MODEL")
            except EmbedError as e:
                note = f"embeddings skipped ({e}); keyword retrieval only for this source"
                log.warning("Knowledge embeddings skipped for %s (%s)", sid, e)
        with db.engine().begin() as con:   # one transaction: a source is replaced whole or not at all
            con.execute(delete(passages).where(passages.c.source_id == sid))
            con.execute(delete(sources).where(sources.c.source_id == sid))
            con.execute(insert(sources).values(source_id=sid, title=meta["title"], publisher=meta["publisher"], source_type=meta["source_type"], url=meta["url"],
                                               published=str(meta["published"]), version=str(meta["version"]) if meta.get("version") else None, license=meta["license"],
                                               retrieved_on=str(meta["retrieved_on"]), approved_by=meta["approved_by"], content_sha256=sha))
            con.execute(insert(passages), [{"passage_id": f"{sid}#{i}", "source_id": sid, "ordinal": i, "section": s, "text": t, "embedding": v, "embed_model": model}
                                           for i, ((s, t), v) in enumerate(zip(parts, vecs))])
        report.append({"source_id": sid, "status": "ingested", "passages": len(parts), "embedded": model is not None, **({"note": note} if note else {})})
    return report


# ---------------------------------------------------------------- retrieval
KEEP_WITH_DIGITS = {"hba1c", "spo2", "b12", "t3", "t4", "co2"}   # test names that contain a digit but carry no patient information


def safe_query(text: str) -> str:
    """The only form of a query that may leave the server: plain words. Any word with a digit is dropped (values, dates, identifiers) unless it is a known test name."""
    out = []
    for tok in re.split(r"[\s,;:()\[\]]+", str(text or "")):
        core = tok.strip(".%-/")
        if not core:
            continue
        if any(c.isdigit() for c in core):
            if core.lower() in KEEP_WITH_DIGITS:
                out.append(core)
        elif re.fullmatch(r"[A-Za-z][A-Za-z'\-/]*", core):
            out.append(core)
    return " ".join(out)[:200]


def query_for(facts: dict, limit: int = 8) -> str:
    """A query built from measure and trend names only (no values, no dates, no identifiers)."""
    names = [m["measure"] for m in facts.get("trends", []) if m.get("measure")] + [m["name"] for m in facts.get("measures", []) if m.get("name")]
    seen, out = set(), []
    for n in names:
        n = safe_query(n)
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return ", ".join(out[:limit])


def _tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP and len(t) > 1]


def _load() -> list[dict]:
    """All passages with their source details, cached until a source changes."""
    with db.engine().connect() as con:
        stamp = tuple(con.execute(select(sources.c.source_id, sources.c.content_sha256).order_by(sources.c.source_id)).all())
        if stamp == _INDEX["stamp"]:
            return _INDEX["rows"]
        rows = []
        q = select(passages, sources).join(sources, sources.c.source_id == passages.c.source_id).order_by(passages.c.source_id, passages.c.ordinal)
        for r in con.execute(q).mappings():
            rows.append({"passage_id": r["passage_id"], "title": r["title"], "source": r["publisher"], "url": r["url"], "published": r["published"], "version": r["version"],
                         "source_type": r["source_type"], "section": r["section"], "passage": r["text"], "tokens": Counter(_tokens(r["text"] + " " + (r["section"] or ""))),
                         "embedding": (np.asarray(r["embedding"], dtype=float) if r["embedding"] else None)})
    with _LOCK:
        _INDEX.update(stamp=stamp, rows=rows)
    return rows


def _bm25(rows: list[dict], q: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(rows)
    lens = [sum(r["tokens"].values()) for r in rows]
    avg = (sum(lens) / n) or 1.0
    scores = [0.0] * n
    for term in set(q):
        df = sum(1 for r in rows if term in r["tokens"])
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for i, r in enumerate(rows):
            tf = r["tokens"].get(term, 0)
            if tf:
                scores[i] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * lens[i] / avg))
    return scores


def retrieve(query: str, k: int = 4, group: str = "guidance") -> dict:
    """The best passages for a query. {"mode": "none" | "keyword" | "hybrid", "results": [...]}. Never raises, and never returns a passage that was not ingested."""
    allowed = set(kinds(group))
    q = safe_query(query)
    try:
        rows = [r for r in _load() if r["source_type"] in allowed]
    except Exception as e:  # noqa: BLE001  (e.g. the tables do not exist yet: an empty knowledge base, not an error)
        log.info("Knowledge base not available (%s)", type(e).__name__)
        return {"mode": "none", "results": []}
    qt = _tokens(q)
    if not rows or not qt:
        return {"mode": "none", "results": []}
    lex = _bm25(rows, qt)
    order = {i: 1 / (60 + rank) for rank, i in enumerate(sorted((i for i, s in enumerate(lex) if s > 0), key=lambda i: -lex[i]))}
    mode, cos = "keyword", {}
    if embed_enabled() and any(r["embedding"] is not None for r in rows):
        try:
            qv = np.asarray(embed([q])[0], dtype=float)
            for i, r in enumerate(rows):
                if r["embedding"] is not None and r["embedding"].shape == qv.shape:
                    c = float(qv @ r["embedding"] / ((np.linalg.norm(qv) * np.linalg.norm(r["embedding"])) or 1.0))
                    if c >= MIN_COSINE:
                        cos[i] = c
            for rank, i in enumerate(sorted(cos, key=lambda i: -cos[i])):
                order[i] = order.get(i, 0) + 1 / (60 + rank)
            mode = "hybrid"
        except EmbedError as e:
            log.warning("Embeddings unavailable for this query (%s); using keyword retrieval", e)
    best = sorted(order, key=lambda i: -order[i])[:k]
    results = [{**{x: rows[i][x] for x in ("passage_id", "title", "source", "url", "published", "version", "source_type", "section", "passage")},
                "score": round(order[i], 4), "use": "terminology_only" if rows[i]["source_type"] in kinds("terminology") else "clinical_guidance"} for i in best]
    return {"mode": mode, "results": results}


def lookup_terms(query: str, k: int = 3) -> dict:
    """Passages from terminology standards only (what a term or code means). Never to be treated as clinical guidance."""
    return retrieve(query, k=k, group="terminology")


def references_for_model(results: list[dict]) -> list[dict]:
    """The references the AI may cite, built only from retrieved passages."""
    return [{"title": r["title"], "source": r["source"], "url": r["url"], "published": r["published"], "passage": r["passage"]} for r in results]


# ---------------------------------------------------------------- reference validation
def validate_reference(ref: dict) -> str | None:
    """None if this reference is exactly an ingested source and, if it quotes a passage, that passage really is in it. Otherwise the reason."""
    try:
        with db.engine().connect() as con:
            src = con.execute(select(sources).where(sources.c.url == ref.get("url"), sources.c.title == ref.get("title"))).mappings().first()
            if not src:
                return "this reference is not in the knowledge base"
            if ref.get("passage"):
                want = " ".join(str(ref["passage"]).split())
                have = [" ".join(t.split()) for t in con.execute(select(passages.c.text).where(passages.c.source_id == src["source_id"])).scalars()]
                if not any(want in h for h in have):
                    return "the quoted passage is not in that source"
    except Exception as e:  # noqa: BLE001
        return f"the knowledge base could not be read ({type(e).__name__})"
    return None


def validate_references(refs: list[dict]) -> tuple[list[dict], list[str]]:
    ok, bad = [], []
    for r in refs:
        why = validate_reference(r)
        (bad.append(f"{r.get('title', '?')}: {why}") if why else ok.append(r))
    return ok, bad


def stats() -> dict:
    """What is in the knowledge base (for the Analytics page and status checks). No passage text."""
    try:
        with db.engine().connect() as con:
            rows = con.execute(select(sources.c.source_id, sources.c.title, sources.c.publisher, sources.c.source_type, sources.c.url, sources.c.published,
                                      sources.c.version, sources.c.license, sources.c.retrieved_on, sources.c.approved_by)).mappings().all()
            n = con.execute(select(func.count()).select_from(passages)).scalar()
            embedded = con.execute(select(func.count()).select_from(passages).where(passages.c.embedding.is_not(None))).scalar()
    except Exception:  # noqa: BLE001
        return {"sources": [], "passages": 0, "embedded": 0, "mode": "none"}
    return {"sources": [dict(r) for r in rows], "passages": n, "embedded": embedded,
            "mode": "none" if not n else ("hybrid" if embed_enabled() and embedded else "keyword")}
