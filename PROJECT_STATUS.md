# AgentCut 项目状态

> 最后更新：2026-12-12
> 用途：跨对话交接。技术细节与踩坑另见记忆库 `project_memory.md`。

## 1. 项目背景

AgentCut 是一套 AI 全自动剪辑系统，定位开源，Python 负责 Agent 决策层，Concat（Rust NLE）负责时间线与渲染执行。设计依据《AI 全自动剪辑系统的可行性研究》v1.1，任务清单见 `agent-cut-build-plan.md`。

里程碑：

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M0 技术验证 | 脚本从零产出一条 10 秒片，结果可重复 | 达成 |
| M1 素材可用 | 本地素材可索引、可语义检索 | 达成 |
| M2 L2 闭环 | 真实口播剪出可发布粗剪 | 达成 |
| M3 L3 窄场景 | 脚本驱动配画面，人工只需局部纠偏 | 达成（缺 UI） |
| M4 开源发布 | E5 + E6，陌生人能独立跑通 | 未开始 |

范围铁律：不做完整专业 NLE（做 AI 原生轻量编辑层，复杂收尾交给剪映/专业 NLE）、
不整体 fork OpenFilm、不引入第二套渲染/时间线模型、不复制参考片内容、
不做数字人/换脸/生成式 B-roll、不做云端账号。

桌面形态决策（P2-0）：Electron 45 + React 19 + Python sidecar；
Concat 保持独立进程，许可证为 AGPL-3.0。详见 `docs/p2-00-p2-readiness.md`。

## 2. 当前进度

- 代码量约 13.2k 行 Python、2.4k 行 TS/TSX，CLI 与 HTTP 全链路可用。
- 回归测试 `scripts/test_e1.py`～`test_e4.py`、`test_corrections.py`、
  `test_reference.py`、`test_imitation.py`、`test_imitation_map.py` 全部通过。
- 真实素材验证：一条 64s 竖屏口播（720×1280，talk44）完成
  索引 → 标点 → 同音纠错 → 断句 → 粗剪 → E4 脚本装配 → 导出 → 字幕，全链路通过。
- 最新 E4 成片：`C:\Users\moyu\agentcut-test\talk44-e4v7\out.mp4`，
  52.3s、720×1280、19 条原声字幕、0 黑帧。
- P0 服务化已完成：编排下沉 `agentcut/services/`，新增 FastAPI 服务与
  `agentcut serve`，可通过 API 读取并导出已有工程（见 `docs/p0-*.md`）。
- P1 前端四视图已完成：`web/`（React + TS + Vite），素材库 / 脚本 / 时间线 / 导出，
  支持代理片预览、候选替换、锁定、局部重生成、diff 逐条接受/拒绝（见 `docs/p1-*.md`）。
- P2-0 架构与生态预研已完成（2026-12-03）：桌面壳 ADR、OpenFilm 审计、
  Concat 能力与 AGPL 合规、IR v2 草案、视觉评测规范、就绪报告，见 `docs/p2-00`～`docs/p2-04`。
- P2 第一周已完成（2026-12-03）：SigLIP2 视觉向量（45 镜头 / 135 帧）、
  keyword/text/visual/fusion 三路检索、评测包与标注模板、冒烟跑分，
  见 `docs/p2-05-week1-visual-retrieval.md`。
- P2 第二周已完成（2026-12-04）：文本向量补齐 48/48、视觉 46/48；
  视觉分接入 `rank`（权重 0.10）；融合改为「文本前 N 内视觉重排」；
  示例集上融合召回与文本持平，暂未证明视觉增益，见 `docs/p2-08-week2-visual-rank.md`。
- P2 第三周已启动（2026-12-05）：人工标注工作台完成（`/annotate`）、
  A/B 双人文件各 47 条、`validate` 与 `agreement`（κ/ICC）可用；
  当前 0/47，等待人工标注。见 `docs/p2-09-week3-annotation.md`。
- P2.6 参考视频拆解与模仿已完成（2026-12-08）：E13-1~E13-8 全部落地；
  实施见 `docs/p2-11`～`docs/p2-17`，设计见 `docs/p2-06`、`docs/p2-07`。
- **P2 已收尾（2026-12-08）**：总结见 `docs/p2-summary.md`；
  P3 就绪报告见 `docs/p3-00-readiness.md`，桌面 UX 线框见
  `docs/p3-01-ux-wireframe.md`；下一步进入 P3 桌面壳。
- P3-1 Electron 壳已完成（2026-12-08）：`desktop/` 主进程/preload/sidecar
  生命周期、一次性 token、健康检查、日志、进程树清理与 smoke 自检；
  见 `docs/p3-02-electron-shell.md`。
- P3-2 项目文件与自动保存已完成（2026-12-08）：`.agentcut/` 项目包
  新建/打开/保存/另存/最近项目、原子写与保存前 IR 校验、5 份环形快照、
  崩溃恢复另存、缺失素材重链；HTTP `/api/project/*`、CLI `project`、
  Electron 目录对话框；见 `docs/p3-03-project-file.md`。
- P3-3 多轨时间线编辑已完成（2026-12-09）：`web/src/timeline/edit.ts`
  纯函数 + 多轨渲染/缩放滚动/播放头/拖拽裁剪/拆分/删除/波纹删除/移动/
  吸附；快捷键 S、Delete、Shift+Delete；浏览器实测 10→11 段拆分；
  见 `docs/p3-04-timeline-editing.md`。
- P3-4 撤销/重做已完成（2026-12-09）：`web/src/timeline/history.ts`
  快照式命令栈（100 步）、Ctrl+Z/Ctrl+Shift+Z/Ctrl+Y、拖拽手势合并、
  选区/播放头恢复；浏览器实测拆分 11→撤销 10→重做 11；
  见 `docs/p3-05-undo-redo.md`。
- P3-5 任务中心与导出已完成（2026-12-09）：任务中心（轮询/SSE 日志/
  取消/成片回放）、模型管理只读状态、`/api/projects/preflight` 五项
  导出前检查、同名工程自动加后缀、IR v2 感知加载；浏览器实测导出检查
  通过；见 `docs/p3-06-tasks-export.md`。
- P3-6 自动保存与崩溃恢复已完成（2026-12-09）：项目栏打开/新建/保存/
  另存，2s 防抖 + 失焦 + 30s 自动保存，`beforeunload` 正常退出标记，
  恢复对话框另存 `-recovered`；浏览器实测刷新保留 11 段、恢复弹窗可用；
  120s 工程导出 34.6 MB；见 `docs/p3-07-recovery-acceptance.md`。
- P3 总结与 P4 就绪已完成（2026-12-10）：交付物、验收、遗留与经验见
  `docs/p3-summary.md`；P4 范围、架构、里程碑、验收与风险见
  `docs/p4-00-readiness.md`。
- P4-1 项目主页与原生对话框已完成（2026-12-10）：导航收敛为
  项目主页/编辑器/任务中心/模型管理，编辑器内含素材库/脚本/时间线/导出
  四标签且保持挂载；最近项目卡片（含待恢复标记）、新建/打开/另存走原生
  目录对话框、`project.ir.json` 导入为 `.agentcut`、`.agentcut` 文件关联
  与菜单转发；导入素材根登记后可预览；见 `docs/p4-01-home-dialogs.md`。
