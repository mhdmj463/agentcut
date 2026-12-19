# AgentCut 公开评测集（P5-3）

本目录是**可公开复现**的评测集：素材全部有许可证登记并以 SHA256 冻结，
跑分脚本与发布说明同口径；人工标注部分必须由真人完成，未达标会明确
记为未通过。

## 快速开始

```bash
# 一键跑分（复用已有素材，约 10 秒）
python eval/public/run.py

# 机器可读
python eval/public/run.py --json

# 重新生成片段与评测集（片段由脚本创建，无需联网）
python eval/public/run.py --refresh

# CI：未达标时退出码 3
python eval/public/run.py --strict
```

产物：

| 文件 | 说明 |
|---|---|
| `assets/clips/*.mp4` | 24 条合成片段（talk 8 / broll 8 / vertical 8） |
| `assets.json` | 素材登记：license、author、时长、SHA256 |
| `suite.json`、`profiles/`、`truth/`、`human/` | 评测集（复用 `agentcut/eval/cases.py`） |
| `baseline.json` | 首轮基线（阈值快照） |
| `annotations/shots.{A,B,todo}.jsonl` | 双人标注模板（24 个镜头） |
| `annotations/stills/`、`contact_sheet.html` | 剧照与联系表 |
| `report.json` | 本次跑分（指标 + 素材核验 + 标注进度 + verdict） |
| `scorecard.md` | 人读分数卡 |

## 素材授权

- 默认素材由 `agentcut/eval/public.py` 用 FFmpeg 生成，许可证
  **CC0-1.0**，作者登记为 `AgentCut contributors`；
- 使用自有素材时，先按 `assets.json` 的字段登记 `license`、`author` 与
  `sha256`，再重跑 `run.py`；`verify_assets` 会核对文件是否被改动；
- **不要**把未授权素材放进本目录或提交 PR。

## 指标口径

与 `agentcut/eval/quality.py` 完全一致（阈值版本 `2026.12-p4.5`）：

| 组 | 指标 | 目标 |
|---|---|---|
| reference | roleRecall | ≥ 0.8 |
| reference | pacingDistance | ≤ 0.2 |
| reference | shotSizeL1 | ≤ 0.15 |
| reference | styleCosine | ≥ 0.75 |
| reference | lowConfidenceRatio | ≤ 0.2 |

合成片段无台词、无风格向量，`styleCosine` 会 skipped、
`lowConfidenceRatio` 会失败——这是**已知且预期**的：本评测集用于验证
评分链路可复现，不代表模型准确率。

## 人工标注

目标：**≥ 20 个双人可比镜头**，分类字段 Cohen's κ ≥ 0.6、评分类
ICC(2,1) ≥ 0.7。

```bash
# 1) 启动标注工作台（工程根目录）
python -m agentcut serve --port 8765
# 浏览器打开 http://127.0.0.1:8765/annotate
# 分别选择 shots.A.jsonl 与 shots.B.jsonl，由两名标注员独立完成

# 2) 校验
python -m agentcut eval validate --file shots.A.jsonl

# 3) 一致性报告
python -m agentcut eval agreement --a shots.A.jsonl --b shots.B.jsonl `
  --json --out annotations/agreement.json
```

字段含义见 `eval/rubric.md`。标注不可由程序代填：`run.py` 只统计
`annotations/*.jsonl` 中真人填写且字段完整的记录。

## 当前状态

| 项 | 值 |
|---|---|
| 素材 | 24 条，CC0-1.0，SHA256 全部核验通过 |
| 评测 case | 24 |
| 基线门 | 未通过（仅 `lowConfidenceRatio`，预期） |
| 人工标注 | A 0 / B 0，可比 0/20（待真人补齐） |

完整结论与原因见 `scorecard.md`、`report.json`。
