from __future__ import annotations
import json
from pathlib import Path
import joblib
import numpy as np
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score
from sklearn.model_selection import train_test_split

from .features import prepare_features
from .utils import atomic_write_json


def _best_f1(y, p):
    best_t, best = 0.5, -1
    for t in np.linspace(0.05, 0.95, 19):
        f = f1_score(y, (p>=t).astype(int), zero_division=0)
        if f > best: best, best_t = f, t
    return best_t, best


def train_lightgbm(nodes_df, edges_df, risk_df, labels_df, model_dir: Path, config, force=False):
    try:
        from lightgbm import LGBMClassifier
    except Exception as e:
        raise RuntimeError("lightgbm 未安装，请先 pip install lightgbm") from e
    labeled = labels_df[labels_df["LabelValue"].isin([0,1])].copy()
    pos = int((labeled["LabelValue"]==1).sum()); neg = int((labeled["LabelValue"]==0).sum())
    total = len(labeled)
    lim = config["ml"]
    if not force and (pos<lim["min_positive_samples"] or neg<lim["min_negative_samples"] or total<lim["min_total_samples"]):
        return None, {"skipped": True, "reason": f"标签不足: pos={pos}, neg={neg}, total={total}"}
    merged = nodes_df.merge(labeled[["NodeId","LabelValue"]], left_on="Id", right_on="NodeId", how="inner")
    _, x = prepare_features(merged, edges_df, risk_df, model_dir / "feature_columns.json", train_mode=True)
    y = merged["LabelValue"].astype(int).values
    x_tr, x_te, y_tr, y_te = train_test_split(x, y, test_size=config["ml"]["test_size"], random_state=config["ml"]["random_state"], stratify=y)
    m = LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, subsample=0.8, colsample_bytree=0.8, class_weight="balanced", random_state=config["ml"]["random_state"])
    m.fit(x_tr, y_tr)
    p = m.predict_proba(x_te)[:,1]
    bt, bf1 = _best_f1(y_te, p)
    report = {
        "total_labeled": total, "positive_count": pos, "negative_count": neg, "positive_rate": pos/max(total,1),
        "roc_auc": float(roc_auc_score(y_te,p)) if len(set(y_te))>1 else None,
        "pr_auc": float(average_precision_score(y_te,p)) if len(set(y_te))>1 else None,
        "f1": float(bf1), "best_threshold": float(bt),
        "precision_at_top_1pct": float(np.mean(y_te[np.argsort(-p)[:max(1,int(len(y_te)*0.01))]])),
        "precision_at_top_5pct": float(np.mean(y_te[np.argsort(-p)[:max(1,int(len(y_te)*0.05))]])),
        "precision_at_top_10pct": float(np.mean(y_te[np.argsort(-p)[:max(1,int(len(y_te)*0.10))]])),
        "feature_importance_top30": sorted([{ "feature":f, "importance":int(i)} for f,i in zip(x.columns,m.feature_importances_)], key=lambda z:z["importance"], reverse=True)[:30]
    }
    tmp = model_dir / "risk_lgbm_model.pkl.tmp"
    joblib.dump(m, tmp)
    tmp.replace(model_dir / "risk_lgbm_model.pkl")
    atomic_write_json(model_dir / "train_report.json", report)
    return m, report


def predict_scores(model, nodes_df, edges_df, risk_df, model_dir: Path):
    _, x = prepare_features(nodes_df, edges_df, risk_df, model_dir / "feature_columns.json", train_mode=False)
    p = model.predict_proba(x)[:,1]
    return p * 100