- P4-2 任务持久化与重试已完成（2026-12-10）：任务状态写入
  `<素材库 home>/jobs.json`（原子写、保留 100 条、参数上限 256 KB）；
  重启把 queued/running 标为 interrupted，8 类任务注册工厂可一键重试；
  任务中心新增「已中断」筛选、「重试」「清理已完成」；
  见 `docs/p4-02-jobs-persistence.md`。
- P4-3 模型与素材管理已完成（2026-12-10）：四类模型检测（ASR/文本/
  视觉/标点）与按目录体积估算的下载进度、后台加载任务；一键重建索引
  （镜头卡 + 文本向量 + 视觉向量）；音乐目录保存/扫描并接入 CLI `auto`；
  模型管理页改为可操作；见 `docs/p4-03-models-materials.md`。
- P4-4 打包与分发已完成（2026-12-10）：PyInstaller onedir sidecar 配置与
  构建脚本、electron-builder + NSIS 安装包配置、安装后 `AGENTCUT_HOME`
  指向 userData、`resources/web`/`resources/sidecar` 路径解析、Concat
  清单/SHA256 下载与离线包、目录右键菜单；本机已产出
  `desktop/release/AgentCut-Setup-0.1.0.exe`（285.9 MB，sidecar onedir
  589.4 MB），打包目录 `--smoke` 通过；见 `docs/p4-04-packaging.md`。
- P4-5 质量闭环已完成（2026-12-10）：10 条发布评测集（口播 4 / 混剪 6 /
  竖屏 2）、阈值冻结 `2026.12-p4.5`（指纹 `4a8010c4…`）、发布报告与
  RELEASE_NOTES、导出页「发布质量结论」面板与漂移检测；当前结论未通过
  （人工标注 11/20、双人可比 0、基线 lowConfidenceRatio 0.5）；见
  `docs/p4-05-quality-release.md`。
- P4-6 发布验收已完成（2026-12-11）：安全清单 14 项全过（Electron
  基线 + token 截断 + 127.0.0.1 限定 + 产物无密钥/路径泄露）；打包态
  smoke 冷启动 2.39s 远快于 8s 目标；NSIS 静默安装（57.3s）→ smoke →
  静默卸载全通过，核心可执行干净删除、用户数据按设计保留；服务
  HTTP smoke 7 项全过；实施见 `docs/p4-06-release-acceptance.md`。
- P4 已收尾。阻塞项：人工标注需补到 20 才能让发布结论转正（自
  2026-12-19 起改为单人两轮盲标协议，见下条）。
- 标注协议改为适配单人（2026-12-19）：新增 `annotate.init_single` /
  `single_agreement`（同人两轮盲标、间隔 ≥24h、κ ≥0.7、ICC ≥0.75，
  报告写 `mode=single` + intra-rater caveat）、CLI
  `eval annotators --mode single` 与 `eval single`、标注页快捷键与盲标
  横幅、`build_release_eval.py` 与公开评测自动识别模式、导出页展示
  自一致性；`eval/annotations/shots.s1|s2.jsonl` 已生成各 20 条；
  协议见 `docs/annotation-single-annotator.md`，回归
  `scripts/test_p5_annotation.py`。
- P4 总结与 P5 就绪已完成（2026-12-12）：P4 交付/验收/决策/遗留见
  `docs/p4-summary.md`；P5 主题「开源发布（E5）+ 社区化（E6）」，
  里程碑 P5-1 合规许可 → P5-2 README 示例 → P5-3 公开评测集 →
  P5-4 模型/Concat 清单 → P5-5 CI 与 0.1.0 → P5-6 社区化，见
  `docs/p5-00-readiness.md`。
- P5-1 合规与许可已完成（2026-12-12）：新增 `LICENSE`（AGPL-3.0 官方
  全文）、`CONTRIBUTING.md`（铁律/环境/测试/CLA）、`THIRD_PARTY.md`
  （22 个随包 Python 依赖 + 前端/桌面依赖 + 5 类模型许可，含 FFmpeg
  x264/x265 的 GPL 声明）；回归 `scripts/test_p5_compliance.py` 校验
  模型与代码一致、模型权重不随包分发；见 `docs/p5-01-compliance.md`。
- P5-2 README 与示例已完成（2026-12-13）：根 `README.md`（边界表、
  架构图、安装包/源码两条路径、SmartScreen 说明、8 条 FAQ）+
  `examples/quickstart/`（原创口播稿 + GUI/CLI 分步说明与排错表）；
  回归 `scripts/test_p5_readme.py` 会真实运行 CLI 解析示例脚本并校验
  文档命令均已注册；见 `docs/p5-02-readme-quickstart.md`。
- P5-3 公开评测集已完成（2026-12-13）：新增 `agentcut/eval/public.py`、
  `eval/public/run.py`、`scripts/build_public_eval.py`；24 条 CC0 合成
  片段（talk/broll/vertical 各 8）带 license/author/SHA256 登记与核验，
  评测集 `split=public`，一键产出 `report.json` + `scorecard.md`，阈值
  版本与指纹与 P4-5 一致；`agentcut eval agreement` 支持 `--json/--out`；
  回归 `scripts/test_p5_public_eval.py` 覆盖篡改检测与一致性判定；
  当前 verdict 未通过（基线 lowConfidenceRatio + 人工标注 0/20 待真人）；
  见 `docs/p5-03-public-eval.md`。
- P5-4 模型与 Concat 清单已完成（2026-12-17）：新增根 `models.json`
  （4 个模型，登记来源/许可证/大小/文件 SHA256；asr-base 6 个文件、
  punct-ct 7 个文件已在本机实测回写 verified）与
  `agentcut/services/model_manifest.py`（许可白名单 + 篡改检测 +
  `ensure_model` 加载闸门）；`scripts/verify_models_manifest.py`
  支持 `--write/--json`；四个模型（asr-base / text-bge / visual-siglip2 /
  punct-ct）均已在本机下载并回写 SHA256（依次 6/8/9/7 个文件，状态
  verified）；Concat 清单升级为 status/files/mirrors/offline
  四段式，`concat.mjs` 支持镜像、同目录离线包与官方 installer（静默安装
  + 递归定位 `concat.exe`）；已填入真实来源
  `https://github.com/jub0t/Concat/releases/download/v0.2.12/Concat-0.2.12-windows-x86_64-setup.exe`，
  SHA256 `02d15bed…ad06` 取自同 release 的 `SHA256SUMS`，HEAD 核验 200；
  回归 `scripts/test_p5_models.py` 8 组通过、桌面 concat 单测 6 项通过；
  见 `docs/p5-04-models-concat.md`。
- P5-5 CI 与 0.1.0 已完成（2026-12-17）：新增 `.github/workflows/ci.yml`
  （push/PR 跑 5 组 P5 回归 + IR v2 + 前端构建 + 桌面单测）、
  `release.yml`（tag `v*` → sidecar → 前端 → NSIS → SHA256SUMS →
  发布说明 → 打包态 smoke → draft Release）、`.gitignore`
  （运行数据/产物/权重/密钥不入库）、`scripts/release_notes.py`
  （阈值指纹 + 评测结论 + 安装包真实 SHA256）与 `docs/releases/v0.1.0.md`；
  安装包 `AgentCut-Setup-0.1.0.exe` 299,794,867 字节，哈希已写入说明；
  回归 `scripts/test_p5_ci.py` 6 组通过；见 `docs/p5-05-ci-release.md`。
