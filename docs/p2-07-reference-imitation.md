# 参考视频拆解与零基础全自动模式（设计草案）

> 状态：E13-1~E13-4 已实现（2026-12-06），其余任务见 §9
> 目标：让用户「给一条参考视频 + 一点素材/一句主题」就能一键出片；
> 同时把参考片的节奏、结构、风格变成可解释、可编辑的参数，而不是黑盒模仿。
> 依据：`docs/p2-06-openmontage-audit.md`、`docs/p2-03-ir-v2.md`、`docs/p2-04-visual-eval.md`
> 实施记录：`docs/p2-11-reference-profile.md`、`docs/p2-12-imitation-plan.md`、
> `docs/p2-13-imitation-mapping.md`

## 1. 用户与三种模式

| 模式 | 用户 | 输入 | 输出 |
|---|---|---|---|
| 极简（零基础） | 不会剪辑 | 参考视频 +（素材或一句主题） | 一键成片 + 可编辑工程 + 报告 |
| 标准 | 有一点经验 | 参考视频 + 素材 + 时长/平台 | 3 个方案 → 选一个 → 微调后出片 |
| 专业 | 剪辑师 | 参考视频 + 自有工程 | `ReferenceProfile` + 模仿计划，手动接管 |

极简模式是新增重点：**默认不问问题、不做时间线、不要求写提示词**。

## 2. 参考视频拆解：ReferenceProfile

```json
{
  "version": "1.0",
  "source": {
    "kind": "local",
    "duration": 58.4,
    "fps": 30,
    "width": 1080,
    "height": 1920,
    "language": "zh",
    "hasAudio": true
  },
  "structure": {
    "roleSequence": ["hook", "context", "point", "proof", "cta"],
    "beats": [
      {
        "id": "b1",
        "role": "hook",
        "start": 0.0,
        "end": 3.2,
        "text": "开场提问",
        "shotIds": [0, 1],
        "intent": "制造好奇"
      }
    ]
  },
  "pacing": {
    "cutsPerMinute": 24.5,
    "medianShot": 1.6,
    "shotLengths": [1.2, 0.8, 2.4],
    "fastestWindow": [12.0, 18.0],
    "silenceRatio": 0.08
  },
  "visual": {
    "shotSizeDistribution": { "特写": 0.2, "近景": 0.3, "中景": 0.3, "全景": 0.2 },
    "motion": { "static": 0.5, "handheld": 0.3, "push": 0.2 },
    "palette": ["#1b1b1b", "#e8d7b8", "#c0392b"],
    "brightness": 0.52,
    "contrast": 0.38,
    "transitions": { "cut": 0.9, "fade": 0.05, "whip": 0.05 },
    "captions": { "present": true, "position": "bottom", "style": "word-highlight" },
    "brollRatio": 0.35
  },
  "audio": {
    "speechRate": 5.2,
    "music": true,
    "beatsPerMinute": 120,
    "loudnessLufs": -14,
    "sfxDensity": 0.2
  },
  "script": {
    "hookPattern": "question",
    "medianSentenceLength": 18,
    "cta": "follow",
    "tone": "direct"
  },
  "styleEmbedding": {
    "model": "google/siglip2-base-patch16-224",
    "ref": "reference_profiles/xxx.vec"
  },
  "confidence": { "structure": 0.8, "pacing": 0.95, "visual": 0.7, "audio": 0.9 },
  "constraints": {
    "copyright": "reference-only",
    "reuse": "structure/style only, not content"
  }
}
```

原则：

- 每个字段有 `confidence`，低置信度不假装确定；
- `styleEmbedding` 只存引用，不把大向量塞进项目 JSON；
- 明确「只模仿结构与风格，不复制画面、音频、台词」；
- 所有推断可回溯到具体镜头/时间码。

## 3. 拆解流水线

```
ingest → probe → ASR → shots → keyframes → visual → audio → structure → profile
```

| 阶段 | 复用/新增 | 产出 |
|---|---|---|
| ingest | 本地文件优先；URL 需用户确认（可选 yt-dlp） | 标准化副本 |
| probe | 现有 `library/probe.py` | 时长/分辨率/帧率/音轨 |
| ASR | 现有 faster-whisper 词级时间戳 | 转写、语速、停顿 |
| shots | 现有 PySceneDetect | 镜头边界 |
| keyframes | 现有抽帧 + 多帧（0.15/0.5/0.85） | 镜头卡、构图、运动、色彩 |
| visual | 现有 SigLIP2 / 镜头卡 | 景别分布、运动强度、调色板、风格向量 |
| audio | ffmpeg astats + 现有音频轨 | 响度、音乐有无、节拍（可选） |
| structure | 新增规则 + Agent 角色标注 | 钩子/铺垫/论点/证明/CTA 节拍 |
| profile | 新增 | `ReferenceProfile` + 置信度 |

v1 先做**可测量**的：节奏、镜头长度、景别、运动、色彩、响度、语速。
字幕位置/逐词高亮、转场类型、J/L cut 等放到 v1.1，避免一上来依赖 OCR 与复杂音频分析。

