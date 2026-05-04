from __future__ import annotations
import argparse
from datetime import datetime
from pathlib import Path
import json
import pandas as pd
from risk_modules.utils import load_config, ensure_dirs, setup_logger, risk_level_from_score
from risk_modules import db
from risk_modules.rule_score import compute_all_base_scores
from risk_modules.graph_score import compute_graph_scores
from risk_modules.labeling import import_labels_csv
from risk_modules.ml import train_lightgbm, predict_scores
from risk_modules.evaluate import basic_distribution, evaluate_with_labels

ROOT = Path(__file__).resolve().parent


def get_all(engine):
    n = db.fetch_df(engine, "SELECT * FROM nodes")
    e = db.fetch_df(engine, "SELECT * FROM edges")
    rs = db.fetch_df(engine, "SELECT * FROM risk_scores")
    return n, e, rs


def has_enough_labels(engine, cfg):
    l = db.fetch_df(engine, "SELECT LabelValue FROM node_labels WHERE LabelValue IN (0,1)")
    pos = int((l["LabelValue"] == 1).sum()) if len(l) else 0
    neg = int((l["LabelValue"] == 0).sum()) if len(l) else 0
    total = len(l)
    lim = cfg["ml"]
    return pos >= lim["min_positive_samples"] and neg >= lim["min_negative_samples"] and total >= lim["min_total_samples"], pos, neg, total


def cmd_init(engine, cfg, logger):
    ensure_dirs(ROOT, cfg)
    db.init_tables(engine)
    for t in ["nodes", "edges"]:
        c = db.fetch_df(engine, "SELECT COUNT(*) c FROM information_schema.tables WHERE table_schema=:s AND table_name=:t", {"s": cfg["database"]["database"], "t": t}).iloc[0]["c"]
        if c == 0:
            raise RuntimeError(f"缺少表 {t}")
    logger.info("init 完成")


def cmd_score_rule(engine, cfg, logger, resume=False, reset=False):
    nodes = db.fetch_df(engine, "SELECT * FROM nodes")
    if reset:
        with engine.begin() as conn:
            conn.exec_driver_sql("UPDATE risk_scores SET BaseRiskScore=NULL,TopReason=NULL,RuleScoredAt=NULL")
    if resume:
        done = set(db.fetch_df(engine, "SELECT NodeId FROM risk_scores WHERE BaseRiskScore IS NOT NULL")["NodeId"].tolist())
        nodes = nodes[~nodes["Id"].isin(done)]
    out = compute_all_base_scores(nodes, cfg)
    now = datetime.now()
    rows = [{"NodeId": int(r.Id), "Label": str(r.Label), "Type": str(r.Type), "BaseRiskScore": float(r.BaseRiskScore), "GraphRiskScore": None, "RuleGraphScore": None, "MLRiskScore": None, "FinalRiskScore": None, "RiskLevelPred": None, "ScoreMode": None, "TopReason": r.TopReason, "RuleScoredAt": now, "GraphScoredAt": None, "MLScoredAt": None} for r in out.itertuples()]
    db.upsert_risk_scores(engine, rows)
    logger.info(f"score-rule 完成 {len(rows)}")


def cmd_score_graph(engine, cfg, logger, resume=False, reset=False):
    nodes = db.fetch_df(engine, "SELECT n.*, r.BaseRiskScore FROM nodes n LEFT JOIN risk_scores r ON n.Id=r.NodeId")
    edges = db.fetch_df(engine, "SELECT * FROM edges")
    if reset:
        with engine.begin() as conn:
            conn.exec_driver_sql("UPDATE risk_scores SET GraphRiskScore=NULL,RuleGraphScore=NULL,FinalRiskScore=NULL,RiskLevelPred=NULL,GraphScoredAt=NULL")
    skip = set()
    if resume:
        skip = set(db.fetch_df(engine, "SELECT NodeId FROM risk_scores WHERE GraphRiskScore IS NOT NULL")["NodeId"].tolist())
    gm = compute_graph_scores(nodes[["Id", "BaseRiskScore"]].fillna(0), edges, cfg)
    now = datetime.now()
    rows = []
    for r in nodes.itertuples():
        if r.Id in skip:
            continue
        g = float(gm.get(r.Id, 0))
        b = float(r.BaseRiskScore or 0)
        rg = min(b + g, 100)
        fs = rg
        rows.append({"NodeId": int(r.Id), "Label": str(r.Label), "Type": str(r.Type), "BaseRiskScore": b, "GraphRiskScore": g, "RuleGraphScore": rg, "MLRiskScore": None, "FinalRiskScore": fs, "RiskLevelPred": risk_level_from_score(fs), "ScoreMode": "rule_graph_only", "TopReason": None, "RuleScoredAt": None, "GraphScoredAt": now, "MLScoredAt": None})
    db.upsert_risk_scores(engine, rows)
    logger.info(f"score-graph 完成 {len(rows)}")


