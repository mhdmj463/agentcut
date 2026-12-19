# P2 阶段总结（视觉认知 + IR v2 + 参考视频拆解）

> 日期：2026-12-08
> 范围：P2 / P2.5 / P2.6 全部收尾；只做总结与交接，不改生产逻辑。
> 详细设计见 `docs/p2-00`～`docs/p2-17`，任务清单见 `agent-cut-build-plan.md`。

## 1. 结论

P2 目标是把 AgentCut 从「CLI 能跑通」推进到「有视觉认知、精准 IR、参考视频可模仿、
零基础可一键出片」的底座。**目标已达成**，P3 可以直接在此之上做桌面壳与手动编辑。

| 子阶段 | 目标 | 结果 |
|---|---|---|
| P2 视觉认知 | 视觉向量、多路召回、可解释评分、评测集 | 达成；融合检索与文本持平，视觉增益尚未证明 |
| P2.5 IR v2 | 多轨/变换/关键帧/转场/音频/字幕样式、迁移器、golden | 达成；10 个 golden 零漂移，v2 执行器可用 |
| P2.6 参考视频 | 拆解、模仿计划、素材映射、零基础全自动、评测门 | 达成；E13-1~E13-8 全部落地 |

规模：`agentcut/` 约 13.2k 行 Python，`web/src` 约 2.4k 行 TS/TSX，29 篇阶段文档，
15 个回归脚本。

## 2. 交付物

### 2.1 代码

| 层 | 模块 | 能力 |
|---|---|---|
| 素材库 | `library/` | 探测、切片、ASR、标点、同音纠错、镜头卡、文本/视觉向量、keyword/text/visual/fusion 检索 |
| 约束重排 | `rank.py` | 语义/视觉/时长/景别/质量/多样性/画幅/授权 八项加权 |
| 粗剪 | `cut/` | 断句、停顿/语气词/重复检测、粗剪规划与导出 |
| 脚本装配 | `script.py`、`query.py`、`assemble.py` | 脚本拆句、检索意图、时长填充、缺口降级、原声字幕 |
| IR v2 | `ir_v2.py`、`executor_v2.py`、`schema/` | 多轨/变换/关键帧/转场/音频/字幕样式、校验、Concat 执行 |
| 参考拆解 | `reference/` | 镜头/ASR/视觉/音频/结构/节奏 → `ReferenceProfile` v1 |
| 模仿 | `imitation/` | 节拍骨架、模板脚本、3 方案、素材映射、字幕、自检 |
| 一键全自动 | `services/auto.py` | 拆解→计划→映射→渲染→自检→交付，运行时质量门 |
| 音乐 | `library/music.py` | 本地曲库扫描、响度选曲、循环铺轨、淡入淡出 |
| 评测 | `eval/` | 拆解/模仿/全自动三组指标、suite 聚合、质量门、评测集初始化 |
| 服务化 | `services/`、`server/app.py` | CLI/HTTP 共用编排、FastAPI、SSE、任务中心 |
| 前端 | `web/` | React 19 + TS + Vite，素材库/脚本/时间线/导出四视图 |

### 2.2 文档

- 架构：`p2-00-adr-desktop-shell.md`、`p2-00-p2-readiness.md`、`p2-01-openfilm-audit.md`、
  `p2-02-concat-capability-license.md`、`p2-03-ir-v2.md`；
- 视觉：`p2-04-visual-eval.md`、`p2-05-week1-visual-retrieval.md`、
  `p2-08-week2-visual-rank.md`、`p2-09-week3-annotation.md`；
- IR/执行：`p2-10-ir-v2-implementation.md`；
- 参考视频：`p2-06-openmontage-audit.md`、`p2-07-reference-imitation.md`、
  `p2-11-reference-profile.md`～`p2-17-eval-set-init.md`。

## 3. 验证证据

### 3.1 回归

本轮与 P2.6 直接相关的 9 个脚本全部通过：

```
test_imitation_eval.py
test_imitation_auto.py
test_imitation.py
test_imitation_map.py
test_ir_v2.py
test_v2_executor.py
test_reference.py
test_e3.py
test_e4.py
```

