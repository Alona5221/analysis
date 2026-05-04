from __future__ import annotations
from pathlib import Path
import pandas as pd


def validate_label_value(v):
    if pd.isna(v) or str(v).strip()=="":
        return None
    if str(v).strip() in ["0","1"]:
        return int(str(v).strip())
    raise ValueError("LabelValue must be 0/1/empty")


def import_labels_csv(path: Path):
    df = pd.read_csv(path)
    required = ["NodeId","Label","Type","LabelValue"]
    miss = [c for c in required if c not in df.columns]
    if miss:
        raise ValueError(f"CSV 缺少字段: {miss}")
    ok, err = [], 0
    for _, r in df.iterrows():
        try:
            ok.append({
                "NodeId": int(r["NodeId"]), "Label": str(r["Label"]), "Type": str(r["Type"]),
                "LabelValue": validate_label_value(r["LabelValue"]), "Evidence": r.get("Evidence"), "Remark": r.get("Remark")
            })
        except Exception:
            err += 1
    return ok, len(df), err
