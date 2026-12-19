# P4-5 质量闭环与发布说明

> 日期：2026-12-10
> 前置：P4-4 打包与分发已完成（`docs/p4-04-packaging.md`）。
> 目标：建立 10–30 条发布评测集、冻结质量阈值、把评测结论展示到导出页，
> 并如实记录人工标注与双人一致性的完成度。

## 1. 交付范围

| 能力 | 实现 |
|---|---|
| 发布评测集 | `scripts/build_release_eval.py`，10 条 8 秒片段 |
| 覆盖分类 | 口播 / 混剪 / 竖屏，写入 `suite.json` 的 `coverage` |
| 人工标注统计 | 读取 `eval/annotations` 的 A/B 完成度与一致性 |
| 阈值冻结 | `THRESHOLDS_VERSION` + SHA256 指纹 |
| 发布报告 | `release-report.json` + `RELEASE_NOTES.md` |
| 导出页提示 | 「发布质量结论」面板：结论、评测集、标注、阈值、原因 |
| 漂移检测 | 报告指纹与当前代码不一致时提示重跑 |

## 2. 发布评测集

`python scripts/build_release_eval.py --no-asr --reuse`

- 从素材库取视频，按 8 秒切片，循环取满 10 条；
- 生成 ReferenceProfile / truth 模板 / baseline；
- 按画幅与文件名分类：
  - 竖屏：高 > 宽；
  - 口播：文件名含 talk/speech/lecture/口播/演讲/访谈；
  - 其余记为混剪；
- 本次结果：10 条，混剪 6 / 竖屏 2 / 口播 4（竖屏片段同时计入口播）。

### 重新检测基线质量门

`python scripts/build_release_eval.py --reuse --refresh-baseline`

- `--reuse` 复用既有切片与 suite，不重新分析参考视频；
- `--refresh-baseline` 强制重跑 `evaluate_suite`，重写 `baseline.json`；
- 不带 `--refresh-baseline` 时沿用已有基线，仅重写发布报告。

本轮重新检测结论仍为未通过：`lowConfidenceRatio=0.5`（structure 0.3 /
script 0.2 / styleEmbedding 0.0 三个字段低于 0.5），阈值 0.2；
`styleCosine` 因 `styleEmbedding.ref=null` 跳过。两项都属于模型能力缺口，
不是检测流程异常。

产物目录：`<素材库 home>/eval/release/`

```
clips/ profiles/ truth/ human/
suite.json
baseline.json
release-report.json
RELEASE_NOTES.md
```

说明：truth 由 Profile 派生，`reviewRequired=true`，只用于自洽基线；
人工修订节拍与景别后才能作为严格真值。本次未启用 ASR，参考片段
`words=0`，口播语义指标不在本轮结论内。

## 3. 阈值冻结

- 版本：`2026.12-p4.5`
- 指纹：
  `4a8010c4c9f111d576391e0a08364f3e5004b13e468de6fb8c022c8a794ed381`
- 修改任何阈值都必须升级版本号并更新本文档，否则导出页会提示漂移。

| 组 | 指标 | 方向 | 值 |
|---|---|---|---|
| reference | roleRecall | min | 0.8 |
| reference | pacingDistance | max | 0.2 |
| reference | shotSizeL1 | max | 0.15 |
| reference | styleCosine | min | 0.75 |
| reference | lowConfidenceRatio | max | 0.2 |
| imitation | structureAlignment | min | 0.7 |
| imitation | likeness | min | 3.5 |
| imitation | wouldPublish | min | 0.6 |
| imitation | gapRate | max | 0.15 |
| auto | completionRate | min | 0.9 |
| auto | firstOutputSeconds | record | — |
| auto | manualEdits | max | 3 |
| auto | crashRecovery | min | 1.0 |
| auto | violationRate | max | 0.0 |

## 4. 人工标注状态（如实记录）

| 项 | 数值 |
|---|---|
| 标注镜头总数 | 47 |
| A 标注完成 | 11 |
| B 标注完成 | 0 |
| 双人可比样本 | 0 |
| 目标 | 20 |

结论：**未达标**。标注工作台仍可用（`/annotate`），需要人工完成 A/B
两份标注后才能生成一致性指标；脚本不会伪造标注。

## 5. 本轮发布结论

`release-report.json`：

- 结论：**未通过**
- 原因：
  1. 人工标注 11/20 未达标；
  2. 双人标注没有可比样本；
  3. 基线质量门未通过（`lowConfidenceRatio=0.5` > 0.2，
     `styleCosine` 缺失被跳过）。

`styleCosine` 缺失来自参考 Profile 没有风格向量，属于 P2 遗留项；
`lowConfidenceRatio` 偏高说明这批短片的景别判定置信度不足，需要在
P4-6 前补标或调整参考素材。

## 6. 导出页

「发布质量结论」面板：

- 未生成报告：提示运行评测脚本；
- 已生成：结论、评测集与覆盖、人工标注完成度、冻结阈值版本/指纹、
  未通过原因；
- 阈值漂移：额外显示错误提示，要求重跑。

接口：`GET /api/quality/release` 返回 `missing / ready / invalid` 与报告全文。

## 7. 关键文件

| 文件 | 作用 |
|---|---|
| `agentcut/eval/quality.py` | 阈值版本/指纹，报告写入 |
| `agentcut/services/quality.py` | 读取报告与漂移检测 |
| `agentcut/server/app.py` | `/api/quality/release` |
| `scripts/build_release_eval.py` | 切片、评测集、标注统计、报告 |
| `web/src/views/ExportView.tsx` | 发布质量结论面板 |
| `web/src/types.ts`、`api.ts` | 报告类型与接口 |

## 8. 验证

`python scripts/test_p4_quality.py`：24 项全部通过

- 静态：阈值版本/指纹、报告字段、接口、导出页文案、评测脚本；
- 报告：10 条、三类覆盖、目标 20、阈值无漂移、结论可读；
- HTTP：未评测 / 已评测 / 阈值漂移；
- `npm run build`。

浏览器实测：导出页显示「未通过」、`10 条 · 混剪 6 / 竖屏 2 / 口播 4`、
`人工标注 11/20 · 双人可比 0`、冻结阈值指纹与未达标原因。

## 9. 已知限制与后续

- 人工标注与双人一致性未达标，是 P4-6 发布验收的阻塞项；
- 本轮评测未启用 ASR，口播语义指标未覆盖；
- 参考 Profile 缺少风格向量，`styleCosine` 被跳过；
- 片段来自现有素材库，发布前应替换为有授权的评测素材；
- 阈值冻结后如需调整，必须升级版本并重跑评测、更新本文档。