## 4. 模仿计划

输入：`ReferenceProfile` + 用户主题/素材库 + 目标时长/画幅。

步骤：

1. **节拍骨架**：按角色序列复制结构，时长按目标总长归一化；
2. **脚本生成**：每个节拍生成台词/要点（复用 `script.py` / `assemble.py`，可接 Agent）；
3. **素材映射**：每个节拍用 `text + visual + fusion` 检索本地库，按七项打分选候选；
4. **缺口处理**：无候选时依次降级——复用相邻镜头 → 免费素材（可选）→ 文字卡 → 报告缺口；
5. **变体生成**：输出 3 个方案
   - 忠实：结构与节奏最接近参考；
   - 平衡：保留钩子与节奏，视觉重新组织；
   - 快速：优先用现有素材，减少新检索；
6. **成本/时长预估**：镜头数、缺口数、渲染时长、是否需要外部素材；
7. **产出**：IR v2 + 模仿报告（保留/改变清单 + 每个决策的理由）。

实现拆分：E13-3 已完成步骤 1、2、5、6、7 的**骨架部分**——节拍归一化、
模板脚本与检索占位、3 方案、成本/缺口估算、IR v2 文字卡骨架与报告；
步骤 3、4 的真实素材检索、缺口降级与免费素材钩子由 E13-4 完成
（`docs/p2-13-imitation-mapping.md`）。映射后片段写入 IR v2 `v1` 轨，
只有仍缺口的槽位保留文字卡；IR 可直接过 `V2Plan` 校验并交给 Concat。

## 5. 零基础全自动模式

### 5.1 三步交互

```
1. 选参考视频（本地文件 / 链接）
2. 给素材（拖入文件夹）或说一句主题（可跳过）
3. 一键出片
```

默认不暴露时间线、不要求写提示词、不要求选模型。

### 5.2 自动决策策略

| 决策 | 默认 |
|---|---|
| 画幅 | 跟参考视频一致；无参考则 9:16 |
| 时长 | 参考时长 ±20%，上限 90 秒 |
| 字幕 | 开启，样式跟参考；识别不到则用项目默认 |
| 音乐 | 参考有音乐则尝试本地曲库匹配；没有则静音/原声 |
| 素材 | 本地库优先；不足用文字卡；仍不足标记缺口 |
| 生成式视频 | **禁止**（范围铁律） |
| 付费 API | **默认关闭**，需用户显式开启 |
| 审批 | 极简模式默认跳过；可在设置中开启「出片前确认」 |
| 重试 | 自检失败最多自动修一次，仍失败则交付「最接近版本 + 报告」 |

### 5.3 自检与交付

出片前自动检查：

- 时长/分辨率/帧率与目标一致；
- 黑帧、静帧、重复镜头；
- 字幕溢出、遮挡主体；
- 响度在目标范围；
- 音画同步；
- 素材授权/版权标记。

交付物：

```
my-video/
├─ out.mp4
├─ project.agentcut/      # 可继续编辑的 IR v2 工程
├─ reference-profile.json # 参考片拆解
├─ imitation-report.json  # 保留/改变、缺口、决策日志
└─ preview.mp4            # 10–15 秒样片
```

实现状态（E13-5，`docs/p2-14`）：CLI `python -m agentcut auto <参考视频>`
已串起拆解 → 计划 → 映射 → 渲染 → 自检 → 交付；默认时长跟参考且上限
90 秒，画幅跟参考，字幕按模板脚本生成并跟随参考位置；自检覆盖时长/
画幅、时间线连续性、黑帧、静帧、重复镜头、字幕溢出、响度与素材授权，
失败最多修一次字幕溢出，其余交付「最接近版本 + 报告」。音乐支持本地曲库
（`--music-dir`）：扫描顶层音频、按响度选曲、循环铺满并首尾淡入淡出；
未配置曲库时保留片段原声或静音。

## 6. 与 IR v2 的映射

| ReferenceProfile | IR v2 |
|---|---|
| `structure.beats[].role` | 片段分组 / `origin.unitId` / 报告中的节拍 |
| `pacing.shotLengths` | 每个节拍的目标时长、片段 `tlIn/srcOut` |
| `visual.transitions` | `transitionIn/Out` |
| `visual.captions` | `captionStyle` / `captions[].style` |
| `visual.shotSizeDistribution` | 检索约束 + `rank` 景别权重 |
| `visual.motion` | 片段 `transform` / 稳定化 / 变速 |
| `audio.loudness` | `render` 音频参数 / 音量关键帧 |
| `styleEmbedding` | 素材视觉相似度重排 |

## 7. 桌面 UX（P3/P4）

- 首页：**「模仿一条参考片」** 大按钮，与「从素材开始」「从脚本开始」并列；
- 极简页：三步卡片 + 进度板（拆解 → 方案 → 样片 → 成片）；
- 方案页：3 个方案卡片，展示「保留/改变」「预计时长/成本」「缺口」；
- 出片页：预览 + 一键导出 + 「在时间线中微调」；
- 任务中心：阶段、当前动作、失败原因、可恢复。

## 8. 评测

