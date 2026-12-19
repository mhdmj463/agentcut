# ReferenceProfile v1 实施记录（P2.6 第一批）

> 日期：2026-12-06
> 范围：E13-1 参考视频接入与预处理、E13-2 `ReferenceProfile` v1。
> 设计依据：`docs/p2-07-reference-imitation.md`、`docs/p2-06-openmontage-audit.md`。

## 1. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| 参考视频接入 | `agentcut/reference/ingest.py` | 本地文件校验 + probe；URL 显式拒绝 |
| 数据模型 | `agentcut/reference/model.py` | `ReferenceProfile` 及分区模型、序列化、校验 |
| 音频指标 | `agentcut/reference/audio.py` | PyAV 解码，RMS 响度 / 静音比例 / 音乐启发 |
| 拆解流水线 | `agentcut/reference/analyze.py` | shots → ASR → visual / audio → structure / pacing / script |
| 服务层 | `agentcut/services/reference.py` | CLI/HTTP 共用的薄封装 |
| JSON Schema | `schema/reference-profile.v1.schema.json` | draft 2020-12，覆盖全部分区 |
| CLI | `agentcut reference <video>` | 输出 `<视频名>.reference.json` |
| 回归 | `scripts/test_reference.py` | 模型、校验、节奏/结构、视觉/音频、接入错误 |

## 2. CLI

```bash
python -m agentcut reference D:/media/ref.mp4
python -m agentcut reference D:/media/ref.mp4 --out ref.profile.json --asr-lang zh
python -m agentcut reference D:/media/ref.mp4 --no-asr   # 只做节奏/视觉
```

默认开启转写（whisper base）。转写失败不阻塞拆解，按无台词处理并在日志说明。

## 3. 数据模型

顶层：

```
version / source / structure / pacing / visual / audio / script /
styleEmbedding / confidence / constraints
```

- `source`：kind、path、duration、fps、width、height、language、hasAudio；
- `structure`：`roleSequence` + `beats[]`（id/role/start/end/text/shotIds/intent）；
- `pacing`：cutsPerMinute、medianShot、shotLengths、fastestWindow、silenceRatio；
- `visual`：景别分布、运动分布、调色板、亮度、对比度、转场、字幕、B-roll 比例；
- `audio`：语速、音乐、BPM、响度、音效密度；
- `script`：钩子模式、句长中位数、CTA、语气；
- `styleEmbedding`：只存模型名与向量引用，不把大向量塞进 JSON；
- `confidence`：每个分区的 0–1 置信度；
- `constraints`：默认 `reference-only` / `structure/style only, not content`。

校验规则：

1. `version` 支持 1.x；
2. `source.path` 非空、时长 > 0、kind ∈ local/url；
3. `beats` 非空，时间递增不重叠、不超出参考时长；
4. `roleSequence` 必须与 beats 的 role 顺序一致；
5. 景别/运动分布各项非负且之和约等于 1；
6. 颜色必须是 `#rrggbb`；
7. confidence 全部在 0–1。

## 4. 拆解流水线

```
ingest → probe → shots → ASR → visual / audio → structure → pacing → script
```

| 阶段 | 实现 | 说明 |
|---|---|---|
| ingest | `reference/ingest.py` | 本地文件优先；URL 暂不支持；上限 30 分钟 |
| probe | `library/probe.py` | Concat 优先，cv2 回退 |
| shots | `library/shots.py` | PySceneDetect ContentDetector；一镜到底退化为整段 |
| ASR | `library/asr.py` | faster-whisper 词级时间戳，失败按无台词处理 |
| visual | `reference/analyze.py` | 中点帧景别/亮度、0.15/0.85 帧光流运动、K-means 调色板 |
| audio | `reference/audio.py` | PyAV 解码，0.1s 小块 RMS |
| structure | `reference/analyze.py` | 按标点/停顿断句，位置 + 关键词启发角色 |
| pacing | `reference/analyze.py` | 切点密度、中位镜头、10s 最快窗口、静音比例 |
| script | `reference/analyze.py` | 钩子模式、句长中位数、CTA 类型、语气 |

