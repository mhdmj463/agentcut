# 模仿计划 v1 实施记录（P2.6 E13-3）

> 日期：2026-12-06
> 范围：E13-3 节拍骨架、脚本/检索占位、3 方案、成本与缺口预估、IR v2 骨架。
> 设计依据：`docs/p2-07-reference-imitation.md` §4、§6。
> 上游：`docs/p2-11-reference-profile.md`（E13-1/E13-2）。

## 1. 目标与边界

输入 `ReferenceProfile` + 用户主题/目标时长/画幅，输出：

```
ReferenceProfile
  → 节拍骨架（角色序列按目标总长归一化）
  → 脚本草稿 + 素材检索需求（text + visual + fusion 的输入）
  → 忠实 / 平衡 / 快速 3 个方案
  → 每个方案的成本、缺口与 IR v2 骨架
  → 保留/改变清单、风险与决策理由
```

E13-3 刻意不做的：

- 不做素材检索、缺口降级、免费素材匹配（E13-4）；
- 不调用 Agent / 大模型写稿，脚本用角色模板生成可编辑草稿；
- 不复制参考片的画面、音频、台词；只迁移结构、节奏与风格参数；
- 不生成视频，不做 TTS / 配音。

## 2. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| 数据模型 | `agentcut/imitation/model.py` | `ImitationPlan` / `Variant` / `BeatPlan` / 报告，序列化与校验 |
| 节拍骨架 | `agentcut/imitation/skeleton.py` | 目标规格、画幅换算、等比归一化、短目标合并 |
| 脚本占位 | `agentcut/imitation/script.py` | 角色模板、关键词、景别偏好、B-roll 判断 |
| 3 方案 | `agentcut/imitation/variants.py` | 忠实/平衡/快速策略、成本与缺口预估 |
| IR 骨架 | `agentcut/imitation/ir_builder.py` | 文字卡 title + 节拍 markers，过 `V2Plan` 校验 |
| 编排 | `agentcut/imitation/plan.py` | 组合骨架/方案/报告 |
| 服务层 | `agentcut/services/imitation.py` | CLI/HTTP 共用，写计划/报告/IR |
| CLI | `agentcut imitate <profile.json>` | 一条命令产出全部文件 |
| JSON Schema | `schema/imitation-plan.v1.schema.json` | draft 2020-12 |
| 回归 | `scripts/test_imitation.py` | 骨架/方案/缺口/报告/roundtrip/CLI |

## 3. CLI

```bash
# 默认跟参考时长与画幅
python -m agentcut imitate ref.reference.json --topic "如何用手机拍出电影感"

# 指定目标时长/画幅/帧率
python -m agentcut imitate ref.reference.json \
  --topic "手机摄影入门" --duration 30 --aspect 9:16

# 用当前素材库镜头数估算缺口
python -m agentcut imitate ref.reference.json --topic "手机摄影" --library

# 指定输出
python -m agentcut imitate ref.reference.json --topic "手机摄影" \
  --out out/plan.imitation.json --ir-dir out/ir
```

默认产物：

```
<profile 名>.imitation.json     # 模仿计划（含 3 个方案与 IR）
<profile 名>.report.json        # 独立模仿报告
<profile 名>.ir/faithful.ir.json
<profile 名>.ir/balanced.ir.json
<profile 名>.ir/fast.ir.json
```

`--aspect` 支持 `9:16`、`16:9`、`1:1`、`4:5` 或 `1080x1920`；
比例会按短边 1080 换算并保证偶数。

## 4. 数据模型

顶层：

```
version / kind / source / target / skeleton / variants / report / constraints
```

`target`：

```json
{
  "topic": "手机摄影",
  "duration": 15.0,
  "width": 1080,
  "height": 1920,
  "aspect": "9:16",
  "fps": 30.0,
  "language": "zh",
  "captions": true,
  "music": true
}
```

每个节拍 `BeatPlan`：

```json
{
  "id": "b1",
  "role": "hook",
  "start": 0.0,
  "end": 2.25,
  "duration": 2.25,
  "intent": "制造好奇",
  "sourceBeatIds": ["b1"],
  "script": {
    "text": "手机摄影，到底难在哪？",
    "keywords": ["手机摄影", "吸引注意", "提问"],
    "targetChars": 11,
    "pattern": "question",
    "estimatedSeconds": 2.29,
    "source": "template",
    "semanticQuery": "手机摄影 吸引注意 提问 反常识"
  },
  "media": {
    "query": "手机摄影 吸引注意 提问 反常识",
    "keywords": ["手机摄影", "吸引注意", "提问"],
    "shotSize": "近景",
    "duration": 2.25,
    "broll": false,
    "role": "hook"
  }
}
```

