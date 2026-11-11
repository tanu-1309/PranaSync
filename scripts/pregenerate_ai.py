# ruff: noqa: E702
"""Write the AI results for patients ahead of time, so the Analytics page opens instantly instead of waiting minutes for a model.

    python scripts/pregenerate_ai.py --ids PC0001,PC0002        # these patients
    python scripts/pregenerate_ai.py --all                      # every patient in the database (this takes days: see below)
    python scripts/pregenerate_ai.py --all --limit 20           # the first 20 patients
    python scripts/pregenerate_ai.py --ids PC0159 --no-summary  # only MedGemma's insights

It writes the same stored results the page would (table ai_assessments), so a later visit finds them ready. A result that already exists is skipped, so you can stop the
script at any time (Ctrl+C or closing the window) and run it again later: it carries on where it stopped.

How long: MedGemma runs on this computer and takes about 4 to 12 minutes per patient without a GPU, so 900 patients is days of running, not hours. The Nemotron summary uses
OpenRouter's free tier, which has a daily request limit; when it says "too many requests" three times in a row, the script stops writing summaries for this run and carries on
with the insights, and you can run it again tomorrow to fill in the summaries.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import select  # noqa: E402

from prana.ai import analytics_ai, narrative  # noqa: E402
from prana.api.analytics import build_analytics  # noqa: E402
from prana.data import db  # noqa: E402

LIMIT_WORDS = ("too many requests", "rate limit", "receiving too many")


def _home(pid, payload):
    """The Home page text (headline, overview, cards). Stored the same way the page stores it, so the next visit is instant."""
    from prana.ai.facts import build_facts
    had = db.get_narrative(pid, narrative.facts_hash(build_facts(payload))) is not None
    r = narrative.narrative_for(pid, payload)
    return {"status": "ok" if r.get("available") else "failed", "cached": had, "message": r.get("reason")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--no-insights", action="store_true")
    ap.add_argument("--no-home", action="store_true", help="skip the Home page text")
    a = ap.parse_args()
    if a.all:
        with db.engine().connect() as con:
            ids = [r[0] for r in con.execute(select(db.records.c.patient_id).order_by(db.records.c.patient_id))]
    else:
        ids = [x.strip() for x in a.ids.split(",") if x.strip()]
    guest = "PC0159"        # the sample record that guests see goes first
    if guest in ids:
        ids = [guest] + [i for i in ids if i != guest]
    if a.limit:
        ids = ids[:a.limit]
    if not ids:
        print("Give --ids PC0001,PC0002 or --all"); return 2
    summaries_on, limit_hits, started, done_new, patients_new, failures = not a.no_summary, 0, time.time(), 0, 0, []
    print(f"{len(ids)} patients. Stop any time with Ctrl+C; run it again to carry on.", flush=True)
    try:
        for n, pid in enumerate(ids, start=1):
            payload = db.get_record(pid)
            if payload is None:
                print(f"[{n}/{len(ids)}] {pid}: no stored record, skipped", flush=True); continue
            stats = build_analytics(payload)
            jobs, wrote = [], False
            if not a.no_home:
                jobs.append(("home text", lambda: _home(pid, payload)))
            if summaries_on:
                jobs.append(("summary", lambda: analytics_ai.summarize(pid, stats)))
            if not a.no_insights:
                jobs.append(("insights", lambda: analytics_ai.insights(pid, payload, stats)))
            for name, fn in jobs:
                t = time.time()
                r = fn()
                took = round(time.time() - t)
                note = ""
                if r["status"] == "ok" and not r.get("cached"):
                    done_new += 1
                    wrote = True
                elif r["status"] != "ok":
                    msg = str(r.get("message") or "")
                    note = f" | {msg[:110]}"
                    failures.append((pid, name))
                    if name == "summary" and any(w in msg.lower() for w in LIMIT_WORDS):
                        limit_hits += 1
                        if limit_hits >= 3:
                            summaries_on = False
                            print("The summary service says it is out of requests. No more summaries in this run; carrying on with the insights.", flush=True)
                    elif name == "summary":
                        limit_hits = 0
                else:
                    limit_hits = 0 if name == "summary" else limit_hits
                eta = ""
                if name == jobs[-1][0] and wrote and patients_new + 1:
                    per = (time.time() - started) / (patients_new + 1)          # seconds per patient that needed new results
                    eta = f" | about {round(per * (len(ids) - n) / 3600, 1)} h left at this pace"
                print(f"[{n}/{len(ids)}] {pid} {name}: {r['status']}{' (already stored)' if r.get('cached') else ''} in {took} s{note}{eta if name == jobs[-1][0] else ''}", flush=True)
            if wrote:
                patients_new += 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to carry on.", flush=True)
    print(f"Finished this run: {done_new} new results, {len(failures)} not written.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
