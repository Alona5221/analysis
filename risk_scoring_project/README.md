# 域名/IP 风险评分与机器学习校准系统

本项目用于对 `Domain/IP` 节点进行分阶段风险评分，并在有人工标注后进行 LightGBM 校准，输出最终风险分。

---

## 1. 项目功能

- 基于节点字段计算规则基础分 `BaseRiskScore`。
- 基于图关系传播计算 `GraphRiskScore`。
- 合成 `RuleGraphScore`。
- 导出人工标注样本 CSV。
- 导入标注到 `node_labels`。
- 使用人工标签训练 LightGBM。
- 对全量节点输出 `MLRiskScore`。
- 融合得到 `FinalRiskScore` 和 `RiskLevelPred`。
- 结果写入 `risk_scores`，不改动原始 `nodes/edges`。

> 关键说明：
>
> - **没有人工标签时，只能输出规则 + 图传播分（`rule_graph_only`）**。
> - **导入人工标签后，才会训练 LightGBM 并输出 `MLRiskScore`**。

---

## 2. 数据库要求

数据库（默认 `realdata`）中需已存在原始表：

1. `nodes`：节点属性表（Domain/IP）。
2. `edges`：节点关系边表。

### 2.1 nodes 字段要求

**必需字段**：

- `Id`
- `Label`
- `Type`（取值：`Domain` / `IP`）

**强烈建议存在的评分字段**：

- `RiskLevel` `PortraitScore` `Keyword` `Title`
- `Country` `Province` `City` `Isp` `Asn` `SceneType`
- `IcpLicense` `WhoisCreatedDate` `WhoisExpireDate` `OpenProtect`
- `SslCertStatus` `SslValidTo` `SslIsWeak`

**可选字段**：

- `Source` `CrawlStatus` `Registrar`
- `SslCertType` `SslIssuerOrg` `SslOcspStatus` `SslIsSNI` `SslIsCT`
- `SslSignatureAlgorithm` `SslPublicKeyAlgorithm`
- `WhoisCountry` `WhoisProvince` `WhoisCity` `RiskTag` 等

说明：除 `Id/Label/Type` 外，其他字段缺失或为空时应跳过对应规则/特征，不中断流程。`NULL` 表示未知或未获取，不能直接视为恶意或安全。`RiskTag` 不存在时跳过 RiskTagRisk。

### 2.2 edges 字段要求（必需）

- `FromNodeId`
- `ToNodeId`
- `RelationType`

当前支持 RelationType：

- `ResolvesTo`
- `SslCertSan`
- `Subdomain`
- `PlatformRecommend`

未知 RelationType 默认忽略，不应导致程序崩溃。

### 2.3 写入原则

- 程序**不会修改** `nodes` 和 `edges`。
- 评分写入 `risk_scores`。
- 人工标注写入 `node_labels`。
- 运行状态表为 `pipeline_runs`（init 自动创建）。

---

## 3. 自动创建的数据表

执行：

```bash
python risk_pipeline.py init
```

会自动创建以下表：

### 3.1 risk_scores

用途：保存规则分、图分、机器学习分和最终分。

主要字段：

- `NodeId`：对应 `nodes.Id`
- `Label`
- `Type`（Domain/IP）
- `BaseRiskScore`
- `GraphRiskScore`
- `RuleGraphScore`
- `MLRiskScore`（LightGBM 恶意概率映射到 0-100）
- `FinalRiskScore`
- `RiskLevelPred`
- `ScoreMode`
- `TopReason`
- `RuleScoredAt`
- `GraphScoredAt`
- `MLScoredAt`

`ScoreMode`：

- `rule_graph_only`：仅规则+图传播
- `rule_graph_ml`：已完成 ML 校准融合

### 3.2 node_labels

用途：保存人工标注。

主要字段：

- `NodeId`
- `Label`
- `Type`
- `LabelValue`
- `LabelSource`
- `Evidence`
- `Remark`
- `LabeledBy`
- `LabeledAt`

`LabelValue` 含义：

- `1`：人工确认恶意
- `0`：人工确认正常
- 空值/NULL：证据不足，不参与训练

### 3.3 pipeline_runs

用途：记录命令运行状态和审计信息（RunName/Stage/Status/StartedAt/FinishedAt/ProcessedCount/Message）。当前断点续跑主要依赖 risk_scores 字段，pipeline_runs 作为辅助记录与后续扩展。

---

## 4. 安装与配置

```bash
pip install -r requirements.txt
```

编辑 `config.yaml`（默认连接 XAMPP MySQL）：

- host: `127.0.0.1`
- port: `3306`
- user: `root`
- password: `""`
- database: `realdata`
- charset: `utf8mb4`

---

## 5. 命令总览

当前代码支持以下命令：

