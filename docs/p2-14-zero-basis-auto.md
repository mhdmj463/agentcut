# 零基础一键全自动实施记录（P2.6 E13-5）

> 日期：2026-12-07
> 范围：一键管线、默认决策、字幕生成、出片自检、质量门、交付目录。
> 设计依据：`docs/p2-07-reference-imitation.md` §5。
> 上游：`docs/p2-11-reference-profile.md`（E13-1/2）、
> `docs/p2-12-imitation-plan.md`（E13-3）、
> `docs/p2-13-imitation-mapping.md`（E13-4）。

## 1. 目标与边界

用户只给「参考视频 + 一句主题（可选）+ 素材目录（可选）」，一条命令完成：

```
参考视频 → ReferenceProfile → 模仿计划 → 素材映射 → IR v2
        → Concat 渲染 → 自检（失败最多修一次）→ 交付目录
```

本批不做：

- 不复制参考片画面、音频、台词；
- 不做生成式视频、不做云端上传；
- 不下载外部音乐；本地曲库只扫描用户目录，授权由用户确认；
- 音乐匹配只按「够长 + 响度接近」选曲，不猜 BPM、不做风格向量；
- 自检的「字幕遮挡主体」只做几何启发（字幕/大标题区域重叠），不做人脸检测。

## 2. 交付物

| 项 | 路径 | 说明 |
|---|---|---|
| 默认策略与字幕 | `agentcut/imitation/auto.py` | 时长上限、字幕切分、字幕样式跟随 |
| 自检与修复 | `agentcut/imitation/check.py` | 静态 + 媒体检查、字幕截断修复 |
| 本地音乐库 | `agentcut/library/music.py` | 扫描/缓存、按响度选曲、循环铺轨与淡入淡出 |
| 一键服务 | `agentcut/services/auto.py` | 全流程编排、渲染、交付、报告 |
| CLI | `agentcut auto <参考视频>` | 一键出片入口 |
| 回归 | `scripts/test_imitation_auto.py` | 默认策略/字幕/自检/修复/音乐/交付 |

## 3. 默认决策

| 决策 | 默认 | 实现 |
|---|---|---|
| 目标时长 | 跟参考，上限 90 秒 | `default_duration` |
| 画幅/帧率 | 跟参考；无参考时 9:16 / 30fps | 复用 `make_target` |
| 字幕 | 开启 | `attach_captions` |
| 字幕样式 | 跟参考位置；样式名未知回落 `lecture` | `caption_style` |
| 音乐 | 配置 `--music-dir` 时按响度选曲并铺满；未配置则保留原声/静音 | `library/music.py` |
| 素材 | 本地库优先；`--material` 先索引；不足文字卡 | `map_variant` |
| 方案 | 推荐方案（结构置信度高→忠实，否则平衡） | `map_variant` |
| 审批 | 极简模式跳过 | CLI 一次执行 |
| 重试 | 自检失败最多修一次 | `repair` + 重建 |
| 生成式/付费 API | 关闭 | 不接入 |

目标时长允许 ±20% 的落点偏差，超过 20% 提示、超过 35% 判失败；
IR 时间线本身按目标时长精确填满，正常不会触发。

## 4. 字幕生成

- 文本来自 E13-3 的模板脚本，不复制参考台词；
- 每条字幕最多 16 个全角字，优先在标点处切分；
- 按字符数把整段节拍时长分给各条字幕，保证首尾贴合；
- `captionStyle` 写成 `{"style": "lecture|vlog", "offsetY": 0.14/0.5/0.82}`，
  依次对应参考字幕的顶部/居中/底部；
- 关闭字幕时 `captions=[]`，不写样式。

## 4.1 本地音乐库

`agentcut/library/music.py` 提供最小闭环：

1. `scan_music(dir)`：只扫描目录**顶层**的 mp3/wav/m4a/flac/aac/ogg，
   用 PyAV 读时长、用参考音频的 RMS 口径读响度；结果缓存在
   `<素材库>/.agentcut/music-library.json`，文件大小/修改时间不变时直接复用；
2. `choose_track(tracks, duration, target_lufs=参考响度)`：按响度接近程度
   选曲，目标缺省 -18 dBFS；曲目偏短不淘汰，会循环铺满；
3. `apply_music(ir, track, duration)`：
   - 新增 `a1` 音频轨与一条 `m_music` 媒体；
   - 按曲目长度循环铺满目标时长，最后一段裁到目标结尾；
   - 首段淡入 1.5s、末段淡出 2.0s；
   - 音量按「背景音乐目标 -24 dBFS」反算，钳制在 0.06–0.5；
   - 片段 `origin` 标记 `kind=music` 与 `license=user-provided`。

边界：曲目由用户提供，授权需用户自行确认；不做 BPM/节拍对齐、不做风格
向量匹配，也不复制参考音频。未配置 `--music-dir` 时保留片段原声或静音。

## 5. 自检与质量门

`run_checks(ir, target, mapping_report=..., output=...)` 输出
`kind=auto_quality_check` 报告：`ok / issues / warnings / checks / metrics`。
每条检查带 `id / ok / severity(ok|warning|error) / message / data`。

