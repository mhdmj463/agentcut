# 视觉认知评测规范

> 状态：草案（P2-0 交付物，P2 第一件事）
> 原则：**先有评测集，再谈模型。** 没有可重复的跑分，不允许宣称「AI 更懂审美」。

## 1. 目标

回答三个问题：

1. 加入视觉向量后，检索是否**显著**优于纯文本？
2. 视觉评分与人工审美判断是否**一致**？
3. 视觉认知是否真的减少了装配阶段的人工纠偏？

## 2. 数据集规模与构成

| 项 | 目标 |
|---|---|
| 镜头数 | 200–500（首期 300 可跑通） |
| 来源项目 | ≥ 6 个，覆盖口播、访谈、Vlog、电商、旅拍、屏幕录制 |
| 查询数 | ≥ 100，四类各 25 |
| 标注人数 | 2 人；20% 重叠用于一致性检验 |
| 划分 | 按**项目**分组切分 train/dev/test，禁止同项目跨集 |

查询四类：

1. 字面物体（「红色咖啡杯」）；
2. 动作（「人物推门进入」）；
3. 场景/氛围（「清晨海边，安静」）；
4. 编辑意图（「适合做开场的大景」）。

## 3. 标注 Rubric

每个镜头标注以下字段：

| 维度 | 类型 | 取值 | 说明 |
|---|---|---|---|
| relevance | 0–3 | 0 不相关 / 3 完全匹配 | 针对具体查询；无查询时跳过 |
| aesthetic | 1–5 | 整数 | 构图、光影、色彩、主体突出度 |
| shotSize | 枚举 | 特写/近景/中景/全景/远景 | 以人物占比与取景范围判断 |
| motion | 枚举 + 强度 | 固定/手持/推/拉/摇/移/跟/升降；0–3 | 强度独立打分 |
| technical | 1–5 | 清晰度/曝光/噪点/抖动综合 | 3 分为可发布下限 |
| usability | 枚举 | usable / marginal / unusable | 附原因标签 |
| continuity | 对象 | 屏幕方向、视线方向、环境、光线 | 供序列级连续性评估 |
| content | 标签集 | 人物/物体/场景/OCR/情绪 | 自由标签 + 受控词表 |

`unusable` 原因至少覆盖：模糊、过曝/欠曝、严重抖动、主体缺失、水印/台标、版权风险。

## 4. 标注流程

1. 自动抽帧：每个镜头取首/中/尾三帧，生成联系表（contact sheet）；
   也可用本地标注工作台 `python -m agentcut serve` → `/annotate` 逐镜头打分；
2. 标注员按 rubric 打分，不参考模型输出；
3. 20% 样本双人标注；
4. 一致性检验：
   - 分类字段 Cohen's κ ≥ 0.6；
   - 序数/连续字段 ICC ≥ 0.7；
   - 不达标先修订 rubric，再重标；
5. 争议样本由第三人裁决，形成 gold 标签；
6. 标注结果入库，版本化（`eval/annotations/v1/`）。

## 5. 数据格式

`eval/annotations/v1/shots.jsonl`：

```json
{
  "shotId": "s_talk44_012",
  "projectId": "talk44",
  "path": "D:/media/talk44.mp4",
  "srcIn": 12.4,
  "srcOut": 15.1,
  "frames": [12.6, 13.7, 14.9],
  "annotations": {
    "aesthetic": 4,
    "shotSize": "中景",
    "motion": { "type": "固定", "intensity": 0 },
    "technical": 4,
    "usability": "usable",
    "continuity": { "screenDirection": "左→右", "eyeline": "右", "setting": "室内", "lighting": "自然光" },
    "content": ["人物", "室内", "说话"]
  },
  "annotator": "A",
  "version": "v1"
}
```

`eval/annotations/v1/queries.jsonl`：