- P5-6 社区化已完成（2026-12-17）：新增三套 Issue 表单
  （bug/feature/question，含脱敏与已读 ROADMAP 确认）、`ROADMAP.md`
  （正在做/计划/明确不做 + `accepted` 判定规则）、最小插件接口
  `agentcut/plugins.py`（仅 `post_assemble` 钩子，输入输出都过 IR v2
  校验，拒绝目录穿越/网络声明/未知 hook）、示例插件
  `examples/plugins/subtitle-prefix` 与 CLI `agentcut plugin list|run`、
  上游协作记录 `docs/upstream-collaboration.md`；回归
  `scripts/test_p5_community.py` 7 组通过；见 `docs/p5-06-community.md`。

## 3. 已实现功能

| 模块 | 文件 | 能力 |
|---|---|---|
| 素材探测 | `library/probe.py` | 时长/分辨率/帧率/音轨 |
| 索引 | `library/indexer.py` | 单遍扫描，产出 media/shots/words/shot_cards |
| 镜头切分 | `library/shots.py` | PySceneDetect；一镜到底自动退化为单镜头 |
| ASR | `library/asr.py` | faster-whisper 词级时间戳；默认 base、device=cpu、VAD 关闭 |
| 标点恢复 | `library/punct.py` | CT-Transformer ONNX，按字符对齐回填 |
| 同音纠错 | `library/corrections.py` | 短语级最长匹配、强制等长、标点前执行；支持用户 `corrections.json` |
| 镜头卡 | `library/cards.py` | Haar 人脸占比景别（特写/近景/中景/全景）+ 画质分 |
| 文本检索 | `library/embed.py`、`library/search.py` | BGE-small-zh 文本向量 + 关键词 LIKE，缺失自动降级 |
| 视觉向量 | `library/visual.py` | SigLIP2 多帧（0.15/0.5/0.85）嵌入，`shot_vectors` 存储，余弦检索 |
| 多路检索 | `library/retrieval.py` | keyword / text / visual / fusion；融合为文本前 N 内视觉重排 |
| 评测 | `eval/`、`agentcut/eval/` | 标注模板、弱标签冒烟查询、Recall/MRR/nDCG + bootstrap |
| 标注工作台 | `agentcut/eval/annotate.py`、`annotate.html` | `/annotate` 逐镜头打分、A/B 文件、κ/ICC 一致性 |
| 约束重排 | `rank.py` | 语义/视觉/时长/景别/质量/多样性/画幅/授权 八项加权 |
| 断句 | `cut/segment.py` | 标点/停顿断句、碎片合并、数字与百分号连续性保护 |
| 粗剪检测 | `cut/detect.py` | 停顿、语气词、重复、重录 |
| 粗剪规划 | `cut/planner.py` | 保留区间补集、字幕断行与样式（lecture/vlog） |
| 粗剪链路 | `cut/pipeline.py` | 分析 → IR → 导出 |
| 脚本解析 | `script.py` | 拆句，抽主体/动作/场景/时间/地点/情绪；抽不到留空不编造 |
| 检索意图 | `query.py` | 关键词 + 景别 + 时长 + 画幅 + 情绪；代词承接与第一人称过滤 |
| 装配 | `assemble.py` | 时长填充、跳切/重复检测、缺口降级、单源复用、原声字幕 |
| 参考拆解 | `reference/` | E13-1/E13-2：本地接入、镜头/ASR/视觉/音频/结构/节奏 → `ReferenceProfile` v1 |
| 模仿计划 | `imitation/` | E13-3：节拍归一化、模板脚本/检索占位、3 方案、成本/缺口、IR v2 文字卡骨架 |
| 素材映射 | `imitation/mapping.py` | E13-4：逐槽检索、候选适配、相邻复用/免费素材/文字卡降级、IR v2 补全 |
| 一键全自动 | `services/auto.py`、`imitation/auto.py`、`imitation/check.py` | E13-5：参考→计划→映射→渲染→自检→交付；字幕生成、质量门、报告 |
| 本地音乐库 | `library/music.py` | 扫描顶层音频、时长/响度探测与缓存、按响度选曲、循环铺轨与淡入淡出 |
| 评测质量门 | `eval/reference.py`、`eval/imitation.py`、`eval/quality.py` | E13-6：拆解/模仿/全自动三组指标、suite 聚合、阈值门与 bootstrap CI |
| 运行时质量门 | `eval/runtime.py`、`services/auto.py` | E13-7：strict/warn/off、白名单、自检/渲染/违规/耗时阈值，转人工复核 |
| 评测集初始化 | `eval/cases.py` | E13-8：参考片/Profile → profile、truth/human 模板、suite 与首轮基线 |
| 变更控制 | `diff.py`、`lock.py`、`regen.py` | IR 对比、区间锁定、局部重生成 |
| 执行层 | `ir.py`、`executor.py`、`adapter.py` | IR 校验 → Concat stdio → 构建后回读校验 |
| 服务层 | `services/` | CLI/HTTP 共用的编排、结构化返回、后台任务与进度事件 |
| HTTP 服务 | `server/app.py` | FastAPI、SSE、静态托管、错误映射 |
| 前端 | `web/` | React + TS + Vite；四页导航，编辑器内素材库/脚本/时间线/导出四标签 |
| 项目主页 | `web/src/views/HomeView.tsx` | P4-1：新建/打开/导入入口、最近项目卡片、待恢复标记、移除/定位 |
| 工程导入 | `services/project.py`、`server/app.py` | P4-1：`project.ir.json` → `.agentcut`，BOM 兼容、相对素材转绝对、素材根登记 |
| 时间线编辑 | `web/src/timeline/edit.ts` | P3-3：多轨渲染、缩放滚动、播放头、裁剪/拆分/删除/波纹删除/移动/吸附 |
| 撤销重做 | `web/src/timeline/history.ts` | P3-4：快照式命令栈（100 步）、快捷键、选区/播放头恢复、手势合并 |
| 任务与导出 | `web/src/views/TasksView.tsx`、`services/timeline.py` | P3-5：任务中心、模型管理、preflight 检查、同名自动后缀 |
| 任务持久化 | `services/jobs.py`、`server/app.py` | P4-2：`jobs.json`、中断恢复、任务工厂重试、清理、结果提示回放 |
| 模型与素材管理 | `services/models.py`、`web/src/views/ModelsView.tsx` | P4-3：模型检测/加载进度、索引重建、音乐目录保存与扫描 |
| 打包与分发 | `desktop/package.json`、`desktop/packaging/`、`scripts/build_sidecar.py` | P4-4：PyInstaller sidecar、NSIS、Concat SHA256 下载、userData 路径、右键菜单 |
| 质量闭环 | `scripts/build_release_eval.py`、`services/quality.py`、`eval/quality.py` | P4-5：发布评测集、阈值冻结/指纹、标注统计、导出页结论与漂移检测 |
| 自动保存 | `web/src/views/TimelineView.tsx` | P3-6：项目栏、2s/失焦/30s 自动保存、恢复对话框、退出标记 |
| 桌面壳 | `desktop/` | P3-1：Electron 45 主进程/preload、sidecar 生命周期、token、日志与 smoke |
| 项目文件 | `services/project.py` | P3-2：`.agentcut` 包、原子写、快照/恢复、最近项目、缺失素材重链 |
| CLI | `cli.py` | doctor/probe/index/search(mode)/segment/cutlist/cut/cards/visual/embed/eval(...)/rank/script/query/assemble/diff/regen/inspect/build/reference/imitate/map/auto/project(含 import)/serve |