### 4.1 视觉启发

- 景别：复用 `library/cards.analyze_frame`（Haar 人脸占比），与素材库镜头卡一致；
- 运动：相邻帧 Farneback 光流，平均位移 < 0.5px 为 static，
  平均位移 ≥ 2px 且方向一致 ≥ 0.7 为 push，其余 handheld；
- 亮度/对比度：灰度均值与标准差归一化；
- 调色板：抽样像素 K-means 3 色，去重后输出；
- 转场/字幕 OCR：v1 不做，字段保留空对象，置信度相应降低。

### 4.2 结构与文案启发

- 断句：句末标点、≥0.6s 停顿或 ≥22 字；
- 角色：
  - 首个节拍 `hook`；
  - 末个节拍含关注/订阅/点赞/评论等 → `cta`，否则 `point`；
  - 中段含“比如/例如/数据显示/实验/案例”等 → `proof`；
  - 其余按位置分 `context` / `point`；
- 无台词时按镜头（≤6 个）或等分 5 段给出骨架，置信度降至 0.3。

### 4.3 音频启发

- 响度：RMS dBFS 作为 LUFS 近似，confidence 0.55；
- 静音比例：低于 -45 dBFS 的 0.1s 块占比；
- 音乐：只做保守判断——有转写且语音占比 > 60% 判无音乐；
  无转写但有持续声音判可能有音乐；其余返回 null；
- BPM、音效密度：v1 不做，返回 null。

## 5. 置信度

| 分区 | 默认 | 依据 |
|---|---|---|
| structure | 0.6 / 0.3 | 有台词 / 无台词 |
| pacing | 0.95 | 时长与镜头可测 |
| visual | 0.7 / 0.2 | 能读出调色板 / 读不到 |
| audio | 0.55 / 0.2 | 有响度 / 无音轨或解码失败 |
| script | 0.6 / 0.2 | 有台词 / 无台词 |
| styleEmbedding | 0.0 | v1 只存模型名，未生成向量 |

## 6. 验证

```bash
python scripts/test_reference.py
```

结果：全部通过，覆盖模型 roundtrip、8 条校验规则、节奏/结构启发、
合成视频视觉指标、合成音频指标、URL/缺失/格式错误。

真实素材抽样（`.agentcut/asr-test/speech.mp4`，`--no-asr`）：

```
时长 15.00s · 640x360 @ 30fps · 有音轨
镜头 2 个
结构 hook → point
节奏 4.0 切/分 · 中位镜头 7.5s · 静音 51%
视觉 景别 {'全景': 1.0} · 调色板去重后 2 色
音频 响度 -21.7 dBFS · 音乐 True
```

## 7. 后续

1. E13-3 模仿计划已完成：节拍骨架、模板脚本、3 方案、成本预估、
   IR v2 文字卡骨架与报告，见 `docs/p2-12-imitation-plan.md`；
2. E13-4 素材映射与缺口处理已完成：逐槽检索、相邻复用/免费素材/文字卡降级、
   IR v2 补全与映射报告，见 `docs/p2-13-imitation-mapping.md`；
3. E13-5 零基础全自动管线已完成：`auto` 串起拆解→计划→映射→渲染→自检
   →交付，补默认策略、字幕、质量门与交付目录，见
   `docs/p2-14-zero-basis-auto.md`；
4. E13-6 评测与质量门已完成：拆解/模仿/全自动三组指标、suite 聚合与
   质量门，见 `docs/p2-15-imitation-eval.md`；
5. URL 接入、转场识别、字幕 OCR、BPM/音效检测、风格向量生成。

下一批建议积累真实评测集（参考片 + 三组产物 + 人工评分），冻结阈值后再
做项目/题材分层统计。
