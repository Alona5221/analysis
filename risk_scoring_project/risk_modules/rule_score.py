from __future__ import annotations

import pandas as pd
from .utils import HIGH_RISK_KEYWORDS, days_from_now, days_to_now, is_empty, safe_int


def _contains_any(text, kws):
    s = str(text or "").lower()
    return [k for k in kws if k.lower() in s]


def compute_base_score(row, config):
    reasons = []
    score = 0
    ps = safe_int(row.get("PortraitScore"), None)
    if ps is not None:
        if ps >= 80: score += 35; reasons.append(f"PortraitScore={ps}(+35)")
        elif ps >= 70: score += 25; reasons.append(f"PortraitScore={ps}(+25)")
        elif ps >= 60: score += 15; reasons.append(f"PortraitScore={ps}(+15)")
    rl_map = {"高":30, "中":20, "低":10, "无":0}
    rl = str(row.get("RiskLevel") or "").strip()
    if rl in rl_map and rl_map[rl] > 0:
        score += rl_map[rl]; reasons.append(f"RiskLevel={rl}(+{rl_map[rl]})")
    rt_score = 0
    if "RiskTag" in row.index and not is_empty(row.get("RiskTag")):
        t = str(row.get("RiskTag")).lower()
        tags = [("tor",25),("brute_force",22),("scan",18),("vpn",16),("proxy",15),("idc sec_dial",15),("idc",8),("数据中心",8)]
        for k,v in tags:
            if k in t: rt_score += v
        rt_score = min(rt_score,35)
        if rt_score>0: reasons.append(f"RiskTag(+{rt_score})")
    score += rt_score
    ck = 0
    km = _contains_any(row.get("Keyword"), HIGH_RISK_KEYWORDS)
    tm = _contains_any(row.get("Title"), HIGH_RISK_KEYWORDS)
    if km: ck += 15; reasons.append(f"Keyword命中{km[0]}(+15)")
    if tm: ck += 15; reasons.append(f"Title命中{tm[0]}(+15)")
    score += min(ck,25)
    infra = 0
    if any(x in str(row.get("SceneType") or "").lower() for x in ["数据中心","idc","机房","hosting","datacenter"]): infra += 8
    if any(x in str((row.get("Isp") or "") + " " + (row.get("Asn") or "")).lower() for x in ["proxy","vpn","tor","hosting","cloud","anonymous","代理","秒拨"]): infra += 5
    infra = min(infra,15)
    if infra>0: reasons.append(f"Infra(+{infra})")
    score += infra
    ws = 0
    if str(row.get("Type") or "") == "Domain" and is_empty(row.get("IcpLicense")): ws += 3
    created_days = days_from_now(row.get("WhoisCreatedDate"))
    if created_days is not None and created_days < 30: ws += 10
    elif created_days is not None and created_days < 180: ws += 6
    exp_days = days_to_now(row.get("WhoisExpireDate"))
    if exp_days is not None and exp_days < 30: ws += 4
    if safe_int(row.get("OpenProtect"),0) == 1: ws += 3
    if safe_int(row.get("SslIsWeak"),0) == 1: ws += 8
    scs = str(row.get("SslCertStatus") or "").lower()
    if any(x in scs for x in ["异常","过期","invalid","expired","revoked"]): ws += 8
    valid_to_days = days_to_now(row.get("SslValidTo"))
    if valid_to_days is not None and valid_to_days < 0: ws += 6
    ws = min(ws,20)
    if ws>0: reasons.append(f"WhoisSSL(+{ws})")
    score += ws
    base = min(score, config["scoring"].get("max_base_score",85))
    return base, "; ".join(reasons)


def compute_all_base_scores(nodes_df: pd.DataFrame, config):
    out = nodes_df.copy()
    vals = out.apply(lambda r: compute_base_score(r, config), axis=1)
    out["BaseRiskScore"] = [v[0] for v in vals]
    out["TopReason"] = [v[1] for v in vals]
    return out