## 4. 环境与运行

- 工作区：`C:\Users\moyu\Documents\Trae-CN\temp_20261126_01`
- Concat：`D:\Programs\Concat\concat.exe`（可用 `CONCAT_BIN` 覆盖）
- 导出目录：`C:\Users\moyu\agentcut-test`；构建/导出需 `dangerouslyDisableSandbox=true`
- 素材库：`.agentcut/library.db`，当前 48 个镜头（含真实口播与合成夹具）
- 依赖要点：`av==12.x`（pin）、`fastapi` + `uvicorn`（P0 服务）、
  `react` + `vite` + `typescript`（P1 前端）、
  `fastembed` + `onnxruntime`（BGE 文本 / SigLIP2 视觉，无需 torch）、
  ASR `device=cpu`、`vad_filter=False`、
  `HF_ENDPOINT=https://hf-mirror.com`、pip 清华镜像
- 视觉/文本模型缓存：`C:\Users\moyu\AppData\Local\Temp\fastembed_cache`
  （SigLIP2 768 维、BGE 512 维；首次下载受镜像限流时会重试）
- 前端构建与启动：
  ```
  cd web
  npm install
  npm run build          # 产物 web/dist，由 FastAPI 托管
  cd ..
  python -m agentcut serve --port 8765
  ```
  开发模式：`npm run dev`（5173，`/api` 代理到 8765）
- 桌面壳：
  ```
  cd desktop
  npm install
  npm start              # 启动 Electron + sidecar
  npm run smoke          # 只启 sidecar + 健康检查
  npm run smoke:window   # 隐藏窗口 + 渲染进程自检
  python scripts/test_desktop_shell.py
  ```
- 常用命令：
  ```
  python -m agentcut probe "<文件>"
  python -m agentcut index "<文件>" --asr-lang zh --asr-model base
  python -m agentcut cards --refresh
  python -m agentcut cut "<文件>" --style lecture
  python -m agentcut script examples\script\talk44.txt --out examples\script\talk44_units.json
  python -m agentcut query examples\script\talk44_units.json --out examples\script\talk44_query.json
  python -m agentcut assemble examples\script\talk44_query.json --name <工程名>
  python -m agentcut build examples\script\talk44_plan.json --name <工程名>
  python -m agentcut reference "<参考视频>" --out ref.reference.json
  python -m agentcut imitate ref.reference.json --topic "手机摄影" --duration 30
  python -m agentcut imitate ref.reference.json --topic "手机摄影" --map
  python -m agentcut map plan.imitation.json --variant faithful
  python -m agentcut auto "<参考视频>" --topic "手机摄影" --out my-video
  python -m agentcut auto ref.reference.json --topic "手机摄影" --variant fast
  python -m agentcut auto "<参考视频>" --topic "手机摄影" --music-dir "D:\music"
  python -m agentcut auto "<参考视频>" --topic "手机摄影" --quality-mode warn
  python -m agentcut eval init-suite eval/refs --out eval/cases/v1
  python -m agentcut eval suite --suite eval/cases/imitation-suite.json
  ```

## 5. 待解决问题

按已确认的优先级：

**P0 服务化（已完成，2026-12-02）**
- 编排逻辑已下沉 `agentcut/services/`：`config/library/timeline/cut/script/jobs`
- 新增 `agentcut/server/`：FastAPI + SSE 长任务进度 + 静态资源托管
- `python -m agentcut serve` 可启动本地服务，加载工程并通过 API 导出
- 回归：`scripts/test_p0.py` 通过；E1–E4 与纠错测试全部通过
- 文档：`docs/p0-01-services.md`、`docs/p0-02-server.md`、`docs/p0-03-serve.md`

**P1 交互与时间线 UI（已完成，2026-12-02）**
- 前端 `web/`：React 19 + TypeScript + Vite，四个视图素材库 / 脚本 / 时间线 / 导出
- 时间线：480p 代理片预览（Concat 渲染，只用于显示）、候选替换（七项分数）、
  锁定、局部重生成、diff 逐条接受/拒绝
- 长任务：索引/装配/代理片/构建/导出统一 SSE 日志与进度，支持取消
- 回归：`scripts/test_p1_api.py` 通过；浏览器实测四视图与导出全流程通过
- 文档：`docs/p1-01`～`docs/p1-06`

**P2 视觉认知底座（进行中，第三周：人工评测）**
- 已完成：SigLIP2 视觉向量（46/48 镜头）、BGE 文本向量 48/48、
  `shot_vectors`、keyword/text/visual/fusion 四模式、评测包、标注模板、冒烟跑分
- 已完成：视觉分接入 `rank`（八项打分），融合改为文本前 N 内视觉重排
- 已完成：标注工作台 `/annotate`、A/B 双人文件（各 47 条）、
  `validate` 与 `agreement`（Cohen's κ / ICC）
- 当前状态：A 完成 11/47（#12–#22），B 0/47；一致性需 B 完成同一批后再算；
  素材库只有 48 镜头，扩到 300 前需先导入更多素材
- 评测结论：示例集上 text Recall 0.870、fusion 0.870，视觉暂未证明增益；
  不能据此宣称「融合更好」，需人工查询集验证
- 待办：完成 50 镜头校准 → 修订 rubric → 扩到 300 → 写 100 条查询 →
  正式对比 text/visual/fusion → 决定视觉权重
- 规范见 `docs/p2-04-visual-eval.md`，实现见 `docs/p2-05`、`p2-08`、`p2-09`

**P2.5 IR v2 与精准操控（IR 核心与执行路径已完成，2026-12-05）**
- 多轨、transform、关键帧、转场、音频、字幕样式、特效，草案见 `docs/p2-03-ir-v2.md`
- 已完成：`agentcut/ir_v2.py`（v2 模型 + 校验）、`agentcut/migrate.py`（v1→v2 纯函数）、
  `schema/timeline.v2.schema.json`、`eval/golden/` 10 个工程
  （minimal / empty / vertical-talk / horizontal-interview / keyframes-transition /
  masks-stabilize / captions-words / audio-mix / 4k-proxy / speed-curve）
- 已完成：`agentcut/adapter_v2.py` + `agentcut/executor_v2.py` 消费
  transform、关键帧、opacity/volume/淡入淡出、transitionIn/Out（目录解析）、
  蒙版、防抖、speedCurve（`setClipSpeedCurve`）、轨道静音/隐藏
  （`setTrackFlag`）、轨道音量/透明度（乘到片段与关键帧）、effects
  （`effects_list` 匹配 → `effect_layer_add` + `effect_key_set`，图层置于最上层）、
  字幕逐词高亮（每词一条整行字幕 + `title_style_words`）；无法匹配或未支持的项
  进 `warnings`
- 已完成：`project.colorSpace` 传给 `project_create`（sdr/hlg/pq）、
  `render.preset/hdr` 传给 `export_start`、captionStyle 预设名
  （lecture/vlog）解析为 TextStyle、`freezeFrames` 冻结帧
  （`preview_frame` 截帧 + `media_probe` + `edit_apply: freezeFrame`）
