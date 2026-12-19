# Concat API 能力清单（Concat 0.2.12 · API 0.2）

> 来源：Cherry Studio + MCP headless mode 实测。写入范围 `C:\Users\moyu`。
> 这份文件是 Adapter 实现的唯一真实 schema 来源，所有工具名、参数、返回值都以实测为准。

## 工具清单总览

| # | 工具名 | 实际调用名 | 类别 |
|---|---|---|---|
| 1 | concat_version |  | meta |
| 2 | project_create |  | project |
| 3 | project_open |  | project |
| 4 | project_list |  | project |
| 5 | project_get |  | project |
| 6 | project_save |  | project |
| 7 | project_close |  | project |
| 8 | project_set_video | `p_0e7ad4124384` | project |
| 9 | media_import |  | media |
| 10 | media_probe |  | media |
| 11 | timeline_read |  | timeline |
| 12 | track_add |  | timeline |
| 13 | timeline_background | `t_5227914bf3b3` | timeline |
| 14 | timeline_linkage | `t_1868644b517c` | timeline |
| 15 | clip_add |  | clip |
| 16 | clips_add_sequence | `c_6fa161486713` | clip |
| 17 | clip_update |  | clip |
| 18 | clip_trim |  | clip |
| 19 | clip_speed |  | clip |
| 20 | clips_move |  | clip |
| 21 | clips_remove |  | clip |
| 22 | clips_split |  | clip |
| 23 | clip_transform |  | clip |
| 24 | clip_frame |  | clip |
| 25 | clip_masks |  | clip |
| 26 | clip_stabilize |  | clip |
| 27 | keyframe_set |  | keyframe |
| 28 | keyframe_clear |  | keyframe |
| 29 | effect_key_set |  | keyframe |
| 30 | mask_key_set |  | keyframe |
| 31 | title_add |  | title |
| 32 | title_style_words | `t_75c5abafde41` | title |
| 33 | title_clear_word_styles | `t_653cef331e8b` | title |
| 34 | captions_add |  | title |
| 35 | effects_list |  | effect |
| 36 | effect_layer_add | `e_e024238bd313` | effect |
| 37 | edit_apply |  | command |
| 38 | edit_undo |  | command |
| 39 | edit_redo |  | command |
| 40 | export_start |  | export |
| 41 | export_status |  | export |
| 42 | export_wait |  | export |
| 43 | export_cancel |  | export |
| 44 | preview_frame |  | preview |
| 45 | template_list |  | template |
| 46 | template_instantiate | `t_991be332dcfb` | template |

---

## 工具详情

### 1. concat_version
**描述**：返回 API 版本、构建号、能力清单、服务器接触编辑器的方式。
**参数**：无
**返回（实测）**：
```json
{
  "apiVersion": "0.2",
  "capabilities": [],
  "concat": { "version": "0.2.12" },
  "dirs": { "config": "...", "data": "..." },
  "mcp": { "mode": "headless", "writesUnder": ["C:\\Users\\moyu"] }
}
```

---

### 2. project_create
**描述**：在 location 下建 name 文件夹并打开。已打开则原样返回。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| location | string | ✅ | — | 父目录 |
| name | string | ✅ | — | 工程文件夹名 |
| video | VideoSettings \| null | ❌ | null | 省略则 1920×1080 @30fps |
**返回**：项目摘要

### 3. project_open
**描述**：打开项目文件夹；已打开则原样返回（含未保存改动）。
**参数**：path（string，✅）
**返回**：项目摘要

### 4. project_list
**描述**：最近打开的项目，新→旧。
**参数**：无
**返回**：项目摘要数组；当前实测为空 `[]`

### 5. project_get
**描述**：完整状态（比 timeline_read 更全）。
**参数**：path（string，✅）
**返回**：项目摘要

### 6. project_save
**描述**：把文档写入项目文件夹。此前编辑只在内存，不 save 就丢。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| name | string | ❌ | null（不改名） |
**返回**：项目摘要

