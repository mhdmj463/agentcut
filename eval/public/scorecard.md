# AgentCut 公开评测分数卡

- 生成时间：2026-12-19T22:02:52
- 阈值版本：2026.12-p4.5（指纹 `4a8010c4c9f1…`）
- 素材：24 条，许可证 CC0-1.0×24
- 覆盖：talk 8、broll 8、vertical 8

**结论：未通过**

未达标原因：

- 基线 reference.lowConfidenceRatio=0.6667 未达 max 0.2
- 人工标注：标注文件不存在

## 基线指标（reference）

| 指标 | 值 | 目标 | 状态 |
|---|---|---|---|
| reference.roleRecall | 1.0 | min 0.8 | pass |
| reference.pacingDistance | 0.0 | max 0.2 | pass |
| reference.shotSizeL1 | 0.0 | max 0.15 | pass |
| reference.styleCosine | None | min 0.75 | skipped |
| reference.lowConfidenceRatio | 0.6667 | max 0.2 | fail |
| imitation.structureAlignment | None | min 0.7 | skipped |
| imitation.likeness | None | min 3.5 | skipped |
| imitation.wouldPublish | None | min 0.6 | skipped |
| imitation.gapRate | None | max 0.15 | skipped |
| auto.completionRate | None | min 0.9 | skipped |
| auto.firstOutputSeconds | None | 记录 | record |
| auto.manualEdits | None | max 3 | skipped |
| auto.crashRecovery | None | min 1.0 | skipped |
| auto.violationRate | None | max 0.0 | skipped |

## 人工标注

- 目标：20 个可比镜头，κ ≥ 0.6，ICC ≥ 0.7
- 进度：A 0，B 0，可比 0

## 复现

```bash
python eval/public/run.py --json
```