其余 6 个（`test_p0/test_p1_api/test_p2/test_e1/test_e2/test_corrections`）属于
P0/P1/E1/E2 基线，本次未改动其范围，历史记录均通过。

### 3.2 真实素材

- 64s 竖屏口播（720×1280）完成索引→断句→粗剪→装配→导出→字幕，成片
  52.3s、19 条原声字幕、0 黑帧；
- IR v2 10 个 golden 工程构建哈希一致，零漂移；
- 视觉：45/48 镜头有视觉向量（135 帧），文本 48/48、视觉 46/48 全覆盖；
- 参考视频自动出片：12s/1080×1920、4 槽位全部命中、接入本地音乐，Concat
  真实导出成功；自检发现素材片段偏暗（黑帧 62%），质量门按设计转人工复核。

### 3.3 评测

- 三组指标 + suite 聚合 + bootstrap CI + 质量门全部可复现；
- 真实冒烟：reference 自洽 1.0，imitation 结构对齐 0.74，auto 完成率 0
  （因黑帧），质量门正确拦下；
- `eval init-suite` 可从参考片/Profile 生成评测集模板与首轮基线。

## 4. 未达与遗留

| 项 | 状态 | 影响 | 建议 |
|---|---|---|---|
| 视觉增益未证明 | 融合≈文本 | 视觉只做重排，未做主力召回 | 等 300 镜头/100 查询标注完成后再评估 |
| 人工标注 0/47 | 未开始 | κ/ICC 无法计算 | P3 前或并行补 A/B 标注 |
| 真实评测集未采集 | 只有脚手架 | 阈值未冻结 | 用 `eval init-suite` 搭 10–30 条 case |
| 风格向量为空 | `styleEmbedding.ref=None` | 风格余弦 skipped | P3 或 P4 接 CLIP/SigLIP 风格头 |
| 桌面 UX 线框 | 本次补齐 | P3 前置 | 见 `docs/p3-01-ux-wireframe.md` |
| 前端仍是 Web | React 四视图 | 无原生窗口/文件/快捷键 | P3 用 Electron 包壳并迁入 |
| 真实素材偏暗 | 冒烟库限制 | 自动质量门常转复核 | 扩充素材库，或按项目放宽阈值 |

## 5. 对 P3 的输入

P3 可以直接复用：

- **API**：`/api/timeline/load|save`、`/api/projects/*`、`/api/jobs/*`（SSE）、
  `/api/media/stream`、`/api/library/*`；
- **IR v2**：`project.ir.json`、`V2Plan.validate()`、`build_v2()`；
- **服务层**：`services/` 统一编排，CLI 与 HTTP 已共用；
- **前端**：`web/src` 的视图、组件、store 可迁入 Electron renderer；
- **工程目录**：Concat 工程 + `project.ir.json` + `imitation-plan.json` 已能表达
  一次完整交付。

P3 需要新增：

- Electron 主进程/预加载/渲染进程与 sidecar 生命周期；
- 原生项目文件（`.agentcut/`）与打开/保存/最近项目；
- 自动保存、崩溃恢复、脏状态提示；
- 多轨时间线的裁剪/拆分/波纹删除与撤销重做；
- 任务中心与模型管理的桌面入口。

## 6. 经验与风险

- **IR 是合同**：所有编辑先落 IR v2，再交给 Concat；P3 的撤销重做也应基于
  IR 命令，而不是操作 Concat 时间线；
- **质量门前置**：自动出片先过自检/违规/耗时，再决定极简或复核；
- **模型可缺失**：ASR/视觉/文本检索均有降级路径，P3 模型管理要沿用；
- **AGPL**：Concat 独立进程、默认首次下载，P3 打包不得静默随包；
- **Electron 安全**：contextIsolation、sandbox、最小 preload、IPC 白名单是
  P3 的硬门槛。

P2 退出检查：功能、文档、回归、真实素材验证均完成；唯一遗留的 UX 线框已补，
可进入 P3。