### 7. project_close
**描述**：关闭项目。save=false 则丢弃未保存编辑。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| save | bool | ❌ | false |
**返回**：`{}`

### 8. project_set_video（实际名 `p_0e7ad4124384`）
**描述**：设置当前时间线的画幅与帧率。
**参数**：path（✅）、video VideoSettings（✅）
**返回**：项目摘要

---

### 9. media_import
**描述**：把文件加入素材箱（等同拖入窗口）。**注意返回的 createdId 就是后续所有工具引用素材的 id（`media_xxx` 格式）**。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| file | string | ✅ | 文件绝对路径 |
**返回**：项目摘要 + `createdId: "m_..."`

### 10. media_probe
**描述**：只探测文件、不动项目。
**参数**：path（string 文件路径，✅）
**返回**：`{ duration, width, height, frameRate, videoCodec, audioCodec, hasAudio, audioTracks[] }`

---

### 11. timeline_read
**描述**：当前时间线的紧凑摘要（拿 id 的主入口）。
**参数**：path（✅）
**返回**：项目摘要，timeline.clips 里每段含 id、kind、track、start、duration、end 及非默认属性

### 12. track_add
**描述**：加一条轨道。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| bottom | bool | ❌ | false（最上层；true 加最底层） |
**返回**：项目摘要 + `createdId: "t_..."`

### 13. timeline_background（实际名 `t_5227914bf3b3`）
**参数**：path、timelineId（✅）、background Background（✅）
**返回**：项目摘要

### 14. timeline_linkage（实际名 `t_1868644b517c`）
**描述**：开关「联动」（主轨道涟漪时其他轨道是否跟随）。
**参数**：path、timelineId（✅）、on bool（✅）
**返回**：项目摘要

---

### 15. clip_add
**描述**：把素材放到指定轨道的 start 秒。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| mediaId | string | ✅ | — | media_import 返回的 id |
| trackId | string | ✅ | — | track_add 返回的 id |
| start | number | ✅ | 下限 0 | 秒 |
| ripple | bool | ❌ | false | |
**返回**：项目摘要 + `createdId: "c_..."`

### 16. clips_add_sequence（实际名 `c_6fa161486713`）
**描述**：多个素材首尾相接铺一条轨道（一步可撤销）。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| mediaIds | string[] | ✅ | — |
| start | number | ✅ | — |
| trackId | string \| null | ❌ | null（自动找空轨） |
| ripple | bool | ❌ | false |
**返回**：项目摘要 + 最后一个片段的 id

### 17. clip_update
**描述**：按 patch 局部更新片段，只改给出的字段。
**参数**：path、clipId（✅）、patch ClipPatch（✅）
**返回**：项目摘要

### 18. clip_trim
**描述**：拖动片段一端。
**参数**：
| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| path | string | ✅ | |
| clipId | string | ✅ | |
| edge | "start" \| "end" | ✅ | |
| delta | number | ✅ | 秒；正数：start→右移（缩短），end→右移（加长） |
| ripple | bool | ❌ | |
**返回**：项目摘要

> **实测补充（Concat 0.2.12）**：`edge="start", delta=+5` 会让
> `tl_in` 也右移 5 秒（end 不动），即头和源入点一起移动。
> 因此「把片段放到指定 tl_in、同时跳过源头部」必须：
> `clip_add(start=tl_in)` → `clip_trim(start, +srcIn)` → `clips_move(start=tl_in)`。
> 少最后一步，片段会整体后移 srcIn 秒。

### 19. clip_speed
**描述**：变速（覆盖的源长度保留，时间线长度随之变化）。
**参数**：
| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| path | string | ✅ | |
| clipId | string | ✅ | |
| speed | number | ✅ | 范围 0.0625–16；2＝两倍速 |
| ripple | bool | ❌ | |
**返回**：项目摘要

### 20. clips_move
**描述**：批量移动片段。
**参数**：path（✅）、moves[]（✅，每项 `{ clipId, start, trackId }` 均必填）
**返回**：项目摘要

