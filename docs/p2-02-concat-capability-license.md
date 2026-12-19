# Concat 能力矩阵与许可证合规

> 状态：审计完成（2026-12-03）
> 对象：Concat 0.2.12 / API 0.2（工具清单见 `concat-api-reference.md`）
> 结论：**能力足以支撑 IR v2 的多轨、关键帧、蒙版、特效、字幕与变速；许可证是 AGPL-3.0，再分发必须先满足合规清单。**

## 1. 基本信息

| 项 | 结论 |
|---|---|
| 版本 | 0.2.12（API 0.2） |
| 实现 | Rust NLE，独立进程 |
| 接口 | MCP stdio / JSON-RPC，共 46 个工具 |
| 许可证 | **AGPL-3.0**（不是宽松许可） |
| 媒体层 | FFmpeg，配置为 LGPL 共享库 |
| 工程单位 | 工程文件夹；时间参数为秒（float）；关键帧位置为 0–1 比例 |
| 编辑语义 | 先改内存，`project_save` 落盘；导出前必须保存 |

## 2. 能力矩阵（按 IR v2 需求）

图例：✅ 直接工具支持；🟡 需 `edit_apply` 命令或组合调用；❌ 当前接口不支持。

### 2.1 工程与媒体

| 能力 | 工具 | 状态 |
|---|---|---|
| 版本/能力探测 | `concat_version` | ✅ |
| 建工程/设画幅 | `project_create` / `project_set_video` | ✅ |
| 打开/保存/关闭/列表 | `project_open/save/close/list/get` | ✅ |
| 导入/探测素材 | `media_import` / `media_probe` | ✅ |
| 替换素材 / 代理 | `edit_apply: replaceClipMedia/setMediaPlaceholder` | 🟡 |

### 2.2 轨道与片段

| 能力 | 工具 | 状态 |
|---|---|---|
| 加轨 | `track_add` | ✅ |
| 删轨 / 轨道标记 | `edit_apply: removeTrack/setTrackFlag` | 🟡 |
| 背景 / 联动 | `timeline_background` / `timeline_linkage` | ✅ |
| 插入 / 批量顺序插入 | `clip_add` / `clips_add_sequence` | ✅ |
| 更新 / 裁剪 / 变速 | `clip_update` / `clip_trim` / `clip_speed` | ✅ |
| 移动 / 删除 / 切分 | `clips_move` / `clips_remove` / `clips_split` | ✅ |
| 源入出点放置 | `clip_add + clip_trim + clips_move` 组合 | 🟡（`srcIn/srcOut` 在命令中会被静默忽略） |

### 2.3 画面与关键帧

| 能力 | 工具 | 状态 |
|---|---|---|
| 位置/缩放/旋转/拉伸 | `clip_transform` | ✅ |
| 画幅适配 | `clip_frame` | ✅ |
| 蒙版 | `clip_masks` / `mask_key_set` | ✅ |
| 防抖 | `clip_stabilize` | ✅ |
| 属性关键帧 | `keyframe_set` / `keyframe_clear`（scale/offset/rotation/stretch/opacity/volume） | ✅ |
| 速度曲线 | `edit_apply: setClipSpeedCurve` | 🟡 |
| 冻结帧 / 增强 / 抠像 | `edit_apply: freezeFrame/setClipEnhanced/setClipCutout` | 🟡 |

### 2.4 文字、字幕、特效

| 能力 | 工具 | 状态 |
|---|---|---|
| 标题 | `title_add` | ✅ |
| 逐词样式 | `title_style_words` / `title_clear_word_styles` | ✅ |
| 批量字幕 | `captions_add` | ✅ |
| 特效列表 / 特效层 | `effects_list` / `effect_layer_add` | ✅ |
| 特效参数关键帧 | `effect_key_set` | ✅ |
| 转场 | `edit_apply: addTransitionClip` | 🟡（无独立工具，需命令通道） |

### 2.5 编辑控制与输出

| 能力 | 工具 | 状态 |
|---|---|---|
| 原子批处理 / 万能编辑 | `edit_apply`（`batch` 原子） | ✅ |
| 撤销 / 重做 | `edit_undo` / `edit_redo` | ✅ |
| 读时间线 | `timeline_read` | ✅ |
| 预览帧 | `preview_frame` | ✅ |
| 导出/状态/等待/取消 | `export_start/status/wait/cancel` | ✅ |
| 模板 | `template_list` / `template_instantiate` | ✅ |

## 3. IR v2 映射结论

