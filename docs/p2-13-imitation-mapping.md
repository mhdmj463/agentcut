# 素材映射与缺口处理实施记录（P2.6 E13-4）

> 日期：2026-12-06
> 范围：E13-4 逐拍检索、槽位切分、候选适配、缺口降级、IR v2 补全、映射报告。
> 设计依据：`docs/p2-07-reference-imitation.md` §4 步骤 3–4、§6。
> 上游：`docs/p2-12-imitation-plan.md`（E13-3）。

## 1. 目标与边界

E13-3 产出的是「文字卡骨架」：每个节拍有脚本草稿、检索关键词、景别偏好，
但还没有真实画面。E13-4 负责把这些需求落到本地素材库：

```
ImitationPlan（选定方案）
  → 节拍切成镜头槽位
  → text + visual + fusion 检索 + 八项打分
  → 候选时长/时间窗适配
  → 缺口降级：复用相邻 → 免费素材（可选）→ 文字卡
  → IR v2（media/clips/titles）+ 映射报告
```

本批不做：

- 不下载外部素材；免费素材只提供回调钩子，默认不配置；
- 不做 TTS / 配音 / 音乐匹配；
- 不写字幕：映射后的节拍不再压大标题，字幕与音乐留给 E13-5；
- 不复制参考片画面、音频、台词。

## 2. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| 映射核心 | `agentcut/imitation/mapping.py` | 槽位切分、检索、候选适配、降级、IR 补全、报告 |
| 服务层 | `agentcut/services/imitation.py` | 新增 `map_plan`，写映射 IR 与报告 |
| CLI | `agentcut map <plan.json>` | 独立映射命令 |
| CLI | `agentcut imitate ... --map` | 生成计划后直接映射推荐/指定方案 |
| 回归 | `scripts/test_imitation_map.py` | 命中/复用/文字卡/免费素材/服务/CLI |

## 3. CLI

```bash
# 生成计划并直接映射推荐方案
python -m agentcut imitate ref.reference.json --topic "手机摄影" --map

# 指定方案与检索参数
python -m agentcut imitate ref.reference.json --topic "手机摄影" \
  --map --variant balanced --n 8 --no-semantic

# 已有计划，单独重跑映射
python -m agentcut map plan.imitation.json --variant faithful
python -m agentcut map plan.imitation.json --variant fast \
  --out out/mapped.fast.ir.json --report out/mapped.fast.report.json
```

默认产物：

```
<plan 名>.mapped.<variant>.ir.json       # 补全后的 IR v2
<plan 名>.mapped.<variant>.report.json   # 映射报告
```

CLI 摘要示例（真实素材库、主题能命中时，`--no-semantic`）：

```
素材映射    方案 faithful · 节拍 5 · 槽位 8 · 视频片段 8 · 命中 3 ·
            相邻复用 5 · 免费素材 0 · 文字卡 0 · 覆盖率 100%
```

## 4. 槽位切分

每个节拍按方案策略切成若干等长镜头槽位：

```
median      = plan.source.pacing.medianShot（缺失时用镜头长度均值/2.5s）
shotLength  = clamp(median × shotLengthFactor, 0.8, 8.0)
shots       = max(1, round(beat.duration / shotLength))
while shots > 1 and beat.duration / shots < 0.6: shots -= 1
```

- `shotLengthFactor`：忠实 1.0、平衡 1.25、快速 1.8；
- 槽位连续、首尾贴合节拍，最后一槽结束点等于节拍结束点；
- 单槽最短 0.6s，保证 0.75s 的最短节拍也能映射。

## 5. 检索与候选适配

每个槽位构造查询：

```json
{
  "unitId": "b3-2",
  "text": "核心其实就一句话：手机摄影要先抓住结构。",
  "semanticQuery": "手机摄影 核心 要点 方法",
  "keywords": ["手机摄影", "核心", "要点"],
  "shotSize": "中景",
  "duration": 1.875
}
```