### 21. clips_remove
**描述**：删除片段。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| clipIds | string[] | ✅ | — |
| ripple | bool | ❌ | false（留空；true 闭口） |
**返回**：项目摘要

### 22. clips_split
**描述**：在 time 处切分。原 id 保留前半，后半新 id。
**参数**：
| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| path | string | ✅ | |
| clipIds | string[] | ✅ | |
| time | number | ✅ | 秒 |
**返回**：项目摘要

### 23. clip_transform
**描述**：画面位置。可选字段：scale(0.05–8)、offsetX/offsetY(±3)、rotation(°)、stretchX/stretchY(0.1–10)
**参数**：path、clipId（✅）；其余可选，只传改动项
**返回**：项目摘要

### 24. clip_frame
**描述**：一步适配画幅。
**参数**：
| 字段 | 类型 | 必填 | 默认 |
|---|---|---|---|
| path | string | ✅ | — |
| clipId | string | ✅ | — |
| framing | "fit" \| "fill" | ✅ | — |
| at | number | ❌ | 0（给有键帧的属性落键位置） |
**返回**：项目摘要

### 25. clip_masks
**描述**：整体替换蒙版列表（顶层在前；空数组＝全部移除）。
**参数**：path、clipId（✅）、masks Mask[] \| null（✅）
**返回**：项目摘要

### 26. clip_stabilize
**描述**：防抖开关与参数。
**参数**：path、clipId（✅）、stabilize Stabilize \| null（null＝关闭）
**返回**：项目摘要

---

### 27. keyframe_set
**描述**：给片段属性落键。property ∈ scale offsetX offsetY rotation stretchX stretchY opacity volume
**参数**：path、clipId、property（✅）、at(0–1 ✅)、value（number ✅）、ease number[4] 默认 [0,0,1,1]
**返回**：项目摘要

### 28. keyframe_clear
**参数**：path、clipId、property、at（✅）
**返回**：项目摘要

### 29. effect_key_set
**描述**：给片段特效链第 entry 个特效的某参数落键。entry 索引 0 起，越界即无操作。
**参数**：path、clipId、entry(uint ✅)、key(string ✅)、at(0–1 ✅)、value(number ✅)、ease 默认 [0,0,1,1]
**返回**：项目摘要

### 30. mask_key_set
**描述**：给某蒙版的某个数值落键。number ∈ x/y/rotation/scale/feather/expand/opacity/width/height/roundness
**参数**：path、clipId、maskId、number、at(0–1)、value、ease 默认 [0,0,1,1]
**返回**：项目摘要

---

### 31. title_add
**描述**：加标题（独立标题轨片段）。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| start | number | ✅ | — | 秒 |
| duration | number \| null | ❌ | null（编辑默认长度） | |
| trackId | string \| null | ❌ | null（自动空轨） | |
| above | bool | ❌ | false | trackId null 且 true 时放画面上方空轨 |
| offsetY | number \| null | ❌ | null | 帧高比例，正数向下 |
| style | TextStyle \| null | ❌ | null | 默认样式 |
**返回**：项目摘要 + `createdId`

### 32. title_style_words（实际名 `t_75c5abafde41`）
**描述**：给标题某段字符单独加样式（叠加）。start/end 是字符下标，end 一位之后。
**参数**：path、clipId、start(uint)、end(uint)、patch{ color?, fontWeight?, italic?, underline?, strikethrough?, fontScale?, strokeColor? }
**返回**：项目摘要

### 33. title_clear_word_styles（实际名 `t_653cef331e8b`）
**参数**：path、clipId、start(uint|null 默认 null=开头)、end(uint|null 默认 null=结尾)
**返回**：项目摘要

### 34. captions_add
**描述**：一步批量上字幕。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| captions | array | ✅ | — | 每项 { start(秒✅), end(秒✅), text(✅) } |
| style | TextStyle | ❌ | — | content 被忽略 |
| offsetY | number | ❌ | 0.35 | 帧高比例，0 居中，负数向上 |
**返回**：项目摘要

