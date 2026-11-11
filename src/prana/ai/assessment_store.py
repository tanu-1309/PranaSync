"""Stores the medical AI's validated assessments, one per patient, task and model provider, until the inputs change.

Its own table, so the existing `narratives` table and its records are untouched. A result is reused only if the cache key still matches. The key covers the model
that wrote it (provider, name, version), the patient's facts, the knowledge base, the prompt version and the safety settings, so a Nemotron result can never be
returned as a MedGemma result, and a new model, new documents or a changed rule always trigger a fresh generation.
"""
from __future__ import annotations

import json
import threading

from sqlalchemy import Column, MetaData, String, Table, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from prana.data import db

smeta = MetaData()
assessments = Table(
    "ai_assessments", smeta,
    Column("patient_id", String(32), primary_key=True), Column("task", String(40), primary_key=True), Column("provider", String(20), primary_key=True),
    Column("cache_key", String(40), nullable=False), Column("model_name", String(120)), Column("model_version", String(60)),
    Column("status", String(12), nullable=False), Column("payload", db.JSONT, nullable=False), Column("created_at", db.TS, server_default=func.now()))


_ready: set = set()
_init_lock = threading.Lock()


def init() -> None:
    """Create the table once per database if it is missing. Existing tables and rows are never touched. Safe if two requests arrive together."""
    eng = db.engine()
    ident = eng.url.render_as_string(hide_password=True)
    if ident in _ready:
        return
    with _init_lock:
        try:
            smeta.create_all(eng)
        except Exception:  # noqa: BLE001  (another process may have created it a moment ago)
            smeta.create_all(eng)
        _ready.add(ident)


def get(pid: str, task: str, provider: str, cache_key: str) -> dict | None:
    try:
        with db.engine().connect() as con:
            row = con.execute(select(assessments.c.payload, assessments.c.cache_key).where(
                assessments.c.patient_id == pid, assessments.c.task == task, assessments.c.provider == provider)).first()
    except Exception:  # noqa: BLE001  (no table yet: nothing stored)
        return None
    if not row or row.cache_key != cache_key:
        return None
    return row.payload if isinstance(row.payload, dict) else json.loads(row.payload)


def put(pid: str, task: str, provider: str, cache_key: str, model_name: str, model_version: str, payload: dict) -> None:
    init()
    clean = json.loads(json.dumps(payload, default=str, allow_nan=False))
    insert = pg_insert if db.engine().dialect.name == "postgresql" else sqlite_insert
    with db.engine().begin() as con:
        stmt = insert(assessments).values(patient_id=pid, task=task, provider=provider, cache_key=cache_key, model_name=model_name[:120], model_version=model_version[:60],
                                          status="ok", payload=clean)
        con.execute(stmt.on_conflict_do_update(index_elements=["patient_id", "task", "provider"], set_={
            "cache_key": stmt.excluded.cache_key, "model_name": stmt.excluded.model_name, "model_version": stmt.excluded.model_version,
            "status": stmt.excluded.status, "payload": stmt.excluded.payload, "created_at": func.now()}))
