"""Write the stored AI results to a readable file you can open in VS Code.

    python scripts/export_ai_results.py                 # all stored results -> exports/ai_results.md
    python scripts/export_ai_results.py --ids PC0003    # only these patients
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import text  # noqa: E402

from prana.data import db  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    a = ap.parse_args()
    ids = [x.strip() for x in a.ids.split(",") if x.strip()]
    sql = "select patient_id, task, provider, model_name, status, created_at, payload from ai_assessments"
    params = {}
    if ids:
        sql += " where patient_id = any(:ids)"
        params["ids"] = ids
    sql += " order by patient_id, task"
    with db.engine().connect() as con:
        rows = con.execute(text(sql), params).fetchall()
    out = ROOT / "exports"
    out.mkdir(exist_ok=True)
    lines = [f"# Stored AI results ({len(rows)} rows)\n"]
    for pid, task, provider, model, status, created, payload in rows:
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                pass
        lines += [f"## {pid} · {task}", f"- provider: {provider}  ·  model: {model}  ·  status: {status}  ·  written: {created:%Y-%m-%d %H:%M}", "",
                  "```json", json.dumps(payload, indent=2, ensure_ascii=False, default=str), "```", ""]
    (out / "ai_results.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {len(rows)} rows to {out / 'ai_results.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