---

### 35. effects_list
**参数**：kind("effect"|"filter"|"audio"|"transition"|"generator"|null 默认 null)
**返回**：数组，每项 { id, name, kind, params[] }

### 36. effect_layer_add（实际名 `e_e024238bd313`）
**描述**：加「效果图层」（作用于其下所有内容）。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| start | number | ✅ | — | 秒 |
| effectId | string | ✅ | — | 效果包 id |
| name | string | ✅ | — | |
| duration | number \| null | ❌ | null | 默认 5s |
| trackId | string \| null | ❌ | null | 自动上方空轨 |
| sound | bool | ❌ | false | 效果包为 audio 时＝声音图层 |
**返回**：项目摘要 + `createdId`

---

### 37. edit_apply
**描述**：**万能入口**。执行任意一条编辑命令（一步可撤销）。`{op:"batch", commands:[...]}` 为原子批处理。
**参数**：path（✅）、command Command（✅）
**op 全集**：
addMedia removeMedia setMediaPlaceholder fillSlot batch
addClip addClipAtFirstFree addClipsInSequence
addTextClip addShapeClip addLayerClip addTransitionClip
setClipSpeedCurve setClipKey clearClipKey clearClipKeys
setEffectKey clearEffectKey clearEffectKeys
setMaskKey clearMaskKey clearMaskKeys
setClipCutout setClipStabilize setClipVoice
addCutoutStroke moveClips trimClip splitClips
replaceClipMedia setClipEnhanced freezeFrame
mergeClips consolidateClips removeClips
updateClip styleTextRange clearTextStyles
setClipSpeed setClipTransform frameClip
detachAudio reattachAudio
addTrack removeTrack setTrackFlag
addTimeline removeTimeline setTimelineVideo
setTimelineBackground setTimelineLinkage renameTimeline
selectTimeline moveTimeline
addFont removeFont
updateMediaPath setMediaColorRange setMediaBeats
**返回**：项目摘要

> **实测补充（Concat 0.2.12）**：命令里传 `srcIn` / `srcOut` **不会报错，但会被静默忽略**，
> 新片段仍是素材全长。要按源入出点放置，只能用显式的 clip_add + clip_trim + clips_move 组合。

### 38. edit_undo
**参数**：path（✅）
**返回**：项目摘要

### 39. edit_redo
**参数**：path（✅）
**返回**：项目摘要

---

### 40. export_start
**描述**：开始渲染当前时间线，立即返回 job id。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| output | string | ✅ | — | .mp4 路径 |
| crf | uint8 | ❌ | 20 | 越小越好 |
| preset | string | ❌ | "medium" | |
| width | uint32 | ❌ | — | |
| height | uint32 | ❌ | — | |
| rateNum | int64 | ❌ | — | |
| rateDen | int64 | ❌ | — | |
| codec | "h264" \| "hevc" \| "av1" | ❌ | null=h264 | HDR 用 hevc |
| tenBit | bool | ❌ | — | |
| colorRange | "limited" \| "full" | ❌ | null=limited | |
| hdr | bool \| null | ❌ | — | |
**返回**：`{ "job": "<id>" }`

### 41. export_status
**描述**：立即查询。
**参数**：job（✅）
**返回**：
```json
{
  "state": "running"|"done"|"cancelled"|"failed",
  "stage": "cutout"|"stabilize"|"rendering"|"mixing audio"|"muxing",
  "doneFrames": 0,
  "totalFrames": 0,
  "fraction": 0.0,
  "file": "path.mp4",
  "size": 1234567,
  "error": null
}
```

### 42. export_wait
**描述**：等待结束（长轮询）。
**参数**：job（✅）、timeoutSeconds(number 默认 60，上限 600)
**返回**：同 export_status；超时未完成则再调一次

### 43. export_cancel
**参数**：job（✅）
**返回**：该作业状态

