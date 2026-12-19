# 参考视频评测与质量门实施记录（P2.6 E13-6）

> 日期：2026-12-07
> 范围：拆解准确性、模仿质量、零基础全自动三组指标；suite 聚合与质量门。
> 设计依据：`docs/p2-07-reference-imitation.md` §8。
> 上游：E13-2 `ReferenceProfile`、E13-3 模仿计划、E13-4 素材映射、
> E13-5 一键全自动。

## 1. 目标与边界

E13-6 解决「凭什么说像参考片」：用可复现的指标与阈值，把拆解、模仿、
全自动三组结果量化，并在不达标时阻止进入默认极简模式。

本批不做：

- 不采集人工标注 UI；truth / human 由 JSON 文件提供；
- 不新增 CLIP 模型推理：风格余弦只在已有 `styleEmbedding.ref` 与真值
  向量都存在时计算，否则记为 skipped；
- 崩溃恢复、人工修改次数来自事件记录或人工填写，不由单次报告推断；
- 评测不触发 ASR/渲染，只读 JSON 产物。

## 2. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| 拆解指标 | `agentcut/eval/reference.py` | 角色召回、节奏 JS、景别 L1、风格余弦、低置信度 |
| 模仿/全自动指标 | `agentcut/eval/imitation.py` | 结构对齐、缺口率、人工评分、完成率、耗时、违规 |
| 质量门与 suite | `agentcut/eval/quality.py` | 阈值、聚合、置信区间、报告、通过/失败 |
| CLI | `python -m agentcut eval reference/imitation/auto/suite/gate` | 单例与批量评测入口 |
| 自动报告字段 | `services/auto.py` | 补 `ok` / `timing.elapsedSeconds` / `violations` |
| 回归 | `scripts/test_imitation_eval.py` | 三组指标、suite、质量门与 CLI |

## 3. 输入格式

### 3.1 参考真值 `truth.json`

```json
{
  "version": "1.0",
  "kind": "reference_truth",
  "beats": [
    {"start": 0.0, "end": 3.0, "role": "hook"},
    {"start": 3.0, "end": 7.0, "role": "context"}
  ],
  "shotLengths": [2.0, 1.5, 3.0],
  "shotSizeDistribution": {"中景": 0.4, "近景": 0.3, "全景": 0.3},
  "styleVector": [0.01, 0.02, 0.03]
}
```

`styleVector` 可省略；省略时风格余弦跳过。

### 3.2 人工评分 `human.json`

```json
{
  "likeness": 4.2,
  "wouldPublish": true,
  "manualEdits": 1,
  "crashRecovery": true
}
```

也支持数组，批量时取均值/通过率。

### 3.3 suite 清单 `suite.json`

```json
{
  "version": "1.0",
  "kind": "imitation_eval_suite",
  "cases": [
    {
      "id": "case-1",
      "split": "test",
      "profile": "profile.json",
      "truth": "truth.json",
      "plan": "plan.json",
      "variant": "faithful",
      "mapping": "mapping.report.json",
      "ir": "project.ir.json",
      "human": "human.json",
      "autoReport": "imitation-report.json"
    }
  ]
}
```

路径相对 suite 文件；缺省的输入自动跳过对应指标。`mapping` 可以省略：
若提供 `autoReport`，suite 会直接用其中 `mapping.stats/gaps/variant`。

## 4. 指标与算法

### 4.1 拆解准确性

| 指标 | 算法 | 目标 |
|---|---|---|
| roleRecall | 真值节拍按时间 IoU 匹配预测节拍，角色一致的占比 | ≥ 0.8 |
| pacingDistance | 镜头长度直方图（0.5s 分箱）的 JS 距离平方根 | ≤ 0.2 |
| shotSizeL1 | 景别分布键并集上的 L1 距离 | ≤ 0.15 |
| styleCosine | 两向量的余弦相似度，缺失为 skipped | ≥ 0.75 |
| lowConfidenceRatio | `confidence` 中 < 0.5 的字段占比 | ≤ 0.2 |

### 4.2 模仿质量

| 指标 | 算法 | 目标 |
|---|---|---|
| structureAlignment | 角色 LCS 比例与时长比例 DTW 相似度各占 50% | ≥ 0.7 |
| gapRate | 映射报告 `gaps / slots` | ≤ 0.15 |
| likeness | 人工「像不像」1–5 的均值 | ≥ 3.5 |
| wouldPublish | 人工是否愿意发布（批量取比例） | ≥ 0.6 |

DTW 距离按序列较长者归一化，相似度 = `max(0, 1 - 距离/长度)`；
时长先各自归一化为比例，避免目标时长不同带来的偏差。