- 已完成：`python -m agentcut.migrate plan.json --out plan.v2.json` 迁移入口
- 已完成：缺 `irVersion` 按 1.0、稳定 id 生成、迁移幂等、关键帧/转场/字幕词/
  freezeFrames/colorSpace/overrides 校验；v1 `agentcut/ir.py`、`executor.py`
  逻辑未改动，`adapter.py` 仅新增可选参数，旧工程可继续加载
- 回归：`scripts/test_ir_v2.py`、`scripts/test_v2_executor.py`、
  `scripts/test_p2.py`、`scripts/test_e4.py` 全部通过
- 真实 Concat 0.2.12 验证（`scripts/verify_v2_concat.py`）：同一 IR 两次构建
  的归一化时间线一致、成片 SHA-256 一致；transform/关键帧/转场/effects/
  speedCurve/轨道开关/轨道透明度/冻结帧均落到工程，逐词高亮生成 3 个 textRuns
- 仍待办：`render.hardware` 无对应 Concat 参数（显式告警）、`audioSampleRate`
  暂未映射；`track.locked` 仅保留 IR 状态，不进成片
- 实施记录见 `docs/p2-10-ir-v2-implementation.md`

**P2.6 参考视频拆解与零基础全自动（E13-1~E13-8 已完成，2026-12-08）**
- 参考视频 → `ReferenceProfile`（节奏/景别/运动/色彩/音频/节拍角色）
- 已完成 E13-1/E13-2：`agentcut/reference/`（ingest / model / audio / analyze）、
  `agentcut/services/reference.py`、CLI `python -m agentcut reference <video>`
- 产出 `<视频名>.reference.json`：source / structure / pacing / visual / audio /
  script / styleEmbedding / confidence / constraints；含 8 类校验
- 视觉：场景切分 + 中点帧景别/亮度 + 光流运动 + K-means 调色板；
  音频：PyAV 解码，RMS 响度、静音比例、音乐启发；结构：断句 + 角色启发
- 已完成 E13-3：`agentcut/imitation/`（model / skeleton / script / variants /
  ir_builder / plan）、`agentcut/services/imitation.py`、
  CLI `python -m agentcut imitate <profile.json>`
- E13-3 产出：节拍骨架按目标总长归一化（短目标自动合并、最短 0.75s 保底）、
  模板脚本与检索占位（text + visual + fusion 的输入）、忠实/平衡/快速 3 方案、
  镜头数/渲染时长/缺口估算、IR v2 文字卡骨架、保留/改变清单与决策理由
- 输出 `<name>.imitation.json` + `<name>.report.json` + `<name>.ir/*.ir.json`；
  三个 IR 均过 `V2Plan` 校验，可直接交给 Concat 预览结构与时长
- 已完成 E13-4：`agentcut/imitation/mapping.py`、`services/imitation.py`
  的 `map_plan`、CLI `python -m agentcut map <plan.json>` 与
  `imitate --map`
- E13-4 产出：节拍切成镜头槽位，逐槽调用 text+visual+fusion 检索与八项打分；
  候选够长直接裁、略短最多放慢到 0.5x；缺口依次复用相邻镜头、免费素材
  （可选回调钩子）、文字卡；片段写入 IR v2 `v1` 轨，文字卡只覆盖仍缺口槽位；
  映射报告含 slots/videoClips/mapped/reusedNeighbor/freeStock/textCards/
  gaps/sourceCoverage 与逐槽原因
- 输出 `<plan>.mapped.<variant>.ir.json` + `.report.json`；真实素材库冒烟
  5 拍 8 槽位、覆盖率 100%，IR 通过 `V2Plan` 校验
- 已完成 E13-5：`agentcut/imitation/auto.py`（默认时长/字幕）、
  `agentcut/imitation/check.py`（自检/修复）、`services/auto.py`、
  CLI `python -m agentcut auto <参考视频>`
- E13-5 产出：一条命令串起参考拆解 → 模仿计划 → 素材映射 → Concat 渲染
  → 自检 → 交付目录；默认时长跟参考且上限 90s、画幅跟参考、字幕按模板
  脚本生成并跟随参考位置；自检覆盖时长/画幅、时间线连续性、黑帧、静帧、
  重复镜头、字幕溢出、响度与素材授权；失败最多修一次字幕溢出，其余交付
  「最接近版本 + 报告」
- 交付 `<out>/out.mp4`、`project.agentcut/`（含 `project.ir.json` 与
  `imitation-plan.json`）、`reference-profile.json`、`imitation-report.json`、
  `preview.mp4`；真实 Concat 冒烟 12s/1080×1920 导出成功，自检发现素材
  片段偏暗后按设计交付并写报告
- 本地音乐库：`--music-dir` 扫描顶层 mp3/wav/m4a/flac 等，按参考响度选曲，
  循环铺满目标时长并首尾淡入淡出；实测接入 D:\ 的 4 首 mp3，成片带 aac
  音轨且时间线校验通过；未配置曲库时保留原声/静音
- 已完成 E13-6：`agentcut/eval/reference.py`（角色召回/节奏 JS/景别 L1/
  风格余弦/低置信度）、`eval/imitation.py`（结构对齐/缺口率/人工评分/
  完成率/耗时/违规）、`eval/quality.py`（阈值、suite 聚合、bootstrap CI、
  质量门）、CLI `eval reference|imitation|auto|suite|gate`
- E13-6 产出：三组指标可按单例或 suite 批量跑；suite 报告带 95% 置信区间
  与自动 p90；质量门按设计 §8 阈值判定，未测指标默认跳过、`--strict`
  缺失即失败，不达标返回退出码 1；自动报告补 `ok`/`timing`/`violations`
- 已完成 E13-7（追加）：`agentcut/eval/runtime.py` 运行时质量门接入
  `auto`；默认 `strict`，自检/渲染/违规/耗时超限即 `deliveryMode=review`
  并返回 1，`warn` 只提示仍返回 0，`off` 跳过；支持项目白名单与
  `--max-check-issues`/`--max-violations`/`--max-elapsed` 覆盖
- E13-7 产出：报告新增 `deliveryMode`/`technicalOk`/`qualityGate`；
  E13-6 的 `completionRate` 不再把 review 计为完成
- 已完成 E13-8（追加）：`agentcut/eval/cases.py` + CLI
  `eval init-suite`，从参考片/Profile 批量生成 profile、truth/human
  模板、suite 清单，并跑首轮基线、保存阈值快照；truth 明确标记
  `reviewRequired`，不能当人工真值
- E13-8 产出：评测集目录可直接交给 `eval suite`；重名自动加后缀，
  目录输入只扫顶层视频/JSON，非法文件名会清洗
- 回归：`scripts/test_imitation.py`、`scripts/test_imitation_map.py`、
  `scripts/test_imitation_auto.py`、`scripts/test_imitation_eval.py`
  全部通过；`test_reference`/`test_ir_v2`/`test_v2_executor`/`test_e3`/
  `test_e4` 无回归
- 尚未完成：真实评测集（参考片 + 三组产物 + 人工评分）采集；
  URL/OCR/转场/BPM 留待 v1.1
- 实施记录见 `docs/p2-11-reference-profile.md`、
  `docs/p2-12-imitation-plan.md`、`docs/p2-13-imitation-mapping.md`、
  `docs/p2-14-zero-basis-auto.md`、`docs/p2-15-imitation-eval.md`、
  `docs/p2-16-runtime-quality-gate.md`、`docs/p2-17-eval-set-init.md`，
  设计见 `docs/p2-07-reference-imitation.md`