---

### 44. preview_frame
**描述**：渲染某一时刻的合成帧（含标题、特效、变换）。
**参数**：
| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| path | string | ✅ | — | |
| time | number | ✅ | — | 秒 |
| width | uint32 \| null | ❌ | 自适应≤1280 | 两者同传才生效，上限 8192 |
| height | uint32 \| null | ❌ | | |
| output | string | ❌ | null | .png 路径；给则写文件并覆盖 |
**返回**：未给 output 时内联返回 PNG 数据

---

### 45. template_list
**描述**：模板库。
**参数**：无
**返回**：模板数组，每项 { folder, name, slots: MediaSlot[] }

### 46. template_instantiate（实际名 `t_991be332dcfb`）
**描述**：按模板建项目并填满全部槽位；有槽位未填则整个失败。
**参数**：template（模板文件夹 ✅）、location（父目录 ✅）、name（工程名 ✅）、fills（✅，每项 { mediaId, file } 均必填）
**返回**：项目摘要

---

## 共享 Schema

### 项目摘要（ProjectSummary）
**绝大多数编辑工具的返回值**。实测顶层字段：
```json
{
  "canRedo": true,
  "canUndo": false,
  "createdId": "c_...",        // 仅创建类工具返回
  "media": [
    { "id": "m_...", "kind": "video"|"audio"|"image", "duration": 12.34,
      "width": 1920, "height": 1080, "frameRate": 30,
      "path": "D:\\test\\src.mp4" }
  ],
  "project": {
    "fps": 30, "height": 1080, "name": "helloworld", "width": 1920
  },
  "timeline": {
    "id": "main",
    "name": "main",
    "duration": 45.6,
    "tracks": [{ "id": "t_...", "index": 0 }],
    "clips": [
      { "id": "c_...", "kind": "video", "track": "t_...",
        "start": 0, "duration": 10.0, "end": 10.0,
        "mediaId": "m_...", "speed": 1.0 }
    ]
  }
}
```

### VideoSettings
| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| width | uint32 | ✅ | |
| height | uint32 | ✅ | |
| rateNum | int64 | ✅ | |
| rateDen | int64 | ✅ | 通常 1 |
| canvas | string | ❌ | `#rrggbb[aa]`；默认不透明白不行时省略 |
| colorSpace | "sdr" \| "hlg" \| "pq" | ❌ | |

### TextStyle
默认：
- content `"Your text"`（title_add 的 style.content 会被忽略）
- fontFamily `"Hanken Grotesk"`，fontSize `0.09`（帧高比例），fontWeight `700`
- color `"#ffffff"`，align `"center"`
- lineHeight `1.2`，tracking `0`，textCase `"original"`
- strokeWidth `0`，strokeColor `"#000000"`
- background `""`，paddingX `0.0315`，paddingY `0.018`，radius `0.0135`
- opacity `1`，shadow `true`
- runs: TextRun[]

**TextRun**：start(uint ✅) end(uint ✅) color? fontWeight? italic? underline? strikethrough? fontScale(0.1–10)? strokeColor?

### Background（四选一）
- `{ "kind": "none" }`
- `{ "kind": "blur", "amount": 0–1 ✅ }`
- `{ "kind": "color", "color": "#rrggbb" ✅ }`
- `{ "kind": "image", "mediaId": "..." ✅ }`

### ClipPatch
每个字段都可选；缺省＝不改，null＝清除/回到默认。
audioStream? uint32|null
background? Background|null
blend? string|null
crop? Crop|null
fadeIn? number|null
fadeOut? number|null
filters? AppliedFilter[]|null
flipH/flipV? bool|null
masks? Mask[]|null
motion? ClipMotion|null
muted? bool|null
name? string|null
opacity? number|null
preservePitch? bool|null
shape? ShapeStyle|null
text? TextStyle|null
transitionIn? Transition|null
videoEffects? AppliedFilter[]|null
volume? number|null

**Crop**：left/top/right/bottom 均 number ✅（源比例）

