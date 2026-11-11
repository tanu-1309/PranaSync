"""Train the explainable risk model from the training table and save it in models/.

    python scripts/build_risk_table.py --raw <folder of workbooks>     # once, makes data/risk/training_table.csv
    python scripts/train_risk_model.py

Also prints an internal check (5-fold, by patient) for the team. These numbers are for development only and are not shown to patients.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prana.risk import model as M  # noqa: E402
from prana.risk.params import AREAS, GROUPS, KEYS  # noqa: E402

table = pd.read_csv(ROOT / "data" / "risk" / "training_table.csv")
rows_all = [{k: v for k, v in r.items() if k in KEYS and pd.notna(v)} for r in table.to_dict("records")]
rng = np.random.default_rng(1)
report: dict = {}
for area in AREAS:
    y = table[f"y_{area}"].to_numpy(int)
    res = {"complete": [], "one_document": {g: [] for g in GROUPS if g != "profile"}}
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=3).split(table, y):
        rows_tr = [rows_all[i] for i in tr]
        aug_rows, aug_y = M.augment(rows_tr, y[tr], 4, rng)
        b = M._fit(area, aug_rows, aug_y)
        test = [rows_all[i] for i in te]
        res["complete"].append(roc_auc_score(y[te], M._score(b, area, test)))
        for g in res["one_document"]:                       # profile + this one document only
            only = [{k: v for k, v in r.items() if M.group(k) in ("profile", g)} for r in test]
            res["one_document"][g].append(roc_auc_score(y[te], M._score(b, area, only)))
    report[area] = {"complete": round(float(np.mean(res["complete"])), 3), "profile_plus_one_document": {g: round(float(np.mean(v)), 3) for g, v in res["one_document"].items()}}
print(json.dumps(report, indent=1))

bundle = M.train(table)
bundle["card"]["development_check"] = report
bundle["card"]["note"] = "Development check only (AUC, 5-fold by patient). Not shown to patients. Labels are recorded diagnoses/treatments, not future outcomes."
M.save(bundle)
print("saved to", M.MODEL_DIR)
for a, c in bundle["card"]["areas"].items():
    print(a, "prevalence", c["prevalence"], "cuts", c["cut_moderate"], c["cut_higher"], "top", sorted(c["importance"], key=c["importance"].get, reverse=True)[:5])