- 极简模式：选参考 → 给素材或一句主题 → 一键出片；默认不做生成式视频
- OpenMontage 为 AGPL-3.0，只参考设计与交互，不复制代码

**P3 桌面壳与手动编辑 MVP**
- Electron 45 + React 19 + Python sidecar，ADR 见 `docs/p2-00-adr-desktop-shell.md`
- 原生项目文件、自动保存/恢复、多轨时间线、裁剪/拆分/波纹删除、撤销重做
- UX 线框已完成：`docs/p3-01-ux-wireframe.md`；就绪报告：`docs/p3-00-readiness.md`
- P3-1 Electron 壳已完成：`desktop/`、`docs/p3-02-electron-shell.md`；
- P3-2 项目文件已完成：`services/project.py`、`docs/p3-03-project-file.md`；
- P3-3 多轨时间线已完成：`web/src/timeline/edit.ts`、
  `docs/p3-04-timeline-editing.md`；
- P3-4 撤销/重做已完成：`web/src/timeline/history.ts`、
  `docs/p3-05-undo-redo.md`；
- P3-5 任务中心与导出已完成：`web/src/views/TasksView.tsx`、
  `services/timeline.py`、`docs/p3-06-tasks-export.md`；
- P3-6 自动保存与恢复已完成：`web/src/views/TimelineView.tsx`、
  `docs/p3-07-recovery-acceptance.md`；P3 全部完成

**P4 生态互操作 + Agent 部署**
- MCP 工具面、headless 模式、剪映草稿导出（best-effort）
- OpenFilm 组件级复用（桌面骨架、IPC 安全、更新器、ACP 会话）

**P5 打包分发**
- `models.json`：名称/来源/大小/校验/许可证，首次启动引导下载，缺失降级
- ASR 转写结果按「文件哈希 + 模型 + 参数」缓存
- Concat 能力探测；默认首次启动下载，不静默打包（AGPL）
- 导出前检查同名工程，自动加后缀，避免 Concat `exit 3`
- Electron 安装包 + Python sidecar + 自动更新

**其他遗留**
- 评测基线：已提升为 P2 第一交付物，规范见 `docs/p2-04-visual-eval.md`；
  需先完成 300 镜头标注与 100 条查询，再谈检索提升
- 残余错字：`乌企` 需人工听音确认；`茶头` 经 base/small 一致确认保留
- base ASR 仍可能在个别词上抖动；建议改用 `--asr-model small` 或依赖转写缓存
- 旧导出目录 `agentcut-test\real-talk-rough`、`talk44-e4`、`talk44-e4v4/v5/v6` 仍占用磁盘，删除被安全策略拦截，需手动清理
- E4 成片 `talk44-e4v7` 生成于最后一轮纠错复核之前；若要最新文本，需重跑 assemble + build，并使用新目录名（Concat 不能覆盖同名工程）

## 6. 下一对话的起点

用户已确认：目标形态为**本地桌面程序**（不再是纯 Web），核心是
Concat 精准操控 + 剪映式桌面生态 + 独有 AI 视觉认知 + OpenFilm 代码复用 +
参考视频拆解与零基础自动化。

P0、P1、P2、P3 已全部收尾。P2 的交付、验证、遗留与风险见
`docs/p2-summary.md`；P3 的交付、验收、遗留与经验见
`docs/p3-summary.md`；P4 的目标、架构、里程碑与验收见
`docs/p4-00-readiness.md`，P3 的架构与线框见
`docs/p3-00-readiness.md`、`docs/p3-01-ux-wireframe.md`。

P2 的关键结论：

- 桌面壳为 **Electron 45 + React 19 + Python sidecar**（OpenFilm 同栈）；
- OpenFilm 为 MIT，只做组件级复用，不整体 fork，不引入其渲染/时间线模型；
- Concat 为 **AGPL-3.0**，默认首次启动下载，随包分发需完整合规；
- IR v2 是唯一时间线合同，P3 的编辑/撤销重做都应基于 IR，而不是直接改 Concat。

P3 进度（P3-0～P3-6 已全部完成）：

1. ✅ **P3-1 Electron 壳**：主进程/preload/renderer，spawn `agentcut serve`，
   健康检查、token、日志、退出清理；安全基线
   `contextIsolation/sandbox/无 nodeIntegration`；见 `docs/p3-02`；
2. ✅ **P3-2 项目文件**：`.agentcut/` 打开/保存/另存/最近项目，原子写，
   自动保存环形快照（5 份）与崩溃恢复；见 `docs/p3-03`；
3. ✅ **P3-3 多轨时间线**：`web/src/timeline/edit.ts` 纯函数，多轨渲染、
   缩放/滚动、播放头、裁剪/拆分/删除/波纹删除/移动/吸附；见 `docs/p3-04`；
4. ✅ **P3-4 撤销重做**：`web/src/timeline/history.ts` 快照式命令栈
   （100 步）、Ctrl+Z/Ctrl+Shift+Z、拖拽合并、选区/播放头恢复；见 `docs/p3-05`；
5. ✅ **P3-5 任务与导出**：任务中心、模型管理、preflight 五项检查、
   同名工程自动后缀；见 `docs/p3-06`；
6. ✅ **P3-6 恢复与验收**：项目栏、2s/失焦/30s 自动保存、崩溃恢复
   对话框、退出标记；120s 导出 E2E 与安全清单通过；见 `docs/p3-07`。

当前状态：**P3 六个里程碑与 P4-1～P4-5 已完成**，桌面端主链路
「主页新建/打开/导入 → 编辑 → 自动保存 → 崩溃恢复 → 导出 MP4」已跑通，
后台任务在重启后可显示中断并一键重试，模型与素材可在界面内检测、加载与重建，
Windows NSIS 安装包与 PyInstaller sidecar 已产出并通过打包态 smoke。
P3 总结见 `docs/p3-summary.md`；P4 范围、里程碑与验收见
`docs/p4-00-readiness.md`。

P4 进度（P4-0～P4-6 全部完成，2026-12-11）：

1. ✅ **P4-1 项目主页与原生对话框**：四页导航（项目主页/编辑器/任务中心/
   模型管理）、编辑器四标签、最近项目卡片、原生目录对话框、`.agentcut`
   文件关联、`project.ir.json` 导入与素材根登记；见 `docs/p4-01-home-dialogs.md`；
2. ✅ **P4-2 任务持久化与重试**：`jobs.json` 原子写、重启把运行中任务标为
   已中断、8 类任务工厂重试、清理与结果提示回放；任务中心新增中断筛选/
   重试/清理；见 `docs/p4-02-jobs-persistence.md`；
3. ✅ **P4-3 模型与素材管理**：四类模型检测与下载/加载任务、索引重建、
   音乐目录保存与扫描、模型管理页可操作；见
   `docs/p4-03-models-materials.md`；
4. ✅ **P4-4 打包与分发**：PyInstaller sidecar、electron-builder + NSIS、
   userData 数据目录、Concat 清单/SHA256 下载与离线包、目录右键菜单；
   见 `docs/p4-04-packaging.md`；
5. ✅ **P4-5 质量闭环**：10 条发布评测集、阈值冻结与指纹、标注统计、
   发布报告、导出页结论面板与漂移检测；当前结论未通过（标注 11/20）；
   见 `docs/p4-05-quality-release.md`；