### 8.1 拆解准确性

| 指标 | 定义 | 首期目标 |
|---|---|---|
| 节拍角色召回 | 人工标注角色 vs 自动 | ≥ 0.8 |
| 节奏相似度 | 镜头长度分布 JS 散度 / DTW | 距离 ≤ 0.2 |
| 景别分布误差 | 各景别占比 L1 | ≤ 0.15 |
| 风格相似度 | CLIP 风格向量余弦 | ≥ 0.75 |
| 低置信度比例 | confidence < 0.5 的字段占比 | ≤ 0.2 |

### 8.2 模仿质量

| 指标 | 定义 | 目标 |
|---|---|---|
| 结构对齐 | 节拍序列/时长与参考的相似度 | ≥ 0.7 |
| 人工「像不像」 | 1–5 分 | 均值 ≥ 3.5 |
| 愿意发布率 | 用户愿意直接发布的比例 | ≥ 60% |
| 缺口率 | 无法映射的节拍占比 | ≤ 15% |

### 8.3 零基础全自动

| 指标 | 定义 | 目标 |
|---|---|---|
| 完成率 | 从上传到成片无需人工 | ≥ 90% |
| 首次出片时间 | 60 秒片 | 记录并持续下降 |
| 人工修改次数 | 成片后修改 | ≤ 3 |
| 崩溃恢复 | 中断后可继续 | 100% |
| 违规率 | 复制画面/音频/台词 | 0 |

实现状态（E13-6，`docs/p2-15`）：`agentcut/eval/` 已提供三组指标与质量门；
`python -m agentcut eval reference|imitation|auto <输入>` 可单例评测，
`eval suite --suite <清单>` 批量聚合并输出 bootstrap 置信区间，
`eval gate --report <报告>` 复跑阈值。缺失指标默认 skipped，
`--strict` 时判失败；不达标返回退出码 1，用于阻止进入默认极简模式。

E13-7（追加，`docs/p2-16`）把质量门接到 `auto`：默认 `strict`，自检/
渲染/违规/耗时任一超限即 `deliveryMode=review` 并返回 1；`warn` 只提示
仍返回 0；`off` 跳过；支持项目白名单与阈值覆盖。运行时门不替代离线
suite，后者仍负责拆解/模仿指标。

E13-8（追加，`docs/p2-17`）提供评测集初始化：`eval init-suite` 从参考
片/Profile 生成 profiles、truth/human 模板、suite 清单，并跑首轮基线、
保存阈值快照。truth 为 Profile 派生模板，需人工修订后才作为真实基准。

## 9. 任务拆分（E13）

| 任务 | 内容 | 依赖 | 状态 |
|---|---|---|---|
| E13-1 | 参考视频接入与预处理（本地/URL、标准化、元数据） | 无 | 本地接入已完成；URL 待 v1.1 |
| E13-2 | `ReferenceProfile` v1：节奏/景别/运动/色彩/音频/节拍 | P2 视觉向量 | 已完成（`docs/p2-11`） |
| E13-3 | 模仿计划：节拍骨架、脚本、3 方案、成本预估 | E13-2、IR v2 | 已完成（`docs/p2-12`）；素材检索留给 E13-4 |
| E13-4 | 素材映射与缺口处理：检索、降级、文字卡 | E13-3、rank | 已完成（`docs/p2-13`）；免费素材仅保留回调钩子 |
| E13-5 | 零基础全自动管线：一键、默认策略、自检、报告 | E13-4、Concat | 已完成（`docs/p2-14`）；音乐接本地曲库 |
| E13-6 | 评测与质量门：拆解/模仿/全自动三组指标 | E13-2～E13-5 | 已完成（`docs/p2-15`） |
| E13-7 | 运行时质量门接入 auto（追加）：不达标转人工复核 | E13-5、E13-6 | 已完成（`docs/p2-16`） |
| E13-8 | 评测集初始化（追加）：profile/truth/human/suite + 首轮基线 | E13-6 | 已完成（`docs/p2-17`） |

建议顺序：P2 视觉认知 → P2.5 IR v2 → **P2.6 参考视频** → P3 桌面壳（接入极简页）→ P4 Agent/互操作。

## 10. 明确不做

- 不复制参考片的画面、音频、台词、字幕；
- 不做去水印、换脸、声音克隆、数字人；
- 不做生成式视频 B-roll；
- 不把参考片上传到云端；
- 不承诺「完全一样」，只承诺「结构、节奏、风格可解释地接近」。

## 11. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 参考片版权/平台 ToS | 法务风险 | 本地文件优先；只做风格分析；不复制内容 |
| 拆解不准 | 模仿不像 | 置信度 + 人工可改 + 报告解释 |
| 素材不足 | 成片质量差 | 缺口报告 + 文字卡 + 可选免费素材 |
| 全自动质量不稳 | 用户失望 | 样片先行 + 自检 + 最接近版本兜底 |
| 范围膨胀 | 变成生成式平台 | 铁律：不做生成式、不做云端账号 |
| AGPL 污染 | 分发受限 | 只参考设计，不复制代码；独立进程需合规 |
