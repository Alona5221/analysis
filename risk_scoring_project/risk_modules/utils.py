from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import yaml

HIGH_RISK_KEYWORDS = [
    "博彩", "赌博", "彩票", "棋牌", "真人", "体育投注", "现金网", "六合彩", "开奖", "娱乐城", "投注", "赔率", "百家乐", "老虎机", "电竞竞猜",
]


def load_config(path: str | Path = "config.yaml") -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def ensure_dirs(project_root: Path, config: dict[str, Any]) -> None:
    for p in [
        project_root / "artifacts",
        project_root / config["runtime"]["log_dir"],
        project_root / config["runtime"]["export_dir"],
        project_root / config["runtime"]["model_dir"],
        project_root / "artifacts/checkpoints",
    ]:
        p.mkdir(parents=True, exist_ok=True)


def setup_logger(log_dir: Path, name: str = "risk_pipeline") -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    day = datetime.now().strftime("%Y%m%d")
    log_file = log_dir / f"risk_pipeline_{day}.log"
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers = []
    fh = logging.FileHandler(log_file, encoding="utf-8")
    sh = logging.StreamHandler()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh.setFormatter(fmt)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return default
        return float(v)
    except Exception:
        return default


def safe_int(v: Any, default: Optional[int] = None) -> Optional[int]:
    try:
        if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
            return default
        return int(float(v))
    except Exception:
        return default


def is_empty(v: Any) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == ""


def safe_parse_date(v: Any) -> Optional[datetime]:
    if is_empty(v):
        return None
    try:
        ts = pd.to_datetime(v, errors="coerce", utc=True)
        if pd.isna(ts):
            return None
        return ts.to_pydatetime().astimezone(timezone.utc).replace(tzinfo=None)
    except Exception:
        return None


def days_from_now(v: Any) -> Optional[int]:
    d = safe_parse_date(v)
    if d is None:
        return None
    return (datetime.utcnow() - d).days


def days_to_now(v: Any) -> Optional[int]:
    d = safe_parse_date(v)
    if d is None:
        return None
    return (d - datetime.utcnow()).days


def risk_level_from_score(score: float) -> str:
    if score >= 80:
        return "高"
    if score >= 70:
        return "中"
    if score >= 60:
        return "低"
    return "无"


def atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(path)