`variant`：

```json
{
  "id": "faithful",
  "name": "忠实",
  "description": "结构、节奏与字幕风格最接近参考；素材全部重新检索。",
  "policies": {
    "structureFidelity": "high",
    "shotLengthFactor": 1.0,
    "retrievalTop": 5,
    "reuseMedia": false,
    "captionStyle": "follow-reference",
    "transitions": "follow-reference",
    "beatPolicy": "keep"
  },
  "beats": ["..."],
  "estimate": {
    "beatCount": 5,
    "duration": 15.0,
    "shotsNeeded": 8,
    "textCards": 5,
    "gaps": 0,
    "renderSeconds": 6.0,
    "externalMaterial": false,
    "availableShots": null
  },
  "keep": ["..."],
  "change": ["..."],
  "fallbacks": ["..."],
  "gaps": [],
  "ir": { "irVersion": "2.0", "...": "..." }
}
```

## 5. 节拍骨架归一化

`normalize(profile, target)`：

1. **角色顺序**：默认原样保留参考的 `roleSequence`；每个节拍记 `sourceBeatIds`，可回溯到参考。
2. **等比缩放**：`duration_i = target * weight_i / Σweight`，`weight` 为参考节拍实际时长。
3. **最短保底**：单拍不低于 `0.75s`；低于下限的节拍先抬到下限，其余节拍按权重重新分配。
4. **短目标合并**：若 `节拍数 × 0.75s > 目标时长`，优先合并中段节拍，尽量保留 `hook` / `cta`；
   合并后 `role` 取同角色或 `point`，`intent` 拼接，`sourceBeatIds` 合并。
5. **时间码**：首拍从 `0` 开始，节拍首尾相接，最后一拍结束点严格等于目标时长。
6. **记录说明**：合并、保底等动作写入 `skeleton.notes`，报告里可解释。

约束：目标时长 `1s–1800s`；画幅缺省跟参考，参考也没有则 `1080x1920`。

## 6. 脚本与检索占位

`script.py` 只用规则 + 模板，输出可编辑草稿：

| 角色 | 模板示例 | 默认景别 |
|---|---|---|
| hook | `{主题}，到底难在哪？` / 反常识 / 故事 / 数字 | 近景 |
| context | `先交代一下{主题}的背景。` | 全景 |
| point | `核心其实就一句话：{主题}要先抓住结构。` | 中景 |
| proof | `比如在{主题}里，最常见的做法是先拆解再动手。` | 中景 |
| cta | `关注我，下一条继续讲{主题}。` | 近景 |

- 钩子模式跟 `profile.script.hookPattern`（question/statement/story/number）；
- CTA 类型跟 `profile.script.cta`（follow/like/comment/none）；
- `targetChars = 时长 × 参考语速`，用于后续配音/字数控制；
- `estimatedSeconds` 按语速估算，报告会对「文案明显长于节拍」给出 `script_overflow` 风险；
- 关键词 = 主题切片 + 角色线索词；
- 景别 = 在角色允许集合里，选参考景别分布最高的一个；
- B-roll：`context` / `proof` 且参考 B-roll 比例 ≥ 0.15 时标记 `broll=true`。

**不复制参考台词**：模板不含参考节拍的 `text`，测试会显式断言这一点。

## 7. 三个方案

| 方案 | 结构保真 | 镜头长度因子 | 检索深度 | 素材复用 | 中段节拍 | 定位 |
|---|---|---|---|---|---|---|
| 忠实 faithful | high | 1.0 | 5 | 否 | 保留 | 最接近参考节奏 |
| 平衡 balanced | medium | 1.25 | 3 | 是 | 保留 | 镜头略拉长，视觉重组 |
| 快速 fast | low | 1.8 | 1 | 是 | 合并为一个论点 | 优先现有素材 |

每个方案都带：

- `keep`：保留项与理由；
- `change`：改变项与理由；
- `fallbacks`：骨架阶段的文字卡占位；
- `gaps`：缺口聚合（仅在估算到缺口时出现）；
- `ir`：可独立加载的 IR v2 骨架。

## 8. 成本与缺口预估

对每个方案：

```
median      = 参考中位镜头（缺失时用 参考时长 / 镜头数，再缺省 2.5s）
shotLength  = clamp(median × shotLengthFactor, 0.8, 8.0)
shotsNeeded = Σ max(1, round(beat.duration / shotLength))
renderSec   = 2.0 + shotsNeeded × 0.35 + 总时长 × 0.08
gaps        = max(0, shotsNeeded - availableShots)   # 仅传入素材库镜头数时
```