def cmd_train_ml(engine, cfg, logger, force=False, resume=False):
    md = ROOT / cfg["runtime"]["model_dir"]
    if resume and all((md / f).exists() for f in ["risk_lgbm_model.pkl", "feature_columns.json", "train_report.json"]):
        logger.info("模型完整，跳过训练")
        return
    n, e, r = get_all(engine)
    l = db.fetch_df(engine, "SELECT * FROM node_labels")
    _, rep = train_lightgbm(n, e, r, l, md, cfg, force=force)
    logger.info(json.dumps(rep, ensure_ascii=False))


def cmd_predict_ml(engine, cfg, logger, resume=False, reset=False):
    n, e, r = get_all(engine)
    md = ROOT / cfg["runtime"]["model_dir"]
    import joblib
    m = joblib.load(md / "risk_lgbm_model.pkl")
    scores = predict_scores(m, n, e, r, md)
    wg = cfg["ml"]["rule_graph_weight_initial"]
    wm = cfg["ml"]["ml_weight_initial"]
    now = datetime.now()
    if reset:
        with engine.begin() as conn:
            conn.exec_driver_sql("UPDATE risk_scores SET MLRiskScore=NULL,FinalRiskScore=RuleGraphScore,ScoreMode='rule_graph_only',MLScoredAt=NULL")
    existing = db.fetch_df(engine, "SELECT NodeId,MLScoredAt FROM risk_scores")
    skip = set(existing[existing.MLScoredAt.notna()].NodeId.tolist()) if resume else set()
    rmap = r.set_index("NodeId") if len(r) > 0 else pd.DataFrame()
    rows = []
    for i, row in n.iterrows():
        nid = int(row["Id"])
        if nid in skip:
            continue
        rg = float(rmap.loc[nid, "RuleGraphScore"]) if nid in rmap.index else 0
        ml = float(scores[i])
        fs = min(wg * rg + wm * ml, 100)
        rows.append({"NodeId": nid, "Label": str(row["Label"]), "Type": str(row["Type"]), "BaseRiskScore": None, "GraphRiskScore": None, "RuleGraphScore": rg, "MLRiskScore": ml, "FinalRiskScore": fs, "RiskLevelPred": risk_level_from_score(fs), "ScoreMode": "rule_graph_ml", "TopReason": None, "RuleScoredAt": None, "GraphScoredAt": None, "MLScoredAt": now})
    db.upsert_risk_scores(engine, rows)
    logger.info(f"predict-ml 完成 {len(rows)}")