### 4.3 零基础全自动

| 指标 | 算法 | 目标 |
|---|---|---|
| completionRate | `report.ok`（或 checks.ok 且无渲染问题）的比例 | ≥ 0.9 |
| firstOutputSeconds | `timing.elapsedSeconds`，报告均值与 p90 | 记录 |
| manualEdits | 成片后人工修改次数 | ≤ 3 |
| crashRecovery | 中断后恢复的比例 | = 1.0 |
| violationRate | 出现复用参考画面/音频/台词的 case 比例 | = 0 |

违规是确定性检查：

- IR `media[].path` 与参考 `source.path` 相同 → `reference_media`；
- 字幕文本（去标点后 ≥4 字）与参考节拍原文相同 → `reference_line`；
- 音乐路径等于参考源文件 → 由 auto 报告写入 `violations`。

## 5. 质量门

阈值集中在 `eval/quality.py` 的 `THRESHOLDS`，与设计 §8 一致。规则：

- 有值指标按 min/max 比较，全部通过才算通过；
- 缺失指标记为 `skipped`，默认不阻断；`--strict` 时缺失即失败；
- `firstOutputSeconds` 只记录，不判定；
- 单例命令只校验对应组（`eval reference` 检查拆解组，依此类推）。

suite 报告带 bootstrap 95% 置信区间；`auto.firstOutputSeconds` 额外给 p90。
E13-7 起 auto 的 `deliveryMode=review` 不计为完成（见 `docs/p2-16`），
`completionRate` 只统计真正进入极简交付的 case。

## 6. CLI

```bash
# 拆解准确性
python -m agentcut eval reference --profile ref.reference.json \
  --truth eval/cases/ref.truth.json --out eval/reports/ref.json

# 模仿质量
python -m agentcut eval imitation --profile ref.reference.json \
  --plan plan.imitation.json --variant faithful \
  --mapping mapped.report.json --human eval/cases/human.json

# 全自动指标（含违规检查）
python -m agentcut eval auto --report imitation-report.json \
  --profile ref.reference.json --ir project.agentcut/project.ir.json \
  --human eval/cases/human.json

# 批量 + 质量门
python -m agentcut eval suite --suite eval/cases/imitation-suite.json \
  --out eval/reports
python -m agentcut eval gate --report eval/reports/xxx-imitation-eval.json
```

退出码：质量门未通过返回 1；单例与 suite 都会写出 JSON 报告。

## 7. 测试

```bash
python scripts/test_imitation_eval.py
```

覆盖：

1. 拆解指标：完全一致时召回 1、JS/L1=0；篡改角色/节奏/景别/置信度后
   指标下降且质量门失败；
2. 模仿指标：推荐方案结构对齐 ≥0.7、缺口率 0、人工评分与发布意愿；
   fast 方案 LCS 下降；无映射时缺口率跳过；
3. 全自动：完成率、首次出片、人工修改、崩溃恢复；复用参考画面/台词
   被判违规；
4. LCS/DTW 工具；
5. suite：拆解/模仿/全自动聚合、p90、质量门通过与失败；
6. CLI：reference / suite / gate 的退出码与报告写出。

回归：`test_imitation_auto`、`test_imitation`、`test_imitation_map`、
`test_reference`、`test_ir_v2`、`test_v2_executor`、`test_e3`、`test_e4`
全部通过。

真实冒烟（12s、fast、本地音乐、Concat 真实导出）：

- 参考自评：roleRecall 1.0、pacingDistance 0、shotSizeL1 0；
- 模仿：structureAlignment 0.74（roleLcs 0.60 + 时长相似度 0.88）、
  gapRate 0；
- 全自动：首次出片 19.9s、违规 0，但自检黑帧导致 `ok=false`，
  completionRate 0，质量门未通过。

这说明质量门能把「结构像但素材质量不达标」的情况如实拦下，而不是只看
结构分放行。

## 8. 已知边界与下一步

- 风格余弦依赖 CLIP 风格向量，当前 `ReferenceProfile` 的
  `styleEmbedding.ref` 仍为空，实际以 skipped 计；
- 角色召回按时间 IoU 匹配，节拍合并/拆分较多时召回会偏低，需要人工
  真值给出合并后的角色；
- 人工「像不像」、愿意发布、崩溃恢复、人工修改次数需要标注/事件数据；
- 未做项目级切分统计与显著性检验，仅提供 bootstrap 置信区间；
- 下一步：积累真实评测集（参考片 + 三组产物 + 人工评分），冻结阈值后
  再考虑按项目/题材分层统计。
