"""Reorder short texts by how well they match a question, using OpenRouter's rerank endpoint.

Settings (environment or .env, never in code):
  PRANA_RERANK_KEY    the OpenRouter key (kept private; falls back to nothing, not to the chat key)
  PRANA_RERANK_MODEL  default nvidia/llama-nemotron-rerank-vl-1b-v2:free
  PRANA_RERANK_URL    default https://openrouter.ai/api/v1
The model only orders texts; it writes nothing a patient reads. If it is off or fails, the original order is returned.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from prana.config import setting

log = logging.getLogger("prana.rerank")
DEFAULT_MODEL = "nvidia/llama-nemotron-rerank-vl-1b-v2:free"
DEFAULT_URL = "https://openrouter.ai/api/v1"


def enabled() -> bool:
    return bool(setting("PRANA_RERANK_KEY"))


def rerank(query: str, documents: list[str], top_n: int | None = None, timeout: int = 30) -> list[int]:
    """Indexes of `documents`, best match first. On any problem: the original order."""
    original = list(range(len(documents)))
    if not documents or not enabled():
        return original[:top_n] if top_n else original
    body = {"model": setting("PRANA_RERANK_MODEL", DEFAULT_MODEL), "query": query, "documents": documents}
    if top_n:
        body["top_n"] = top_n
    req = urllib.request.Request(
        setting("PRANA_RERANK_URL", DEFAULT_URL).rstrip("/") + "/rerank", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {setting('PRANA_RERANK_KEY')}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310  (the address comes from the server's own settings)
            results = json.loads(r.read().decode())["results"]
        order = [int(x["index"]) for x in sorted(results, key=lambda x: -x["relevance_score"])]
        if not order or any(i not in original for i in order):
            raise ValueError("unexpected reply")
        return order
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        log.warning("rerank skipped (%s %s)", type(e).__name__, getattr(e, "code", ""))   # never log the key
        return original[:top_n] if top_n else original