def cmd_export_labeling(engine, cfg, logger, args):
    q = "SELECT r.*, n.PortraitScore,n.RiskLevel,n.Keyword,n.Title,n.Country,n.Province,n.City,n.Isp,n.Asn,n.SceneType,n.IcpLicense,n.SslCertStatus FROM risk_scores r JOIN nodes n ON r.NodeId=n.Id"
    df = db.fetch_df(engine, q).drop_duplicates("NodeId")
    out = pd.concat([
        df[df.Type == "Domain"].sort_values("FinalRiskScore", ascending=False).head(args.top_domain),
        df[df.Type == "IP"].sort_values("FinalRiskScore", ascending=False).head(args.top_ip),
        df[(df.FinalRiskScore >= 60) & (df.FinalRiskScore < 80)].sample(min(args.mid, len(df[(df.FinalRiskScore >= 60) & (df.FinalRiskScore < 80)])), random_state=42),
        df[df.FinalRiskScore < 60].sample(min(args.low, len(df[df.FinalRiskScore < 60])), random_state=42),
        df.sample(min(args.random, len(df)), random_state=42),
    ]).drop_duplicates("NodeId")
    for c in ["LabelValue", "Evidence", "Remark"]:
        out[c] = ""
    p = ROOT / cfg["runtime"]["export_dir"] / f"labeling_samples_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    out[["NodeId", "Label", "Type", "FinalRiskScore", "RiskLevelPred", "BaseRiskScore", "GraphRiskScore", "RuleGraphScore", "PortraitScore", "RiskLevel", "Keyword", "Title", "Country", "Province", "City", "Isp", "Asn", "SceneType", "IcpLicense", "SslCertStatus", "TopReason", "LabelValue", "Evidence", "Remark"]].to_csv(p, index=False, encoding="utf-8-sig")
    logger.info(f"导出 {p}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    for n in ["score-rule", "score-graph", "score-initial", "predict-ml", "learn-and-score", "full"]:
        p = sub.add_parser(n)
        p.add_argument("--batch-size", type=int, default=5000)
        p.add_argument("--resume", action="store_true")
        p.add_argument("--reset", action="store_true")
    p = sub.add_parser("export-labeling")
    p.add_argument("--top-domain", type=int, default=300)
    p.add_argument("--top-ip", type=int, default=100)
    p.add_argument("--mid", type=int, default=200)
    p.add_argument("--low", type=int, default=300)
    p.add_argument("--random", type=int, default=200)
    p = sub.add_parser("import-labels")
    p.add_argument("--file", required=True)
    p = sub.add_parser("train-ml")
    p.add_argument("--force", action="store_true")
    p.add_argument("--resume", action="store_true")
    sub.add_parser("evaluate")
    p = sub.add_parser("export-results")
    p.add_argument("--top", type=int, default=1000)

    args = ap.parse_args()
    cfg = load_config(ROOT / "config.yaml")
    ensure_dirs(ROOT, cfg)
    logger = setup_logger(ROOT / cfg["runtime"]["log_dir"])
    eng = db.make_engine(cfg)
    run_name = f"{args.cmd}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    db.log_pipeline_run(eng, run_name, args.cmd, "running", "started")

    try:
        if args.cmd == "init":
            cmd_init(eng, cfg, logger)
        elif args.cmd == "score-rule":
            cmd_score_rule(eng, cfg, logger, args.resume, args.reset)
        elif args.cmd == "score-graph":
            cmd_score_graph(eng, cfg, logger, args.resume, args.reset)
        elif args.cmd == "score-initial":
            cmd_init(eng, cfg, logger)
            cmd_score_rule(eng, cfg, logger, True, False)
            cmd_score_graph(eng, cfg, logger, True, False)
        elif args.cmd == "export-labeling":
            cmd_export_labeling(eng, cfg, logger, args)
        elif args.cmd == "import-labels":
            rows, total, err = import_labels_csv(Path(args.file))
            sql = """INSERT INTO node_labels(NodeId,Label,Type,LabelValue,Evidence,Remark) VALUES (:NodeId,:Label,:Type,:LabelValue,:Evidence,:Remark) ON DUPLICATE KEY UPDATE Label=VALUES(Label),Type=VALUES(Type),LabelValue=VALUES(LabelValue),Evidence=VALUES(Evidence),Remark=VALUES(Remark)"""
            with eng.begin() as c:
                c.exec_driver_sql(sql, rows)
            logger.info(f"总行={total}, 成功={len(rows)}, 错误={err}")
        elif args.cmd == "train-ml":
            cmd_train_ml(eng, cfg, logger, force=args.force, resume=args.resume)
        elif args.cmd == "predict-ml":
            cmd_predict_ml(eng, cfg, logger, resume=args.resume, reset=args.reset)
        elif args.cmd == "learn-and-score":
            cmd_train_ml(eng, cfg, logger, force=False, resume=args.resume)
            cmd_predict_ml(eng, cfg, logger, resume=args.resume, reset=args.reset)
            rs = db.fetch_df(eng, "SELECT * FROM risk_scores")
            lbl = db.fetch_df(eng, "SELECT NodeId,LabelValue FROM node_labels WHERE LabelValue IN (0,1)")
            logger.info(json.dumps(basic_distribution(rs), ensure_ascii=False) if len(lbl) == 0 else json.dumps(evaluate_with_labels(rs.merge(lbl, on='NodeId', how='inner')), ensure_ascii=False))
        elif args.cmd == "full":
            cmd_init(eng, cfg, logger)
            cmd_score_rule(eng, cfg, logger, resume=True, reset=False)
            cmd_score_graph(eng, cfg, logger, resume=True, reset=False)
            enough, pos, neg, total = has_enough_labels(eng, cfg)
            if enough:
                cmd_train_ml(eng, cfg, logger, force=False, resume=False)
                cmd_predict_ml(eng, cfg, logger, resume=True, reset=False)
                rs = db.fetch_df(eng, "SELECT * FROM risk_scores")
                lbl = db.fetch_df(eng, "SELECT NodeId,LabelValue FROM node_labels WHERE LabelValue IN (0,1)")
                logger.info(json.dumps(evaluate_with_labels(rs.merge(lbl, on='NodeId', how='inner')), ensure_ascii=False))
            else:
                logger.info(f"当前没有足够人工标签(pos={pos}, neg={neg}, total={total})，只完成规则评分和图传播。请运行 export-labeling 导出样本进行人工标注。")
        elif args.cmd == "evaluate":
            rs = db.fetch_df(eng, "SELECT * FROM risk_scores")
            lbl = db.fetch_df(eng, "SELECT NodeId,LabelValue FROM node_labels WHERE LabelValue IN (0,1)")
            logger.info(json.dumps(basic_distribution(rs), ensure_ascii=False) if len(lbl) == 0 else json.dumps(evaluate_with_labels(rs.merge(lbl, on='NodeId', how='inner')), ensure_ascii=False))
        elif args.cmd == "export-results":
            rs = db.fetch_df(eng, "SELECT NodeId,Label,Type,BaseRiskScore,GraphRiskScore,RuleGraphScore,MLRiskScore,FinalRiskScore,RiskLevelPred,ScoreMode,TopReason FROM risk_scores ORDER BY FinalRiskScore DESC LIMIT :t", {"t": args.top})
            p = ROOT / cfg["runtime"]["export_dir"] / f"final_risk_top{args.top}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            rs.to_csv(p, index=False, encoding="utf-8-sig")
            logger.info(f"导出 {p}")

        db.log_pipeline_run(eng, run_name, args.cmd, "success", "finished")
    except Exception as e:
        db.log_pipeline_run(eng, run_name, args.cmd, "failed", str(e))
        raise


if __name__ == "__main__":
    main()