```json
{
  "queryId": "q_007",
  "type": "scene",
  "text": "清晨海边，安静",
  "relevantShots": ["s_trip_003", "s_trip_011"],
  "graded": { "s_trip_003": 3, "s_trip_011": 2 }
}
```

## 6. 指标

### 6.1 检索

| 指标 | 定义 | 对比 |
|---|---|---|
| Recall@10 | 前 10 命中相关镜头比例 | 文本 / 视觉 / 融合 |
| MRR | 首个相关结果排名倒数均值 | 同上 |
| nDCG@10 | 使用分级相关度 | 同上 |
| 可解释率 | 返回结果附带分数维度比例 | 融合路 |

### 6.2 审美

| 指标 | 定义 | 目标 |
|---|---|---|
| SRCC | 模型分数与人工 aesthetic 均值的 Spearman 相关 | 首期 ≥ 0.35 |
| Top-3 一致率 | 模型前三与人工前三重合比例 | ≥ 0.5 |
| 分组偏差 | 按景别/场景分组的 SRCC 差异 | 差异 ≤ 0.2 |

### 6.3 连续性与装配

| 指标 | 定义 | 目标 |
|---|---|---|
| 连续性错误率 | 每 100 个切点中的方向/视线/环境错误数 | 比纯文本基线降 20% |
| 人工纠偏次数 | 2 分钟成片的人工修改次数 | 不高于基线 |
| 候选接受率 | 用户接受的候选 / 展示候选 | ≥ 0.4 |
| 首次出片时间 | 从导入到可预览粗剪 | 记录并持续下降 |

### 6.4 可解释性

- 每个结果必须同时给出七项基础分与视觉维度分；
- 缺失维度显式标注「未启用」，不得伪造；
- 抽样 30 条让用户评价「分数是否帮助理解」，1–5 分，目标 ≥ 4。

## 7. 统计与判定

- 所有指标报告 **95% bootstrap 置信区间**；
- 检索显著性用配对检验（同一查询集比较两路）；
- 融合上线门槛：`Recall@10` 绝对值提升 ≥ 10 个百分点，或相对提升 ≥ 20%；
- 若提升不显著，保留文本检索为主路径，视觉只做重排特征。

## 8. 跑分脚本

已实现（`agentcut/eval/`）：

```
python -m agentcut eval prepare --limit 50
python -m agentcut eval smoke --limit 30
python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --split test --mode keyword
python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --split test --mode text
python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --split test --mode visual
python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --split test --mode fusion
```

计划中（尚未实现）：

```
python -m agentcut eval aesthetic --split test
python -m agentcut eval assembly --cases eval/cases
```

输出：

- `eval/reports/{date}-{mode}.json`；
- 控制台摘要：Recall@10、MRR、nDCG、SRCC、连续性错误率；
- 与上一版对比的 diff，回归下降超过阈值即失败。

## 9. Go / No-Go

进入 P2 模型开发前必须满足：

- [ ] 300 镜头 gold 标注完成，一致性达标；
- [ ] 100 条查询与相关度分级完成；
- [ ] 文本基线可复现；
- [ ] 划分按项目隔离，无泄漏；
- [ ] 跑分脚本能一键出报告；
- [ ] 指标口径写入本文档并由项目所有者确认。

P2 退出必须满足：

- [ ] 融合检索显著优于纯文本；
- [ ] 审美 SRCC 达到首期目标；
- [ ] 连续性错误率下降 ≥ 20%；
- [ ] 所有分数可解释，缺失维度不伪造。

## 10. 风险

| 风险 | 缓解 |
|---|---|
| 标注主观 | 双人 + 一致性检验 + 裁决 |
| 样本偏差 | 多项目、多品类、按项目切分 |
| 过拟合测试集 | 测试集不参与调参，定期换一批 |
| 指标好看但不可用 | 同时看人工纠偏次数与接受率 |
| 模型缺失 | 评测覆盖降级路径，确保纯文本仍可用 |