调用 `agentcut.rank.rank_unit`：

- `text`：BGE 文本向量；
- `visual`：SigLIP2 视觉向量（模型/索引缺失自动降级）；
- `fusion`：文本前 N 内视觉重排；
- 八项打分：语义 / 视觉 / 时长 / 景别 / 画质 / 多样性 / 画幅 / 授权。

候选必须能填满槽位：

1. 镜头够长：`srcOut - srcIn = 槽位时长`，`speed = 1.0`；
2. 镜头略短：用整段素材放慢，`speed = 素材时长 / 槽位时长`；
3. 放慢下限 `0.5x`，低于下限直接跳过，避免严重慢动作；
4. 同一镜头复用必须换时间窗；时间窗用尽才允许重复同一段；
5. 忠实方案优先不重复同一条素材，没有替代时再放开。

## 6. 缺口降级

顺序固定，且每一步都写进报告：

| 顺序 | 策略 | 条件 | 结果 |
|---|---|---|---|
| 1 | 检索命中 | 有候选且能填满槽位 | `kind=clip` |
| 2 | 复用相邻镜头 | 无候选，前后有已映射槽位 | `kind=reuse_neighbor`，优先换时间窗，其次复用同一段 |
| 3 | 免费素材 | 无候选且配置了 `free_stock` 回调 | `kind=free_stock` |
| 4 | 文字卡 | 以上都不可用 | `kind=text_card`，title 覆盖该槽位 |
| 5 | 报告缺口 | 文字卡 / 免费素材不可用 | `gaps[]` 写明原因 |

补充：

- 免费素材未配置时，`--allow-free-stock` 会让缺口类型变成
  `free_stock_unavailable`，但仍以文字卡交付；
- 免费素材回调异常时记为 `free_stock_error`，不中断整份计划；
- 检索异常（素材库/索引/模型）只影响对应槽位，报告 `warnings` 记录。

## 7. 免费素材回调

```python
def free_stock(query: str, duration: float) -> dict | None:
    return {
        "path": "D:/free/stock.mp4",
        "srcIn": 0.0,
        "srcOut": 6.0,
        "shotId": "free-1",         # 可选
        "basename": "stock.mp4",    # 可选
        "license": "cc",            # 可选
    }
```

契约：

- 返回 `None` 表示没有可用素材；
- `srcOut - srcIn` 不足槽位时允许放慢，但同样受 `0.5x` 下限约束；
- 回调由调用方负责版权与可用性，AgentCut 不下载、不缓存外部素材。

## 8. IR v2 补全

映射后以 E13-3 的骨架 IR 为底：

| 字段 | 处理 |
|---|---|
| `project` | 名称改为 `imitation-<variant>-mapped`，沿用目标宽高/fps |
| `media` | 按素材路径去重，生成 `m1/m2/...` |
| `clips` | 每个有画面的槽位一条，写入 `v1` 轨、源入出点、时间线入点与 `speed` |
| `titles` | 只给连续的文字卡槽位生成 title；已映射节拍不再压大标题 |
| `markers` | 保留 E13-3 的节拍角色标记 |
| `captions` | 清空；字幕留给 E13-5 |
| `render` | 沿用骨架 |
| `overrides` | 清空；时间线已重建，旧 override 可能指向不存在的对象 |

`clips[].origin` 记录：

```json
{
  "unit": "b3",
  "text": "核心其实就一句话：……",
  "role": "point",
  "shotId": 42,
  "shotSize": "中景",
  "reason": "语义0.82 视觉0.61 时长1.00 …",
  "fallback": null,
  "imitationVariant": "faithful"
}
```

`fallback` 为 `reuse_neighbor` / `free_stock` 时可直接在 diff/UI 里高亮。

生成后立即 `V2Plan.from_dict(doc).validate()`；时间线首尾、片段重叠、
轨道引用、标题时间都会检查。

