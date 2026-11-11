"""Read every training workbook once and save one row per patient: the parameters plus the three recorded answers.

    python scripts/build_risk_table.py --raw <folder with the .xlsx files>
"""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prana.data.loader import list_workbooks, load_workbook  # noqa: E402
from prana.risk.features import from_record, labels_from_record  # noqa: E402


def one(path):
    rec = load_workbook(path)
    return {"patient_id": rec.patient_id, **from_record(rec), **{f"y_{k}": v for k, v in labels_from_record(rec).items()}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "risk" / "training_table.csv"))
    a = ap.parse_args()
    files = list_workbooks(a.raw)
    print(len(files), "workbooks")
    with ProcessPoolExecutor(8) as ex:
        rows = list(ex.map(one, files, chunksize=20))
    df = pd.DataFrame(rows)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    print(df.shape, "->", a.out)
    print(df.filter(like="y_").mean().round(3).to_dict())
    print(df.notna().mean().round(2).to_dict())