- `init`：创建目录与结果表，检查 `nodes/edges`。
- `score-rule`：计算规则基础分。
- `score-graph`：计算图传播分并合成规则图分。
- `score-initial`：等价执行 `init + score-rule --resume + score-graph --resume`。
- `export-labeling`：导出人工标注样本 CSV。
- `import-labels`：导入人工标注 CSV 到 `node_labels`。
- `train-ml`：训练 LightGBM。
- `predict-ml`：全量 ML 预测并融合最终分。
- `learn-and-score`：执行 `train-ml + predict-ml + evaluate`。
- `full`：执行完整自动流程（含标签充足判断）。
- `evaluate`：输出分布或带标签评估。
- `export-results`：导出最终高风险结果 CSV。

---

## 6. 推荐完整运行流程（首次）

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 修改配置
# 编辑 config.yaml，确认 MySQL 连接信息

# 3. 初始化表和目录
python risk_pipeline.py init

# 4. 执行规则评分和图传播
python risk_pipeline.py score-initial --batch-size 5000

# 5. 导出待人工标注样本
python risk_pipeline.py export-labeling --top-domain 300 --top-ip 100 --mid 200 --low 300 --random 200

# 6. 人工填写 CSV 中 LabelValue / Evidence / Remark

# 7. 导入人工标注结果
python risk_pipeline.py import-labels --file artifacts/exports/xxx_labeled.csv

# 8. 训练 LightGBM + 全量机器学习评分
python risk_pipeline.py learn-and-score --batch-size 5000

# 9. 查看评估
python risk_pipeline.py evaluate

# 10. 导出最终高风险结果
python risk_pipeline.py export-results --top 1000
```

说明：

- 第一次没有人工标签时，建议先跑到 `export-labeling`。
- 人工标注导入后，再跑 `learn-and-score`。
- 标签不足时，`train-ml` 默认不会训练（可 `--force` 仅作测试）。

---

## 7. 常用参数说明

- `--batch-size`：每批处理数量（默认 5000）。
- `--resume`：断点续跑，跳过已完成记录。
- `--reset`：重算该阶段结果。
- `--force`：`train-ml` 样本不足仍训练（测试用途）。
- `--top-domain`：导出待标注高风险 Domain 数量。
- `--top-ip`：导出待标注高风险 IP 数量。
- `--mid`：导出中风险区间样本数。
- `--low`：导出低风险样本数。
- `--random`：导出全局随机样本数。
- `--file`：标注 CSV 路径。
- `--top`：导出最终结果条数。

---

## 8. 风险等级划分

`RiskLevelPred` 按 `FinalRiskScore`：

- `FinalRiskScore >= 80`：高
- `70 <= FinalRiskScore < 80`：中
- `60 <= FinalRiskScore < 70`：低
- `FinalRiskScore < 60`：无

分数融合：

- 无 ML：`FinalRiskScore = RuleGraphScore`，`ScoreMode = rule_graph_only`
- 有 ML：`FinalRiskScore = rule_graph_weight * RuleGraphScore + ml_weight * MLRiskScore`，`ScoreMode = rule_graph_ml`

默认权重来自 `config.yaml`：

- `rule_graph_weight_initial = 0.60`
- `ml_weight_initial = 0.40`

---

## 9. 人工标注 CSV 填写说明

`export-labeling` 生成 CSV 后：

### 9.1 只需要填写的列

- `LabelValue`
- `Evidence`
- `Remark`

### 9.2 不要修改的关键列

- `NodeId`
- `Label`
- `Type`

### 9.3 LabelValue 规则

- `1`：确认恶意
- `0`：确认正常
- 留空：证据不足，不参与训练

### 9.4 Evidence 示例

- 页面标题含博彩内容；
- VirusTotal / 情报平台标记恶意；
- 同证书关联多个已确认恶意域名；
- 企业官网且备案信息一致，判定正常；
- 证据不足，暂不判断。

### 9.5 标注注意事项

- 不要仅凭字段为空、境外 IP、IDC、无备案、单条弱关联就判恶意。
- 证据不足时留空，不要强行填 0/1。
- Domain 与 IP 逻辑应区分；IP 不能因共享单个恶意域名就直接判恶意。

---

## 10. LightGBM 训练条件

默认门槛（`config.yaml`）：

- 恶意样本数 `>= 100`
- 正常样本数 `>= 100`
- 总有效样本数 `>= 300`

不满足时，`train-ml` 默认跳过训练并提示补充标注。

可用于测试流程：

```bash
python risk_pipeline.py train-ml --force
```

> 注意：`--force` 仅用于实验/联调，小样本模型不稳定。

---

## 11. evaluate 行为与指标说明

### 11.1 无人工标签

`evaluate` 输出：

- Overall 风险等级分布
- Domain 风险等级分布
- IP 风险等级分布
- FinalRiskScore 分布
- Top20 高风险节点列表

### 11.2 有人工标签

只使用 `node_labels.LabelValue in (0,1)` 的样本，并分三组输出：

- `overall`（全部有标签）
- `domain_only`（Type=Domain）
- `ip_only`（Type=IP）

每组输出：

- `labeled_count`
- `positive_count`
- `negative_count`
- `positive_rate`
- `ROC-AUC`
- `PR-AUC`
- `F1`（基于 best_threshold）
- `best_threshold`（0~100 搜索）
- `Precision@Top1%` / `Top5%` / `Top10%`
- `Recall@Top1%` / `Top5%` / `Top10%`

评估分优先使用 `FinalRiskScore`，若为空则回退 `RuleGraphScore`。
样本太少或仅单一类别时，`ROC-AUC/PR-AUC` 会跳过并给出 warning。

---

## 12. 断点续跑与重算说明

- `score-rule --resume`：跳过 `risk_scores.BaseRiskScore` 非空节点。
- `score-graph --resume`：跳过 `risk_scores.GraphRiskScore` 非空节点。
- `predict-ml --resume`：跳过 `risk_scores.MLScoredAt` 非空节点。
- `train-ml --resume`：若 `risk_lgbm_model.pkl + feature_columns.json + train_report.json` 均存在则跳过，否则重训。

`--reset` 作用：

- `score-rule --reset`：清空规则分相关字段后重算。
- `score-graph --reset`：清空图分/规则图分/最终分后重算图传播。
- `predict-ml --reset`：清空 ML 分并先恢复 `FinalRiskScore=RuleGraphScore`，再重算 ML 融合。

> 不宣称 LightGBM 可从某一棵树中间恢复训练；中断后重新训练。

---

## 13. 输出结果说明

### 13.1 数据库表

- `risk_scores`：最终评分与模式。
- `node_labels`：人工标注。
- `pipeline_runs`：运行状态记录。

### 13.2 文件目录

- `artifacts/exports`：标注样本与最终结果 CSV。
- `artifacts/models`：模型与训练报告。
- `artifacts/logs`：日志。
- `artifacts/checkpoints`：预留断点状态目录。

### 13.3 常见输出文件

- `labeling_samples_YYYYMMDD_HHMMSS.csv`
- `final_risk_top1000_YYYYMMDD_HHMMSS.csv`
- `risk_lgbm_model.pkl`
- `feature_columns.json`
- `train_report.json`

---

## 14. 服务器后台运行（tmux / nohup）

推荐优先使用 `tmux`。

### 14.1 tmux

```bash
tmux new -s riskrun
python risk_pipeline.py score-initial --batch-size 5000