**AppliedFilter**：
- id string ✅
- params Record<string,number> = {}
- enabled bool = true
- keys Record<string, ParamKey[]>

**Transition**：
- id string ✅
- duration number = 1
- params Record<string,number> = {}

### Mask
- id string（工具返回）
- name string（工具返回）
- source MaskSource（默认圆形，宽高 0.66）
- mode add|subtract|intersect|none = add
- x/y number = 0（画面宽/高比例）
- rotation number = 0
- scale number = 1
- feather number = 0
- expand number = 0
- opacity number = 1
- invert bool
- keys Record<string, ParamKey[]>

**MaskSource**：kind:"shape" ✅ + shape(linear|mirror|circle|rectangle|heart|star ✅) + width/height（画面短边比例 ❌）+ roundness number ❌

### ParamKey
at number(0–1 ✅) value number ✅ ease number[4] = [0,0,1,1]

### ClipMotion
in/out MotionMove|null（kind ✅，seconds number = 0.5）
loop ClipLoop|null（kind ✅，seconds number = 1，amount number = 1）

### ShapeStyle
kind=square（square/circle/triangle/parallelogram/trapezoid/line/arrow/polygon/star/heart）
width number=0.35 height number=0 fill="#ffffff"
gradient { color, angle=90, radial=false }|null
stroke="" strokeWidth=0.012 strokeAlign center|inside|outside=center
dash solid|dashed|dotted=solid
cornerRadius number sides uint=6 points uint=5 innerRadius=0.45
startHead/endHead none|arrow|triangle|circle|bar|null
trimStart=0 trimEnd=1 shadow { color, angle=90, distance=0.012, blur=0.02 }

### Stabilize
smoothness number=0.5 maxZoom number=1.2(≥1) keepRotation bool tripod bool

### NewMedia（edit_apply 的 addMedia/fillSlot 使用）
path ✅ name ✅ kind video|audio|image ✅
hasAudio bool ✅ duration number|null
width/height uint32|null frameRate number|null frameRateFraction string|null
videoCodec/audioCodec string|null
audioTracks AudioTrack[] colorSpace=sdr origin speech|processed|null

---

## 直接能写的 Adapter 方法映射

| Adapter 方法 | 对应的 Concat 工具 |
|---|---|
| create_project(location, name, video?) | `project_create` |
| open_project(path) | `project_open` |
| save_project(path) | `project_save` |
| close_project(path, save?) | `project_close` |
| add_track(path, bottom?) | `track_add` |
| import_media(path, file) | `media_import` |
| probe(file) | `media_probe` |
| read_timeline(path) | `timeline_read` |
| clip_add(path, media_id, track_id, start, ripple?) | `clip_add` |
| clips_add_sequence(path, media_ids, start, track_id?, ripple?) | `clips_add_sequence` |
| clip_trim(path, clip_id, edge, delta, ripple?) | `clip_trim` |
| clip_speed(path, clip_id, speed, ripple?) | `clip_speed` |
| clips_split(path, clip_ids, time) | `clips_split` |
| clips_move(path, moves) | `clips_move` |
| clips_remove(path, clip_ids, ripple?) | `clips_remove` |
| clip_update(path, clip_id, patch) | `clip_update` |
| clip_transform(path, clip_id, opts) | `clip_transform` |
| keyframe_set(path, clip_id, property, at, value, ease?) | `keyframe_set` |
| title_add(path, start, duration?, track_id?, offset_y?, style?) | `title_add` |
| captions_add(path, captions[], style?, offset_y?) | `captions_add` |
| preview_frame(path, time, width?, height?, output?) | `preview_frame` |
| export_start(path, output, opts?) | `export_start` |
| export_status(job) | `export_status` |
| export_wait(job, timeout?) | `export_wait` |
| export_cancel(job) | `export_cancel` |
| undo(path) / redo(path) | `edit_undo` / `edit_redo` |
| apply(path, command) | `edit_apply` |