| IR v2 字段 | Concat 落点 | 结论 |
|---|---|---|
| 多轨（video/audio/text/effect） | `track_add` + `setTrackFlag` | 可行 |
| transform / opacity | `clip_transform` + `keyframe_set` | 可行 |
| 关键帧 | `keyframe_set` / `effect_key_set` / `mask_key_set` | 可行 |
| 变速曲线 | `edit_apply: setClipSpeedCurve` | 走命令通道 |
| 转场 | `edit_apply: addTransitionClip` | 走命令通道 |
| 蒙版 | `clip_masks` + `mask_key_set` | 可行 |
| 防抖 | `clip_stabilize` | 可行 |
| 音量 / 淡入淡出 | `keyframe_set: volume`，淡入淡出需组合 | 部分可行，需适配 |
| 字幕样式 / 逐词高亮 | `captions_add` + `title_style_words` | 可行 |
| 特效 | `effect_layer_add` + `effect_key_set` | 可行 |
| 导出（编码/CRF/分辨率/HDR） | `export_start` | 可行 |
| 音画分离 / 重挂 | `edit_apply: detachAudio/reattachAudio` | 走命令通道 |

**结论：IR v2 规划字段基本都有落点，但约三分之一要走 `edit_apply` 命令通道，不是独立工具。**
适配层需要同时封装「工具」与「命令」两条路径，并统一回读校验。

## 4. 已知坑（来自实测）

1. `path` 是**工程文件夹**，不是文件；`media_probe` 例外，参数是文件；
2. 时间用秒；关键帧用 0–1 比例，二者不能混；
3. 命令里传 `srcIn/srcOut` 会被静默忽略，必须显式裁剪；
4. 编辑先落内存，`project_save` 才写盘，导出前必须保存；
5. 被拒绝的编辑返回纯文本 `code: failed`，不是 JSON；
6. 同名工程会导致 `exit 3`，导出前需检查并加后缀。

## 5. AGPL-3.0 合规清单

> 前提：用户已允许再分发 Concat，但**允许再分发 ≠ 免除 AGPL 义务**。

### 5.1 分发方式与义务

| 方式 | 做法 | 义务 |
|---|---|---|
| A. 首次启动从上游下载 | 默认方案 | 不随包分发 Concat，只需展示来源、版本、许可证与校验值 |
| B. 随安装包分发二进制 | 需用户明确选择 | 提供对应源码或书面要约、AGPL 全文、修改说明、不得附加额外限制 |
| C. 修改 Concat 源码 | 单独维护补丁 | 修改版必须以 AGPL 公开源码，并提供构建方式 |

推荐默认 A：降低合规成本，也能让用户自选版本。
若产品要求「干净机器一键安装」，再启用 B，并把合规材料纳入发布流水线。

### 5.2 工程边界

- Concat 以**独立进程**运行，通过 stdio/JSON-RPC 通信；
- 不静态链接、不 `import` Concat 源码、不把其代码复制进 AgentCut；
- 不把 AgentCut 的私有代码放进 Concat 进程地址空间；
- 进程边界是否构成「衍生作品」需法务确认，工程上按最保守方式设计。

### 5.3 必须交付的材料

1. `LICENSES/AGPL-3.0.txt`；
2. `THIRD_PARTY_NOTICES.md`：Concat 名称、版本、来源 URL、许可证、是否修改；
3. 若分发二进制：对应源码压缩包或有效期不少于三年的书面要约；
4. 若修改：补丁、修改说明、构建脚本；
5. 安装向导与「关于」页面展示上述信息。

### 5.4 网络条款（AGPL §13）

若未来把**修改后的 Concat** 以网络服务方式提供给用户（例如远程 MCP/HTTP 渲染），
必须向使用者提供对应源码。当前设计是本地 stdio，不触发该条；一旦改成远程服务，需要重新评估。

### 5.5 FFmpeg（LGPL）

- 保持动态链接，不静态合并；
- 随包提供 LGPL 文本与 FFmpeg 来源；
- 确认构建未启用 GPL 组件（如 x264 的 GPL 构建），否则整体升级为 GPL；
- 允许用户替换 FFmpeg 共享库（LGPL 的反锁定要求）。

## 6. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| AGPL 定性争议 | 无法闭源分发或被迫开源 | 独立进程 + 不链接；法务确认；默认不随包 |
| 上游版本漂移 | 工具名/参数变化 | `concat_version` 能力探测 + 适配层版本矩阵 |
| 命令通道不稳定 | `edit_apply` 行为变化 | 封装 + golden 回归 + 失败降级 |
| FFmpeg 许可误配 | 整体 GPL | CI 检查构建参数与许可证清单 |
| 用户环境缺失 Concat | 无法出片 | 首次启动引导下载/自备路径/明确诊断 |

## 7. 结论

- **能力**：46 个工具覆盖 IR v2 的主要需求，转场/速度曲线/音画分离走 `edit_apply`；
- **许可**：AGPL-3.0，默认「首次启动下载、不随包」以降低义务；若随包必须完整合规；
- **架构**：Concat 永远是独立执行器，AgentCut 不链接其代码；
- **下一步**：P2.5 先做 IR v2 → Concat 的适配与 golden 回归，再扩桌面编辑。
