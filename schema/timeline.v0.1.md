# AgentCut · Timeline IR v0.1

> **实现状态（E1 已完成）**：实际落地版本见 [agentcut/ir.py](../agentcut/ir.py) 与
> [examples/demo.json](../examples/demo.json)。两处与本文档的差异：
> 1. **时间单位改用秒**（float），不再用帧。原因：Concat 原生单位是秒，且 VFR 素材
>    （如 26.168fps 的录屏）没有稳定帧号，用帧会引入四舍五入误差。帧号只在展示/校验时换算。
> 2. 片段字段名用 `srcIn/srcOut/tlIn` 的 JSON 写法，但结构沿用本文档的语义。
> 下文中的帧字段示例属于初版设计稿，以代码为准。

> 这是系统唯一真相。所有 AI 输出、所有工具调用，最终都落到这份结构上。
> **设计原则**：帧级精确、可增量 diff、与渲染器解耦、version 只增不改。
> 时间单位：帧（整数）优先，秒（number）作为可选字段，默认 fps 由 timeline.fps 决定。
> 所有时间字段可通过 `frame = time * fps` 互相换算；**保存时一律落帧**，避免浮点漂移。

---

```json
{
  "$schema": "https://agentcut.dev/schema/timeline.v0.1.json",
  "version": "0.1",

  "timeline": {
    "fps": 30,
    "frameRateNum": 30,
    "frameRateDen": 1,
    "durationFrames": 900,
    "duration": 30.0,
    "width": 1920,
    "height": 1080,
    "colorSpace": "sdr"
  },

  "media": [
    {
      "id": "m_src1",
      "kind": "video",
      "path": "D:/test/src.mp4",
      "durationFrames": 1800,
      "duration": 60.0,
      "width": 1920,
      "height": 1080,
      "frameRate": 30,
      "hasAudio": true,
      "videoCodec": "h264",
      "audioCodec": "aac"
    }
  ],

  "tracks": [
    { "id": "t_video1", "kind": "video", "index": 0 },
    { "id": "t_audio1", "kind": "audio", "index": 1 },
    { "id": "t_title1", "kind": "title", "index": 2 }
  ],

  "clips": [
    {
      "id": "c_001",
      "kind": "video",
      "mediaId": "m_src1",
      "trackId": "t_video1",

      "srcIn": 90,
      "srcOut": 390,
      "tlIn": 0,
      "tlOut": 300,

      "speed": 1.0,
      "volume": 1.0,
      "opacity": 1.0,

      "transform": {
        "scale": 1.0, "offsetX": 0.0, "offsetY": 0.0,
        "rotation": 0.0, "stretchX": 1.0, "stretchY": 1.0
      },

      "locked": false,
      "pinned": false,
      "tags": ["lecture", "intro"],

      "origin": {
        "by": "agent",
        "reason": "匹配脚本第 3 句",
        "ref": ["script.s3", "shot.88"],
        "confidence": 0.86
      }
    }
  ],

  "captions": [
    {
      "id": "cap_001",
      "trackId": "t_title1",
      "tlIn": 60,
      "tlOut": 150,
      "text": "今天我们来讲一讲...",
      "styleRef": "default_bottom",
      "words": [
        { "tlIn": 60, "duration": 12, "text": "今天" },
        { "tlIn": 72, "duration": 18, "text": "我们来讲一讲" }
      ]
    }
  ],

  "captionStyle": {
    "offsetY": 0.33,
    "style": { "fontSize": 0.055, "fontWeight": 700, "color": "#ffffff",
               "strokeWidth": 0.012, "strokeColor": "#000000" }
  },

  "commands": [
    {
      "op": "clip.add",
      "args": {
        "mediaId": "m_src1",
        "trackId": "t_video1",
        "srcIn": 90, "srcOut": 390,
        "tlIn": 0
      },
      "timestamp": "2026-11-26T10:15:00Z",
      "agent": "cutflow.v1"
    }
  ],

  "styles": {
    "default_bottom": {
      "fontFamily": "Hanken Grotesk",
      "fontSize": 0.09,
      "fontWeight": 700,
      "color": "#ffffff",
      "align": "center",
      "strokeWidth": 0.02,
      "strokeColor": "#000000",
      "offsetY": 0.35
    }
  }
}
```

---

## 字段说明

### 顶层
| 字段 | 必填 | 说明 |
|---|---|---|
| version | ✅ | 向后兼容用，只增字段不改语义 |
| timeline | ✅ | 时间线全局属性 |
| media | ✅ | 素材引用表 |
| tracks | ✅ | 轨道表 |
| clips | ✅ | 片段表 |
| captions | ❌ | 字幕/文本；也可作为 title 类型 clip 存 |
| captionStyle | ❌ | 全局字幕样式 `{ offsetY, style }`；E3 自动字幕用 |
| commands | ❌ | 命令日志；Agent 每次改动都应追加 |
| styles | ❌ | 样式预设；避免每段字幕都内联一份完整 TextStyle |

### timeline
fps 必填；durationFrames = Σ clips.duration（所有轨道合起来的最长）
**只存 fps，不存帧序列；Concat 内部统一用分数率 rateNum/rateDen**

### media
kind ∈ video \| audio \| image；video/audio 的 path 为绝对路径（Unix 或 Windows，Adapter 负责转 Concat 所需格式）

### clips
**每个 clip 的核心约束**：
- `tlOut - tlIn` ≈ `(srcOut - srcIn) / speed`（允许 1 帧误差，因变速可能产生）
- 同一轨道上，多个 clip 的 `[tlIn, tlOut)` 区间不得重叠
- `srcOut - srcIn` ≤ 源素材 `durationFrames`

`origin.by` ∈ human \| agent；`reason` 给人看，`ref` 给机器看（引用脚本/镜头 id），`confidence` 供低分时自动降级。

`locked = true` 的片段在后续自动重排中**不得被覆盖**，仅可被 agent 标记为"建议调整，需人工确认"。

### captions
`words` 为可选但强烈建议包含；没有词级时间戳，就无法做逐词高亮、无法精对准。

### captionStyle
E3 起由 `agentcut cut` 生成：`offsetY` 是帧高比例（正数向下），`style` 是
Concat TextStyle 子集。一次批量上字幕共用这一份样式。

### commands
**纯日志**，不被渲染管线读取。记录的是 Agent 的"思考路径"，用于 diff 展示、回滚溯源、评测。

---

## 与 Concat 项目摘要的双向映射

```
AgentCut IR                         Concat ProjectSummary
─────────────────────────────────────────────────────────
timeline.fps                        project.fps
timeline.width / height             project.width / height
media[]                             media[]  (id: m_*, kind, path, width/height, frameRate, duration)
tracks[]                            timeline.tracks[]  (id: t_*, index)
clips[].id                          timeline.clips[].id  (c_*)
clips[].kind                        timeline.clips[].kind
clips[].trackId                     timeline.clips[].track
clips[].tlIn / tlOut                timeline.clips[].start / end
clips[].durationFrames              timeline.clips[].duration
clips[].speed                       timeline.clips[].speed
clips[].mediaId                     timeline.clips[].mediaId  (视频轨)

AgentCut Adapter 负责：
  · 把 IR 的 (srcIn, srcOut, tlIn, tlOut, speed) 翻译成连续 clip_add + clip_trim + clip_speed 调用
  · 把 Concat 返回的 tlIn / end (秒) 转成帧（fps × 秒，四舍五入）
  · captions[] → captions_add（start/end 转秒）+ 样式引用
  · commands[] → 不作为工具入参，但每次 edit_apply 成功后追加一条
```
