# IR v2 实施记录（P2.5 第一批）

> 日期：2026-12-05
> 范围：IR 核心模型、校验、v1→v2 迁移、schema 与 golden 回归。
> v1 定义 `agentcut/ir.py` **未改动**，新增 `agentcut/ir_v2.py` 做增量扩展。

## 1. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| v2 数据模型 | `agentcut/ir_v2.py` | 继承 v1 的 Media/Track/Clip/Title/Caption/Plan，追加 v2 字段；`V2Plan` 负责加载、序列化、校验 |
| v1→v2 迁移 | `agentcut/migrate.py` | `migrate_doc` / `migrate_file` 纯函数，不修改入参，迁移后立即校验；`python -m agentcut.migrate` 可直接跑 |
| v2 适配层 | `agentcut/adapter_v2.py` | `V2AdapterMixin`：clip_update / clip_transform / keyframe_set / clip_masks / clip_stabilize / edit_apply / set_clip_speed_curve / set_track_flag / freeze_frame / effects_list / effect_layer_add / effect_key_set |
| v2 执行器 | `agentcut/executor_v2.py` | `build_v2` 在 v1 放置流程上追加 v2 字段映射，未映射能力进 `warnings` |
| JSON Schema | `schema/timeline.v2.schema.json` | draft 2020-12，覆盖 project/media/track/clip/title/caption/render/override |
| Golden 工程 | `eval/golden/` | 10 个：minimal、empty、vertical-talk、horizontal-interview、keyframes-transition、masks-stabilize、captions-words、audio-mix、4k-proxy、speed-curve |
| IR 回归 | `scripts/test_ir_v2.py` | 39+ 项断言，不依赖 Concat / 模型 |
| 执行路径回归 | `scripts/test_v2_executor.py` | 内存 Adapter 记录工具调用，验证字段映射与 warnings |

## 2. 字段与默认值

- `irVersion` 缺失按 `1.0` 处理；主版本只支持 1.x / 2.x，未知版本拒绝加载。
- v1 字段语义完全保持；v2 新增字段均有默认值：
  - track：`name/order/muted/hidden/locked/volume/opacity`；
  - clip：`id/transform/opacity/volume/fadeIn/fadeOut/keyframes/speedCurve/
    transitionIn/transitionOut/effects/masks/stabilize/freezeFrames/manual`；
  - title / caption：`id/track/style`，caption 另有 `words`；
  - 顶层：`irVersion/project.colorSpace/project.audioSampleRate/
    markers/render/overrides`。
- `Clip.id`、`Title.id`、`Caption.id` 缺失时在加载阶段按位置生成稳定 id
  （`c_1`、`ttl_1`、`cap_1`），已存在 id 不会被覆盖。

## 3. 校验规则

加载时一次性执行，失败抛 `PlanError` 并指出字段：

1. `irVersion` 可识别，`project` 名称/分辨率/采样率为正，`colorSpace ∈ sdr/hlg/pq`；
2. media / tracks / clips / titles / captions 的 id 唯一；
3. 所有引用存在：clip 的 media/track，title/caption 的 track；
4. 时间非负，`srcOut > srcIn`，`tlOut > tlIn`；
5. `speed` 与速度曲线 `speed` 在 0.0625–16；
6. `transform.scale ∈ [0.05, 8]`，stretch 为正；
7. 同轨片段不重叠（容差 0.01s，沿用 v1）；
8. 关键帧 `at ∈ [0,1]` 且单调，`ease` 为 4 个数字；
9. 转场时长不超过相邻片段时长；
10. 字幕词时间落在字幕区间内；
11. `freezeFrames` 的 `at` 严格落在片段内且递增，`duration` 为正；同轨
    重叠校验与工程时长按包含冻结帧的真实结束点计算；
12. overrides 的 target 能解析到存在的对象与字段，source 只能是
    human/agent/import；
