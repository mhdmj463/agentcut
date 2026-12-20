# 0.1 发布质量门槛（客观优先）

> 2026-12-20 ｜ 替代方案见 `docs/annotation-single-annotator.md`

## 1. 门槛由什么组成

`exe` 发布前的质量结论（`.agentcut/eval/release/release-report.json`）只看可重复的客观项：

| 项 | 来源 | 判定 |
|---|---|---|
| 公开评测集 | `eval/public/suite.json`（24 条） | 条数 ≥10、覆盖标签齐全 |
| 基线质量门 | `eval/public/baseline.json` 的 `report.gate` | 各指标达到冻结阈值 |
| 构建与导出完整性 | CI（构建、打包、冒烟、回归脚本） | 全部通过 |

## 2. 为什么主观标注不算门槛

两轮实测结果（20 镜头，间隔 19.9h / 24.2h）：

| 字段 | 第一轮 | 第二轮（补判据后） |
|---|---|---|
| shotSize κ | 0.470 | 0.342 |
| usability κ | 0.314 | 0.385 |
| aesthetic ICC | 0.704 | 0.564 |
| technical ICC | 0.464 | 0.327 |

补了判据锚点反而更差，且第一轮本身是在锚点之前标的，两轮不在同一把尺子上。
结论：**同一个人隔天给 5 档主观分，不足以支撑发布门槛**。

同时发现自动判定也不可信：E4-3 的景别规则法在这批游戏素材上
`face_ratio` 全为 0，40/40 判成「全景」；人工-机器一致率仅 0.225。
所以也不能拿「人工 vs 机器」当替代门槛。

## 3. 标注数据的定位

- `eval/annotations/shots.s1.jsonl` / `shots.s2.jsonl` 保留，作为**参考数据**
  与后续算法回归的对照，报告中标注 `annotations.reference = true`；
- 报告新增 `subjective.calibrated = false`，写明未校准原因；
- 发布说明（`docs/releases/*.md`）必须如实写出「主观质量未校准」，
  不允许改写成「已通过人工验收」。

## 4. E4-3 修复记录（2026-12-20）

景别与置信度两处已修：

1. **景别改为「主体占画框高度」**：优先 Haar 人脸框；无人脸时用
   `StaticSaliencyFineGrained` 显著性图 + Otsu + 最大连通域外接框估计主体，
   覆盖过大（>90% 画框）视为无主体。分档 0.70/0.45/0.20，与人工判据一致。
   实测 47 个真实镜头：特写 5、近景 10、中景 14、全景 18（此前 40/40 全景）；
   `shot_size_src` 记录 face/saliency/fallback 便于审计。
2. **置信度只给适用字段**：无台词的 script、未实现的 styleEmbedding、
   无音轨的 audio 不再写低分，而是不出现；结构在无台词时仍由镜头切分确定。
   公开评测集 `lowConfidenceRatio` 0.667 → 0.000，release 套件 0.5 → 0.0。

回归：`scripts/test_e4_shot_size.py`（分档、显著性回退、置信度语义、老库迁移）。

**注意**：景别规则变了，评测集 profile 必须重建（
`python scripts/build_public_eval.py --refresh`、
`python scripts/build_release_eval.py --clean --no-asr`），否则参考分布还是旧规则。

## 5. 仍存在的缺口

1. **quality 与技术分相关性低**（Spearman 0.174）：quality 只衡量清晰度/曝光，
   不衡量构图与可用性；而人工技术分本身自一致性也只有 0.327，暂不作校准目标；
2. **主观基准**：有条件时补第二名标注员做双人一致性（κ≥0.6），
   在此之前不把主观分写进任何发布结论。

## 6. 变更记录

- 2026-12-20：单人自一致性移出 gate，改为参考；新增 `subjective` 声明。
- 2026-12-20：E4-3 景别与置信度修复，`lowConfidenceRatio` 归零，基线门通过。