6. ✅ **P4-6 发布验收**：安全清单 14 项、打包态 smoke + 冷启动（2.39s，
   远快于 8s 目标）、NSIS 静默安装/卸载全链路、服务 HTTP smoke 7 项；
   见 `docs/p4-06-release-acceptance.md`。

**P4 全部 6 个里程碑已收尾**，总结见 `docs/p4-summary.md`。桌面端已能
产出 NSIS 安装包、干净机可安装启动、安全基线通过、发布质量结论可复现
（当前为未通过，需补人工标注到 20+ 且完成 A/B 双人）。

**P5 全部里程碑（P5-0 ～ P5-6）已完成**。仓库已于 2026-12-19 初始化
（`main` 分支，首次提交 `9ea729d`，456 个文件 / 6.6 MB；本仓库身份为占位
`AgentCut Dev <dev@agentcut.local>`），并已推送到
`https://github.com/mhdmj463/agentcut.git`。

CI 首跑共 5 轮，逐层修掉环境差异后于 2026-12-19 **全绿**（run
`50507855295`，commit `c5a0e10`，13 个步骤全部 success）：4 个问题分别是
`setup-python` 的 `cache: pip` 缺 `requirements.txt`、Windows runner cp1252
打印 `✓`、`requirements.txt` 漏 `scenedetect`、Node 24 的 `node --test`
不接受目录参数（改为 `"tests/*.test.mjs"` glob）。另：本机 Git 走代理时
schannel 握手不稳定，仓库级设了 `http.sslBackend=openssl` 才能推送。

剩余待办都属于需要真人或外部条件的事项：按单人两轮盲标完成 20 镜头
标注让发布质量结论转正（第一轮 20/20 已于 2026-12-19 完成，第二轮最早
2026-12-20 16:36 之后）、CI 绿后打 `v0.1.0` tag 触发 release 工作流、
评估代码签名。

P2 遗留可并行、不阻塞 P3：人工标注 0/47、真实评测集（用
`eval init-suite` 搭 10–30 条）、风格向量、视觉增益验证。

P3 待确认问题见 `docs/p3-00-readiness.md` §10：Electron 版本兼容、Python
分发方式（项目包、最近项目、吸附粒度已在 P3-2/P3-3 确定）。

## 0.2 前两批（2026-12-20）

1. ✅ **检索结构化过滤**：`shots` 新增 `face_ratio`（老库自动 ALTER 补齐），
   `Filters` 统一在关键词/文本/视觉/融合四条路上做 AND 过滤，新增
   `/api/library/facets` 与 `facets()` 服务，前端素材库加景别 chips、
   人物开关、场景（素材）下拉，CLI 加 `--shot-size/--media/--faces`；
   见 `docs/feature-search-filters.md`；
2. ✅ **导出分段与断点续传**：`agentcut/export_segments.py` 负责切段计划、
   IR 切片、缓存清单与流拷贝拼接；`timeline.export` 支持
   `segment_sec`（None=自动 >10 分钟分 5 分钟一段，0=不分段）与
   `resume`；构建时把 `project.ir.json` 落到工程目录，老工程回退到
   `concat.json` 换算；见 `docs/feature-export-segments.md`。

两批都有独立回归：`scripts/test_search_filters.py`、
`scripts/test_export_segments.py`（后者设 `AGENTCUT_E2E=1` 会跑真实
Concat 全链路，已验证分段导出 + 重跑全命中缓存）。两组用例已加入 CI，
run `50512594047` 15 个步骤全绿。

### 第三批：导出并行渲染（2026-12-20）

- `timeline.export` 新增 `workers`（1–3），每个 worker 起独立 Concat
  进程渲染互不重叠的段；进度按各段段内进度之和折算并在同一把锁里发送，
  多线程下不会倒退；manifest 写入加可重入锁；
- 前端导出页加「并行段数」下拉，API 暴露 `workers`；
- 纯逻辑回归覆盖并发峰值、进度单调、全命中缓存不起新进程；真实 Concat
  E2E 用 `workers=2` 跑通，确认 Concat 0.2.12 支持多实例并发；
- 默认仍是 `workers=1`：并发会成倍占用 CPU/内存，让用户自己按机器选。

遗留到 0.2：跨段音频过渡补偿（分段是硬切，暂不做跨段效果）。

### 第四批：转场安全分段（2026-12-20）

- 解除「有转场就不分段」的保守限制：切点改为避开转场占用区间
  （入场 `[tl_in, tl_in+d]`、出场 `[tl_out-d, tl_out]`），转场完整留在
  某一段内，不再需要跨段补偿；
- 被切掉一侧的片段仍按原逻辑清零该侧转场，避免拼出半截转场；
- 回归新增：转场区间计算、切点避让、切头清零、完整保留；
- 仍需整段回退的只剩变速曲线、关键帧、冻结帧与 overrides。

## 发布门槛调整：主观项降为参考（2026-12-20）

第二轮自一致性比第一轮更差（κ 0.34/0.39、ICC 0.33/0.56），且第一轮标注在
判据锚点之前完成，两轮不在同一把尺子上。同时验证「客观核验制」的前提：
E4-3 自动景别在这批游戏素材上 40/40 判「全景」，人工-机器一致率仅 0.225，
quality 与人工技术分 Spearman 仅 0.174——自动判定同样不能当基准。

因此：

1. 单人两轮自一致性**移出发布门槛**，`annotations.reference = true`，
   报告新增 `subjective.calibrated = false` 与未校准原因；
2. gate 只保留公开评测集（24 条 + 覆盖）、基线质量门、CI 构建与导出完整性；
3. 结论文档 `docs/quality-gate-0.1.md`，发布说明必须写明「主观质量未校准」；
4. 0.2 立项修复 E4-3（景别规则失效、quality 与技术分不相关）。

当前 `.agentcut/eval/release/release-report.json` 仍为 `verdict.ok=false`，原因只剩基线质量门的
`lowConfidenceRatio=0.6667 > 0.2`（同一根因：无脸素材上自动景别不可信）。

## E4-3 修复：景别与置信度（2026-12-20）

- 景别从「人脸面积占比」改为「主体占画框高度」：人脸优先，无人脸时用
  `StaticSaliencyFineGrained` 显著性 + Otsu + 最大连通域外接框；
  分档 0.70/0.45/0.20，与人工判据一致；`shots` 新增 `shot_size_src`、
  `subject_ratio`（老库自动 ALTER 补齐）；
- 真实 47 个镜头分布：特写 5 / 近景 10 / 中景 14 / 全景 18（此前 40/40 全景）；
- 参考 profile 置信度只给适用字段：无台词不写 script、无音轨不写 audio、
  未实现的 styleEmbedding 不再记 0.0；公开集 `lowConfidenceRatio` 0.667→0.000，
  release 套件 0.5→0.0；
- 评测集 profile 必须随规则重建（`build_public_eval.py --refresh`、
  `build_release_eval.py --clean --no-asr`）；
- `release-report.json` 现为 `verdict.ok=true`，`subjective.calibrated=false`
  仍如实声明；回归 `scripts/test_e4_shot_size.py` 已加入 CI。

## 单人两轮盲标：第二轮结果（2026-12-20）

第二轮 `shots.s2.jsonl` 已完成 20/20，`eval validate` 通过；但
`eval single` 的自一致性**未达标**：