| id | 检查 | 失败条件 |
|---|---|---|
| format | 画幅/帧率 | 与目标不一致 |
| duration | 时间线时长 | 偏差 >20% 提示，>35% 失败 |
| timeline | 片段连续 | 首段不从 0 开始、空隙/重叠 >0.05s |
| captions | 字幕 | 越界、估算宽度 >0.95（>1.15 失败）、与大标题重叠 |
| duplicates | 重复镜头 | 连续同镜头、复用率 >50% 均只提示 |
| media | 素材文件 | 路径不存在或为空 |
| licenses | 授权 | 免费素材缺少授权标记（提示） |
| black_frames | 黑帧 | 采样灰度 <0.06 占比 >30% 失败，>5% 提示 |
| freeze_frames | 静帧 | 最长静止 ≥5s 提示，≥12s 失败 |
| loudness | 响度 | 偏离目标 >14dBFS 失败，>8dBFS 提示 |

补充规则：

- 画面采样 0.5s 一帧、最多 240 帧；
- 全部为文字卡的成片，黑帧/静帧只提示，不判失败；
- 成片不可解码或没有音轨时，画面/响度检查降级为提示；
- 参考响度优先作为目标，未提供时用 -16 dBFS（RMS 近似）。

修复只处理可确定性的字幕溢出：按字号计算安全字数，截断并加省略号，
然后清空同名工程目录重建一次；其余问题如实写进报告，交付最接近版本。

## 6. 交付目录

```
<out>/
├─ out.mp4
├─ project.agentcut/           # Concat 工程 + project.ir.json + imitation-plan.json
├─ reference-profile.json
├─ imitation-report.json       # 决策/保留/改变/缺口/自检/修复
└─ preview.mp4                 # 默认前 12 秒；无 ffmpeg 时为完整副本
```

`imitation-report.json` 的关键字段：

- `decisions`：计划决策 + 自动决策（时长、素材来源、音乐、自检、样片、导出）；
- `retained / changed / risks`：来自模仿计划；
- `mapping`：方案、槽位统计、缺口与映射警告；
- `music`：选中的曲目、响度、音量、循环段数、匹配分与授权说明；
- `checks`：完整自检报告；
- `repairs`：自动修复记录；
- `deliveryMode` / `qualityGate`：E13-7 运行时质量门结果，`review` 表示
  转人工复核，详见 `docs/p2-16-runtime-quality-gate.md`。

## 7. CLI

```bash
# 最常用：参考视频 + 一句主题
python -m agentcut auto ref.mp4 --topic "手机摄影入门" --out my-video

# 还没有索引素材时，直接给素材目录
python -m agentcut auto ref.mp4 --topic "手机摄影" --material D:/footage

# 已有拆解结果，跳过 ASR
python -m agentcut auto ref.reference.json --topic "手机摄影" --variant fast

# 接入本地音乐目录（扫描顶层音频，选一首铺满）
python -m agentcut auto ref.mp4 --topic "手机摄影" --music-dir "D:\music"

# 质量门：默认 strict，不达标转人工复核并返回 1
python -m agentcut auto ref.mp4 --topic "手机摄影" --quality-mode warn

# 只建工程不导出 / 不生成样片
python -m agentcut auto ref.mp4 --no-export --no-preview
```

退出码：自检或渲染仍有未解决问题时返回 1，但交付目录与报告仍会生成。

真实冒烟（12s、fast 方案、素材库 4 槽全部命中、Concat 1080×1920 导出，
并接入 `--music-dir D:\` 的 4 首 mp3）中，选曲响度 -13.3 dBFS、音量 0.292，
成片带 aac 音轨且时间线校验无问题；自检发现素材片段本身偏暗（黑帧占 62%），
按设计交付成片并写入报告，说明质量门与「最接近版本 + 报告」策略按预期工作。

## 8. 测试

```bash
python scripts/test_imitation_auto.py
```

覆盖：

1. 默认时长（跟参考 / 90s 上限）与字幕样式回落；
2. 字幕生成、长度上限、时间线范围、关闭字幕；
3. 正常 IR 的十项检查与「未导出只提示」；
4. 时长/字幕/素材问题检出，字幕截断修复后不再溢出；
5. 本地音乐库：扫描/缓存、选曲、3s 曲目循环铺满 15s、淡入淡出与音量；
6. 服务层一键管线：假 Adapter + 假检索器，校验交付目录、报告、
   字幕、音频轨与工程 IR。

回归：`test_imitation`、`test_imitation_map`、`test_reference`、
`test_ir_v2`、`test_v2_executor`、`test_e3`、`test_e4` 全部通过。

## 9. 已知边界与下一步

- 音乐：已接本地曲库，只按响度选曲；BPM/节拍对齐、风格向量匹配未做，
  曲目授权需用户确认；
- 字幕：模板脚本，不是针对主题的高质量文案；无逐词时间戳；
- 自检：黑帧/静帧为采样启发，暗调夜景可能被提示；无 OCR 字幕溢出检测；
- 修复：目前只修字幕溢出，其他问题如实交付；
- E13-6：拆解/模仿/全自动三组指标与质量门已完成，
  见 `docs/p2-15-imitation-eval.md`。