# 按 Ctrl+B，然后按 D 退出会话，程序继续运行
tmux attach -t riskrun
```

### 14.2 nohup

```bash
nohup python risk_pipeline.py score-initial --batch-size 5000 > artifacts/logs/score_initial.log 2>&1 &
tail -f artifacts/logs/score_initial.log
ps aux | grep risk_pipeline
```

说明：

- 程序运行在服务器进程中；只要服务器不断电/进程不被杀，本机休眠不影响。
- 建议使用 tmux 管理长任务。

---

## 15. full 命令说明

`python risk_pipeline.py full --batch-size 5000`

逻辑：

1. `init`
2. `score-rule --resume`
3. `score-graph --resume`
4. 检查 `node_labels` 是否满足训练门槛
5. 满足则执行：`train-ml` -> `predict-ml` -> `evaluate`
6. 不满足则跳过 ML，并提示先做 `export-labeling` 标注

---

## 16. FAQ

### Q1: 为什么 `MLRiskScore` 为空？
未导入有效人工标签，或尚未执行 `train-ml/predict-ml`。

### Q2: 为什么 `FinalRiskScore` 等于 `RuleGraphScore`？
当前是 `rule_graph_only`（未进行 ML 校准）。

### Q3: 为什么 `train-ml` 提示样本不足？
`LabelValue=0/1` 样本未达门槛。继续标注，或用 `--force` 仅测试流程。

### Q4: 中断后如何继续？
对对应命令使用 `--resume`。

### Q5: 如何重新计算规则分/图传播分？
使用 `score-rule --reset` / `score-graph --reset`。

### Q6: 如何查看最高风险节点？
运行：

```bash
python risk_pipeline.py export-results --top 1000
```

或直接查询 `risk_scores` 按 `FinalRiskScore DESC`。

### Q7: 为什么不能把 `RiskLevel` / `PortraitScore` 直接当人工标签？
它们是输入特征或外部画像，不是人工真值；直接当标签会让模型“复刻规则”，降低评估可信度。

---

## 17. 快速命令清单

```bash
python risk_pipeline.py init
python risk_pipeline.py score-initial --batch-size 5000
python risk_pipeline.py export-labeling --top-domain 300 --top-ip 100 --mid 200 --low 300 --random 200
python risk_pipeline.py import-labels --file artifacts/exports/xxx_labeled.csv
python risk_pipeline.py learn-and-score --batch-size 5000
python risk_pipeline.py evaluate
python risk_pipeline.py export-results --top 1000
```