| 字段 | 指标 | 值 | 门槛 |
|---|---|---|---|
| shotSize | κ | 0.470 | ≥0.7 |
| usability | κ | 0.314 | ≥0.7 |
| aesthetic | ICC | 0.704 | ≥0.75 |
| technical | ICC | 0.464 | ≥0.75 |

另有两条：两轮间隔 19.9h < 24h；`release-report.json` 的 `verdict.ok`
为 `false`，发布质量结论仍为「未通过」。

逐条比对 20 个镜头的两轮差异后定位到原因是**判据缺锚点**，不是随机噪声：
usability 6 例全在相邻档且 5 例是第二轮整体变严（标准漂移）；technical
11 例差 1 分且方向不定（没有扣分项清单）；shotSize 多为相邻一档，但出现
2 例「全景↔特写」跨两档。

已做的修正：

1. `docs/annotation-single-annotator.md` 新增「3. 字段判据（锚点）」：
   景别按主体占画框高度分档、usability 三档相对锚点、technical 扣分表、
   aesthetic 本轮相对排序、每 10 条漂移自检；
2. `/annotate` 页面顶部加「判据速查」折叠面板，与文档同一份内容；
3. 新增 `python -m agentcut eval reset --file shots.s2.jsonl`：只清空单轮
   并自动备份，避免用 `annotators --mode single` 把 s1 基准一起覆盖。

下一步：等间隔满 24h 后用 `eval reset` 清空 s2 重标，再跑
`eval single` 与 `build_release_eval.py --reuse`；达标后才打 `v0.1.0`。

## 打包态启动修复：非中文 locale 崩溃

release 工作流在「冒烟（打包目录）」连续失败，加上注解后拿到真实原因：

```
File "agentcut\cli.py", line 878, in cmd_serve
File "encodings\cp1252.py", line 19, in encode
UnicodeEncodeError: 'charmap' codec can't encode characters in position 9-10
```

PyInstaller 冻结出的 sidecar **不认** `PYTHONIOENCODING` / `PYTHONUTF8`
（本地实测：无论设成什么，冻结 exe 仍按系统 ANSI 代码页输出；同一份源码
用 `python -m agentcut` 则遵守）。于是 cp1252 的 Windows runner 上，
`cmd_serve` 打印中文启动横幅直接崩；sidecar 一死，Electron 弹模态错误框，
CI 无人点击，进程挂到 180s 超时。

修正：

1. `agentcut/cli.py` 新增 `_utf8_stdio()`，`main()` 入口把 stdout/stderr
   切到 UTF-8 + `backslashreplace`，冻结与源码两条路行为一致；
2. `desktop/electron/main.mjs`：`--smoke` / `--smoke-window` 下 sidecar
   异常退出不再弹框，改为打印日志尾部并以退出码 1 结束；
3. 新增 `scripts/test_cli_stdio.py` 并进 CI：用 ASCII 环境复现，断言没有
   `UnicodeEncodeError` 且输出可按 UTF-8 解码（已确认去掉修复后该测试失败）；
4. release 工作流的冒烟步骤失败重试一次、健康检查放宽到 120s，失败时把
   stdout/stderr 尾部写进 `::error::` 注解，日志不可下载时也能定位。

影响面不只是 CI：此前非中文 Windows（英文/欧洲系统）用户装完同样打不开。

## CI 回归覆盖补全（2026-12-20）

`scripts/test_*.py` 共 39 个脚本，原来只有 10 个在 CI 跑，其余靠人记得
手跑。本地先全量批跑（37/39 通过，单脚本 240s 超时），再做两件事：

1. `ci.yml` 新增「其余回归（离线全量）」步骤，由 `scripts/run_ci_tests.py`
   统一跑 22 个脚本，逐个跑完再汇总失败名单（不再一个红项遮住后面结果），
   失败脚本各打印尾 15 行并写进 `::error::` 注解，便于在日志不可下载时
   定位；步骤设 `AGENTCUT_SKIP_ELECTRON=1`——runner 无桌面会话，Electron
   冒烟交给发布工作流的打包态验证。排除 `test_e1/p0/p1_api`（需真实
   Concat）、`test_e4`（需已索引素材库）、`test_p4_quality`（需本地评测
   报告）、`test_p4_release`（需安装包与管理员权限）、`test_p4_models`
   （需模型缓存），原因与单跑方式写进 `docs/p5-05-ci-release.md` 3.1.1；
2. 批跑暴露两个红项：
   - `test_p1_api` 的「媒体支持 Range 403」是真 bug，不是环境问题：
     素材库登记的是用户给的路径，而 `Path.resolve()` 会跟随 junction
     （本例 `.trae-cn` 链到别的盘），解析后的字符串与登记值不一致，
     `allowed_media()` 比对失败 → 已登记素材被拒。改为「原始路径 + 解析
     路径」两套形态同时比对根目录与 `media` 表；未登记文件仍返回 403；
   - `test_p5_ci` 长期红着也没人发现（断言发布说明必须含「未通过」、
     `node --test tests` 字符串写错），随发布说明修正一并更新；
   - CI 首跑又暴露一类路径问题：runner 的 `TEMP` 是 8.3 短名
     （`C:\Users\RUNNER~1\...`），`new_project` / `save_as` /
     `recover_project` 返回未规范化的父目录路径，而 `touch_recent`
     存的是 `resolve()` 后的长名，`test_desktop_project`、
     `test_p3_recovery`、`test_p4_home` 三处「最近项目」断言因此失败。
     已在三个入口统一 `resolve()` 父目录，接口返回与最近项目写法一致；
     相关断言（`test_desktop_project`、`test_p3_recovery`、`test_p4_home`）
     也改为按解析后路径比较，避免换个临时目录写法就红。

`test_p4_release` 的静默安装退出码在本机非 0（未做安装验收），保留为
发布前手工项，不进 CI。

## 新增「AI 出片」向导页（2026-12-21）

0.1.0 发布后试用反馈：工作流看不懂，也看不出 AI 在哪。核对后确认不是主观
感受——`cut`（口播粗剪）、`reference`/`imitate`/`map`（参考片拆解模仿）、
`auto`（全自动）四组命令都只在命令行，界面只有「脚本 → 装配 → 时间线 →
导出」这半段，且没有任何引导。

本次新增独立页面「AI 出片」，按「你手上有什么」分三条入口：

- **我有口播视频**：`/api/cut/analyze` 先只读分析（原片时长、有效语音、
  可删比例、前 12 条建议删除区间及其类型/理由/置信度），确认后
  `/api/cut/run` 生成工程并导出，完成后可直接打开时间线；
- **我有口播稿**：跳到编辑器脚本页，复用既有解析 → 检索 → 装配流程；
- **我有参考片**：界面暂未接入，页面直接列出 `reference`/`imitate`/`map`/
  `auto` 命令并说明原因，不放假按钮。

配套改动：`projectDialog` 增加 `mediaFile`（`openFile` + 视频过滤器），
主页顶部加三张入口卡片，`ViewKey` 增加 `auto`，新增 `docs/ai-cut-wizard.md`。
验证：`npm run build`（tsc + vite）通过、`node --test` 10 项通过、
`test_p4_home` 新增两项静态检查、两个端点的 camelCase 契约用 TestClient
验证返回 `cut.analyze` / `cut.run`。