- `textCards = 方案节拍数`：E13-3 没做检索，骨架里每个节拍都是文字卡；
- `externalMaterial = gaps > 0`；
- 未传 `availableShots` 时 `gaps=0`，报告明确写「缺口在 E13-4 检索后确定」，不假装确定；
- `--library` 或服务参数会用当前素材库镜头数估算缺口。

## 9. IR v2 骨架

`ir_builder.build_ir` 产出：

- `project`：目标 fps / 宽高 / sdr / 48kHz；
- `tracks`：`v1` 视频轨，供 E13-4 插入片段；
- `clips`：空；
- `titles`：每个节拍一条文字卡，文本为脚本草稿，`tlIn/tlOut` 为节拍区间；
- `markers`：每个节拍起点，label 为角色，带 `beatId` / `intent`；
- `captions`：空（骨架阶段文字卡已承担脚本展示，避免重复）；
- `render`：`h264`。

生成后立即 `V2Plan.from_dict(doc).validate()`，不合法直接抛 `ImitationError`。
因此三个 IR 都能交给现有 `agentcut build` / Concat 预览结构与时长。

## 10. 模仿报告

`report` 包含：

| 字段 | 内容 |
|---|---|
| `retained` | 结构角色序列、节拍比例、镜头节奏、字幕样式、音频响度目标 |
| `changed` | 台词、画面、音频、总时长、画幅 |
| `risks` | 结构/节奏低置信度、目标过长/过短、文案溢出、音乐未知、景别分布缺失 |
| `decisions` | 目标时长、画幅、推荐方案、脚本策略、素材策略、字幕策略及理由 |
| `notes` | E13-3 边界、素材映射在 E13-4、不复制内容等说明 |

推荐方案：结构置信度 ≥ 0.7 推荐「忠实」，否则推荐「平衡」。

## 11. 校验规则

`ImitationPlan.validate()`：

1. `version` 支持 1.x，`kind=imitation_plan`；
2. `source.path` 非空，`constraints.copyright/reuse` 非空；
3. `target` 时长/宽高/fps 为正，`aspect` 非空；
4. `skeleton.beats` 非空，角色合法、首拍从 0 开始、首尾相接、总时长贴合目标；
5. `variants` 非空且 id 唯一，每个方案至少一个节拍，节拍规则同上；
6. `estimate` 计数非负、时长/渲染预估合法；
7. `keep` / `change` 的 kind 正确且都有理由；
8. 若带 `ir`，必须通过 `V2Plan` 校验。

## 12. 验证

```bash
python scripts/test_imitation.py
```

覆盖：

- 目标规格与画幅换算（9:16 / 16:9 / 1:1 / 显式尺寸 / 非法值）；
- 节拍归一化、最短保底、短目标合并；
- 脚本/检索占位、主题透传、不复制参考台词；
- 3 方案与镜头数单调性、IR 校验、文字卡/markers；
- 缺口估算（`available_shots`）、报告风险与决策；
- 模型 roundtrip、7 类非法输入；
- CLI 端到端写出计划/报告/3 个 IR、JSON Schema。

回归：`test_reference`、`test_ir_v2`、`test_v2_executor`、`test_e3`、`test_e4`
全部通过。

## 13. 已知限制

1. 骨架阶段没有素材，IR 只有文字卡；预览是黑底文字，不是最终成片；
2. 脚本是模板草稿，不是针对主题的高质量文案；E13-5 可接 Agent 或用户改写；
3. 缺口只在传入素材库镜头数时估算，具体缺口要等 E13-4 检索；
4. 低成本渲染时长是启发式估算，不是 Concat 实测；
5. 节拍合并只按最短时长触发，未做语义相似度合并。

## 14. 下一步（E13-5）

E13-4 已完成，见 `docs/p2-13-imitation-mapping.md`：`mediaNeeds` 逐槽调用
`rank.rank_unit`（text + visual + fusion + 八项打分），缺口依次复用相邻镜头、
免费素材（可选钩子）、文字卡，并把片段写入 IR v2 `v1` 轨。

E13-5 已完成，见 `docs/p2-14-zero-basis-auto.md`：

1. `python -m agentcut auto <参考视频>` 把
   `reference → imitate → map → build → 自检 → 交付` 串成单命令；
2. 默认策略：时长跟参考且上限 90s、画幅跟参考、字幕跟参考、静音/原声兜底；
3. 字幕用模板脚本按节拍生成，样式跟参考位置；音乐接本地曲库
   （`--music-dir`），未配置时保留原声/静音；
4. 出片前自检：黑帧/静帧/重复镜头/字幕溢出/响度/时间线连续性；
5. 回归新增 `test_imitation_auto.py`，文档与任务表已更新。
