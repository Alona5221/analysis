from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .utils import HIGH_RISK_KEYWORDS, days_from_now, days_to_now

BASE_COLS = ["Type","Source","Keyword","Title","IcpLicense","Country","Province","City","Isp","Asn","RiskLevel","SceneType","IsSafeToScan","CrawlStatus","Registrar","OpenProtect","PortraitScore","SslCertStatus","SslCertType","SslIssuerOrg","SslOcspStatus","SslIsSNI","SslIsCT","SslIsWeak","SslSignatureAlgorithm","SslPublicKeyAlgorithm","WhoisCountry","WhoisProvince","WhoisCity"]


def build_graph_stats(nodes_df, edges_df, score_df):
    stats = pd.DataFrame({"NodeId": nodes_df["Id"]})
    deg = {}
    for rt in ["ResolvesTo","SslCertSan","Subdomain","PlatformRecommend"]:
        t = edges_df[edges_df["RelationType"]==rt]
        c = pd.concat([t["FromNodeId"], t["ToNodeId"]]).value_counts()
        deg[rt]=c
        stats[f"degree_{rt.lower() if rt!='PlatformRecommend' else 'platform_recommend'}"] = stats["NodeId"].map(c).fillna(0)
    total = pd.concat([edges_df["FromNodeId"],edges_df["ToNodeId"]]).value_counts()
    stats["degree_total"] = stats["NodeId"].map(total).fillna(0)
    return stats


def prepare_features(nodes_df, edges_df, risk_df, feature_cols_path: Path | None = None, train_mode=True):
    df = nodes_df.merge(risk_df[["NodeId","BaseRiskScore","GraphRiskScore","RuleGraphScore"]], left_on="Id", right_on="NodeId", how="left")
    gs = build_graph_stats(nodes_df, edges_df, risk_df)
    df = df.merge(gs, left_on="Id", right_on="NodeId", how="left")
    df["title_is_empty"] = df["Title"].isna() | (df["Title"].astype(str).str.strip()=="")
    df["title_len"] = df["Title"].fillna("").astype(str).str.len()
    df["keyword_is_empty"] = df["Keyword"].isna() | (df["Keyword"].astype(str).str.strip()=="")
    df["keyword_len"] = df["Keyword"].fillna("").astype(str).str.len()
    df["title_risk_kw_count"] = df["Title"].fillna("").astype(str).apply(lambda s: sum(1 for k in HIGH_RISK_KEYWORDS if k in s))
    df["keyword_risk_kw_count"] = df["Keyword"].fillna("").astype(str).apply(lambda s: sum(1 for k in HIGH_RISK_KEYWORDS if k in s))
    df["label_len"] = df["Label"].fillna("").astype(str).str.len()
    df["label_has_digit"] = df["Label"].fillna("").astype(str).str.contains(r"\d").astype(int)
    df["label_has_hyphen"] = df["Label"].fillna("").astype(str).str.contains("-").astype(int)
    df["label_dot_count"] = df["Label"].fillna("").astype(str).str.count(r"\.")
    df["whois_created_days_ago"] = df["WhoisCreatedDate"].apply(days_from_now)
    df["whois_expire_days_to"] = df["WhoisExpireDate"].apply(days_to_now)
    df["ssl_valid_to_days_to"] = df["SslValidTo"].apply(days_to_now)
    use_cols = BASE_COLS + ["BaseRiskScore","GraphRiskScore","RuleGraphScore","degree_total","degree_resolvesto","degree_sslcertsan","degree_subdomain","degree_platform_recommend","title_is_empty","title_len","keyword_is_empty","keyword_len","title_risk_kw_count","keyword_risk_kw_count","label_len","label_has_digit","label_has_hyphen","label_dot_count","whois_created_days_ago","whois_expire_days_to","ssl_valid_to_days_to"]
    use_cols = [c for c in use_cols if c in df.columns]
    x = df[use_cols].copy()
    obj_cols = x.select_dtypes(include=["object", "string", "bool"]).columns.tolist()
    x[obj_cols] = x[obj_cols].fillna("__MISSING__").astype(str)
    x = pd.get_dummies(x, columns=obj_cols, dummy_na=False)
    if train_mode:
        cols = x.columns.tolist()
        feature_cols_path.write_text(json.dumps(cols, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        cols = json.loads(feature_cols_path.read_text(encoding="utf-8"))
        for c in cols:
            if c not in x.columns:
                x[c] = 0
        x = x[cols]
    return df, x.fillna(-999)
