from __future__ import annotations

from typing import Iterable
import pandas as pd
from sqlalchemy import create_engine, text


def make_engine(cfg: dict):
    db = cfg["database"]
    url = f"mysql+pymysql://{db['user']}:{db['password']}@{db['host']}:{db['port']}/{db['database']}?charset={db['charset']}"
    return create_engine(url, pool_pre_ping=True)


def init_tables(engine):
    ddl = [
        """CREATE TABLE IF NOT EXISTS risk_scores (Id BIGINT AUTO_INCREMENT PRIMARY KEY, NodeId BIGINT NOT NULL, Label VARCHAR(255) NOT NULL, Type VARCHAR(32) NOT NULL, BaseRiskScore DOUBLE NULL, GraphRiskScore DOUBLE NULL, RuleGraphScore DOUBLE NULL, MLRiskScore DOUBLE NULL, FinalRiskScore DOUBLE NULL, RiskLevelPred VARCHAR(32) NULL, ScoreMode VARCHAR(32) NULL, TopReason TEXT NULL, RuleScoredAt DATETIME NULL, GraphScoredAt DATETIME NULL, MLScoredAt DATETIME NULL, RiskUpdatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, UNIQUE KEY uk_node_id (NodeId), INDEX idx_type (Type), INDEX idx_final_score (FinalRiskScore), INDEX idx_rule_score (RuleGraphScore), INDEX idx_score_mode (ScoreMode)) DEFAULT CHARSET=utf8mb4;""",
        """CREATE TABLE IF NOT EXISTS node_labels (NodeId BIGINT NOT NULL PRIMARY KEY, Label VARCHAR(255) NOT NULL, Type VARCHAR(32) NOT NULL, LabelValue TINYINT NULL, LabelSource VARCHAR(128) NULL, Evidence TEXT NULL, Remark TEXT NULL, LabeledBy VARCHAR(64) NULL, LabeledAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, UpdatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, INDEX idx_label_value (LabelValue), INDEX idx_type (Type), INDEX idx_labeled_at (LabeledAt)) DEFAULT CHARSET=utf8mb4;""",
        """CREATE TABLE IF NOT EXISTS pipeline_runs (Id BIGINT AUTO_INCREMENT PRIMARY KEY, RunName VARCHAR(128) NOT NULL, Stage VARCHAR(64) NOT NULL, Status VARCHAR(32) NOT NULL, StartedAt DATETIME NULL, FinishedAt DATETIME NULL, LastNodeId BIGINT NULL, ProcessedCount BIGINT DEFAULT 0, Message TEXT NULL, UpdatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, INDEX idx_stage_status (Stage, Status), INDEX idx_updated_at (UpdatedAt)) DEFAULT CHARSET=utf8mb4;""",
    ]
    with engine.begin() as conn:
        for q in ddl:
            conn.execute(text(q))


def fetch_df(engine, sql: str, params=None):
    return pd.read_sql(text(sql), engine, params=params)


def upsert_risk_scores(engine, rows: list[dict]):
    if not rows:
        return
    sql = text("""
    INSERT INTO risk_scores (NodeId,Label,Type,BaseRiskScore,GraphRiskScore,RuleGraphScore,MLRiskScore,FinalRiskScore,RiskLevelPred,ScoreMode,TopReason,RuleScoredAt,GraphScoredAt,MLScoredAt)
    VALUES (:NodeId,:Label,:Type,:BaseRiskScore,:GraphRiskScore,:RuleGraphScore,:MLRiskScore,:FinalRiskScore,:RiskLevelPred,:ScoreMode,:TopReason,:RuleScoredAt,:GraphScoredAt,:MLScoredAt)
    ON DUPLICATE KEY UPDATE
      Label=VALUES(Label), Type=VALUES(Type), BaseRiskScore=COALESCE(VALUES(BaseRiskScore),BaseRiskScore), GraphRiskScore=COALESCE(VALUES(GraphRiskScore),GraphRiskScore), RuleGraphScore=COALESCE(VALUES(RuleGraphScore),RuleGraphScore), MLRiskScore=COALESCE(VALUES(MLRiskScore),MLRiskScore), FinalRiskScore=COALESCE(VALUES(FinalRiskScore),FinalRiskScore), RiskLevelPred=COALESCE(VALUES(RiskLevelPred),RiskLevelPred), ScoreMode=COALESCE(VALUES(ScoreMode),ScoreMode), TopReason=COALESCE(VALUES(TopReason),TopReason), RuleScoredAt=COALESCE(VALUES(RuleScoredAt),RuleScoredAt), GraphScoredAt=COALESCE(VALUES(GraphScoredAt),GraphScoredAt), MLScoredAt=COALESCE(VALUES(MLScoredAt),MLScoredAt)
    """)
    with engine.begin() as conn:
        conn.execute(sql, rows)



def log_pipeline_run(engine, run_name: str, stage: str, status: str, message: str = None, processed_count: int = 0, last_node_id: int = None):
    sql = text("""INSERT INTO pipeline_runs (RunName,Stage,Status,StartedAt,FinishedAt,LastNodeId,ProcessedCount,Message) VALUES (:RunName,:Stage,:Status,CASE WHEN :Status='running' THEN NOW() ELSE NULL END,CASE WHEN :Status IN ('success','failed') THEN NOW() ELSE NULL END,:LastNodeId,:ProcessedCount,:Message)""")
    with engine.begin() as conn:
        conn.execute(sql, {"RunName":run_name, "Stage":stage, "Status":status, "LastNodeId":last_node_id, "ProcessedCount":processed_count, "Message":message})
