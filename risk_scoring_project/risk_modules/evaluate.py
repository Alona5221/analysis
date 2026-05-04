from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score


def _best_threshold_and_f1(y_true: np.ndarray, scores_0_100: np.ndarray):
    best_t = 50.0
    best_f1 = -1.0
    for t in np.arange(0, 101, 1):
        pred = (scores_0_100 >= t).astype(int)
        f1 = f1_score(y_true, pred, zero_division=0)
        if f1 > best_f1:
            best_f1 = float(f1)
            best_t = float(t)
    return best_t, best_f1


def _topk_metrics(y_true: np.ndarray, scores_0_100: np.ndarray, k_pct: float):
    n = len(y_true)
    k = max(1, int(np.ceil(n * k_pct)))
    idx = np.argsort(-scores_0_100)[:k]
    top_pos = int(np.sum(y_true[idx] == 1))
    total_pos = int(np.sum(y_true == 1))
    precision = top_pos / k if k > 0 else None
    recall = top_pos / total_pos if total_pos > 0 else None
    return precision, recall, k


def evaluate_group(df: pd.DataFrame):
    out = {
        "labeled_count": int(len(df)),
        "positive_count": int((df["LabelValue"] == 1).sum()),
        "negative_count": int((df["LabelValue"] == 0).sum()),
    }
    out["positive_rate"] = out["positive_count"] / max(out["labeled_count"], 1)
    if len(df) == 0:
        out["warning"] = "无有效样本"
        return out

    y = df["LabelValue"].astype(int).values
    scores = df["EvalScore"].fillna(0).astype(float).values

    bt, bf1 = _best_threshold_and_f1(y, scores)
    out["best_threshold"] = bt
    out["F1"] = bf1

    for pct, name in [(0.01, "1pct"), (0.05, "5pct"), (0.10, "10pct")]:
        p, r, k = _topk_metrics(y, scores, pct)
        out[f"Precision@Top{name}"] = p
        out[f"Recall@Top{name}"] = r
        out[f"TopK_{name}"] = k

    if len(np.unique(y)) < 2 or len(df) < 20:
        out["ROC-AUC"] = None
        out["PR-AUC"] = None
        out["warning"] = "样本太少或仅单一类别，跳过 ROC-AUC/PR-AUC"
    else:
        prob = scores / 100.0
        out["ROC-AUC"] = float(roc_auc_score(y, prob))
        out["PR-AUC"] = float(average_precision_score(y, prob))
    return out


def evaluate_with_labels(df: pd.DataFrame):
    d = df.copy()
    d["EvalScore"] = d["FinalRiskScore"]
    d.loc[d["EvalScore"].isna(), "EvalScore"] = d.loc[d["EvalScore"].isna(), "RuleGraphScore"]

    return {
        "overall": evaluate_group(d),
        "domain_only": evaluate_group(d[d["Type"] == "Domain"]),
        "ip_only": evaluate_group(d[d["Type"] == "IP"]),
    }


def basic_distribution(df: pd.DataFrame):
    score_bins = pd.cut(df["FinalRiskScore"].fillna(-1), bins=[-2, 0, 20, 40, 60, 80, 100], include_lowest=True)
    top20 = df.sort_values("FinalRiskScore", ascending=False).head(20)[["NodeId", "Label", "Type", "FinalRiskScore", "RiskLevelPred", "ScoreMode"]]
    return {
        "overall": df["RiskLevelPred"].value_counts(dropna=False).to_dict(),
        "domain": df[df["Type"] == "Domain"]["RiskLevelPred"].value_counts(dropna=False).to_dict(),
        "ip": df[df["Type"] == "IP"]["RiskLevelPred"].value_counts(dropna=False).to_dict(),
        "final_score_distribution": score_bins.value_counts(dropna=False).sort_index().astype(int).to_dict(),
        "top20_high_risk": top20.to_dict(orient="records"),
    }