13. v1 仍要求 media/tracks/clips 非空；v2 允许空工程。

## 4. 迁移规则

`migrate_doc` 是纯函数、幂等：同一输入同一输出，迁移两次结果一致。

- 补 `irVersion: "2.0"`，`project.colorSpace/audioSampleRate` 默认值；
- track 按数组顺序补 `order` 与各开关/音量默认值；
- clip 生成 id、单位 transform、空关键帧/速度曲线/特效/蒙版/转场；
- title/caption 生成 id，caption 补空 `words`；
- `origin`、`captionStyle`、未知字段原样保留（如 v1 的 `version`）。

vertical-talk 的 v1 快照迁移后与 golden `plan.json` 规范化结果完全一致。

## 5. 执行器映射（build_v2）

`agentcut/executor_v2.py` 复用 v1 的 `_place_clip` 与 `verify`，在片段落位后追加：

| IR v2 | Concat |
|---|---|
| transform（非单位值） | `clip_transform` |
| keyframes（scale/offset/rotation/stretch/opacity/volume） | `keyframe_set` |
| opacity / volume / fadeIn / fadeOut / transitionIn | `clip_update` 的 ClipPatch |
| transitionIn / transitionOut | `clip_update`；id 经 `effects_list` 目录解析（crossfade → concat.dissolve） |
| masks | `clip_masks` |
| stabilize | `clip_stabilize` |
| speedCurve | `edit_apply: setClipSpeedCurve`（at/speed/slope） |
| track.muted / track.hidden | `edit_apply: setTrackFlag`（muted / visible） |
| track.volume / track.opacity | 乘到该轨每个片段的 volume/opacity，关键帧数值同样缩放 |
| effects | `effects_list` 目录匹配 → `effect_layer_add`（显式放在最上层轨）+ `effect_key_set` |
| caption.words | 每词一条整行字幕（`captions_add`），再 `title_style_words` 只给当前词加高亮 |
| captionStyle 预设名 | lecture/vlog → 内置 TextStyle（与 E3 planner 的字幕样式一致） |
| project.colorSpace | `project_create.video.colorSpace`（sdr/hlg/pq） |
| render.preset / render.hdr | `export_start.preset` / `export_start.hdr` |
| freezeFrames | `preview_frame` 截帧 → `media_probe` → `edit_apply: freezeFrame`；按时间倒序应用 |

暂未映射并显式写入 `warnings` 的能力：无法在目录中匹配的 effect/transition、
`render.hardware`（Concat 自行选择编码器）、非 48kHz 采样率。
`track.locked` 只保留在 IR 中，不进入成片。

旧 `executor.build` 与 `Adapter` 未改动；生产环境用
`class V2StdioAdapter(V2AdapterMixin, StdioAdapter)` 组合即可。

## 6. 回归命令

```
python scripts/test_ir_v2.py
python scripts/test_v2_executor.py
python scripts/test_p2.py
python scripts/test_e4.py
python -m agentcut.migrate eval/golden/vertical-talk/plan.v1.json --check
python scripts/verify_v2_concat.py --media <测试视频>
```

当前结果：全部通过；`agentcut/ir.py`、`executor.py` 未变，`adapter.py` 仅新增
可选参数（colorSpace / preset / hdr 等），旧工程可继续打开。真实 Concat 0.2.12
验证：同一 IR 两次构建的归一化时间线一致、成片 SHA-256 一致，
transform / 关键帧 / transition / effects / speedCurve / 轨道开关 /
轨道音量与透明度 / 逐词高亮（3 个 textRuns）/ 冻结帧 / 导出 preset
均落到工程。

## 7. 下一步

1. P2.6 `ReferenceProfile` 与模仿计划（见 `docs/p2-07-reference-imitation.md` E13）；
2. 桌面编辑器接入后，所有编辑先改 IR 再下发 Concat；
3. 后续再评估 `audioSampleRate` 与硬件编码器的可配置能力。