## 9. 映射报告

`kind=imitation_mapping_report`：

```json
{
  "version": "1.0",
  "kind": "imitation_mapping_report",
  "variant": { "id": "faithful", "name": "忠实", "policies": {} },
  "target": { "duration": 15.0, "canvas": "1080x1920", "aspect": "9:16" },
  "stats": {
    "beats": 5,
    "slots": 8,
    "videoClips": 8,
    "mapped": 3,
    "reusedNeighbor": 5,
    "freeStock": 0,
    "textCards": 0,
    "gaps": 0,
    "sourceCoverage": 1.0
  },
  "beats": [
    {
      "beatId": "b1", "role": "hook", "start": 0.0, "end": 2.25,
      "slots": [
        {
          "index": 1, "start": 0.0, "end": 2.25, "duration": 2.25,
          "kind": "clip", "shotId": 12, "basename": "talk12.mp4",
          "srcIn": 3.2, "srcOut": 5.45, "speed": 1.0,
          "score": 0.812, "reason": "语义0.82 视觉0.61 …",
          "query": "手机摄影 吸引注意 提问"
        }
      ]
    }
  ],
  "gaps": [
    {
      "beatId": "b3", "slotIndex": 2, "start": 7.9, "end": 9.0,
      "kind": "text_card", "query": "手机摄影 案例 数据",
      "reason": "无匹配素材：文字卡兜底"
    }
  ],
  "warnings": []
}
```

`sourceCoverage = videoClips / slots`，1.0 表示所有槽位都有画面（含复用与免费素材）。

## 10. 验证

```bash
python scripts/test_imitation_map.py
```

覆盖：

- 全部命中：8 槽位、IR 校验、时间线首尾贴合、无文字卡；
- 方案选择：默认推荐方案、指定 fast、未知方案报错；
- 相邻复用：首个槽位失败时复用下一槽位，时间线仍连续；
- 文字卡兜底：全部失败时每个节拍一张文字卡、缺口逐条记录；
- 免费素材：回调填充、路径去重、未配置时 `free_stock_unavailable`；
- 短镜头放慢：`0.5x` 下限生效，过短槽位不硬塞；
- 服务层 `map_plan` 写出 IR/报告；
- CLI `map` 在真实素材库上端到端通过。

回归：`test_imitation`、`test_reference`、`test_ir_v2`、`test_v2_executor`、
`test_e3`、`test_e4` 全部通过。

## 11. 已知限制

1. 槽位等长切分，未按参考 `shotLengths` 的分布逐镜分配；
2. 相邻复用优先于免费素材，因此配置免费素材时后续缺口可能复用同一段免费素材；
3. 本阶段未写字幕；E13-5 已按模板脚本补字幕并接入自检，音乐支持本地曲库
   （`--music-dir`），未配置时只保留原声/静音；
4. 免费素材回调默认未配置，CLI 只记录缺口，不下载素材；
5. 候选打分沿用 `rank` 的八项权重，未针对模仿场景单独调参。

## 12. 下一步（E13-5）

E13-5 已完成，见 `docs/p2-14-zero-basis-auto.md`：

1. `python -m agentcut auto <参考视频>` 把
   `reference → imitate → map → build → 自检 → 交付` 串成单命令；
2. 默认策略：时长跟参考且上限 90s、画幅跟参考、字幕跟参考、静音/原声兜底；
3. 字幕：用 E13-3 的模板脚本按节拍生成，样式跟参考位置；
   音乐：扫描本地曲库、按响度选曲并循环铺满，未配置时保留原声/静音；
4. 出片前自检：黑帧/静帧/重复镜头/字幕溢出/响度/时间线连续性；
5. 交付目录：`out.mp4`、`project.agentcut/`、`reference-profile.json`、
   `imitation-report.json`、`preview.mp4`；
6. 回归新增 `test_imitation_auto.py`，本文档与 `docs/p2-07` 任务表已更新。
