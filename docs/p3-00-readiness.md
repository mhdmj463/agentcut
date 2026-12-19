# P3 就绪报告：桌面壳与手动编辑 MVP

> 日期：2026-12-08
> 状态：P2 已收尾，P3 可开工；本文件只做设计/计划，未改生产代码。
> 依据：`docs/p2-00-adr-desktop-shell.md`、`docs/p2-01-openfilm-audit.md`、
> `docs/p2-03-ir-v2.md`、`docs/p2-10-ir-v2-implementation.md`、
> `docs/p2-summary.md`、`agent-cut-build-plan.md` P3。

## 1. 目标与退出条件

**目标**：把现有 Web 前端 + Python 服务包成桌面程序，并补上最小可用的手动编辑，
让一条 2 分钟工程全程不碰 CLI。

退出条件：

1. Electron 壳能启动、退出、重启 sidecar；
2. 项目可新建/打开/保存/另存，最近项目可用；
3. 2 分钟工程完成裁剪、拆分、波纹删除、撤销/重做；
4. 关闭应用后崩溃可恢复，重启能回到最近一次自动保存；
5. 导出 MP4 成功，导出前不覆盖同名工程；
6. 全程不打开终端。

不做：调色台、复杂特效、多机位、关键帧曲线编辑器、云端账号、整体 fork OpenFilm。

## 2. 当前基础

| 资产 | 现状 | P3 用法 |
|---|---|---|
| Web UI | React 19 + TS + Vite，四视图（素材/脚本/时间线/导出） | 迁入 `desktop/renderer/`，保留现有组件 |
| API | FastAPI，`/api/timeline/load|save`、`/api/projects/*`、`/api/jobs/*` SSE | 作为 sidecar 唯一入口 |
| IR v2 | `ir_v2.py` + 校验 + `build_v2` | 项目时间线的唯一数据模型 |
| 工程 | Concat 工程 + `project.ir.json` + `imitation-plan.json` | 扩展为 `.agentcut/` 项目包 |
| 任务 | `JobManager` + SSE 进度 | 任务中心直接复用 |
| 素材代理 | `/api/projects/proxy`、`/api/media/stream` | 时间线预览与缩略图 |
| 评测 | `eval suite` / 运行时质量门 | 导出前质量提示 |

## 3. 进程与安全架构

```
┌──────────────────────────── Electron 主进程 ────────────────────────────┐
│ 窗口管理、菜单/快捷键、文件对话框、sidecar 生命周期、崩溃恢复、自动更新(后续) │
└───────────────┬──────────────────────────────────────────┬───────────────┘
                │ IPC（白名单，contextIsolation）              │ spawn/kill
┌───────────────▼────────────────┐              ┌───────────▼───────────────┐
│ Renderer（React + TS）          │  HTTP/SSE    │ Python sidecar            │
│ 项目主页 / 编辑器 / 任务 / 模型  │ ───────────► │ agentcut serve            │
│ 只通过 preload 暴露的 API 通信   │              │ FastAPI + services/       │
└────────────────────────────────┘              └───────────┬───────────────┘
                                                            │ stdio
                                                  ┌─────────▼─────────┐
                                                  │ Concat（独立进程） │
                                                  └───────────────────┘
```

硬性安全基线：

- `contextIsolation: true`、`nodeIntegration: false`、`sandbox: true`；
- 只暴露 `window.agentcut`：打开/保存对话框、窗口控制、sidecar 健康、最近项目；
- IPC 通道白名单 + 参数校验；禁止 `remote`、`shell.openExternal` 任意 URL；
- 渲染进程 CSP：`default-src 'self'`，媒体走本地 HTTP；
- sidecar 只监听 `127.0.0.1`，启动时生成一次性 token，HTTP 头校验；
- 文件访问限制在项目目录与素材根目录，路径必须规范化后校验。

sidecar 生命周期：

1.  Electron 启动 → 选择空闲端口（或固定 8765 冲突时递增）→ spawn
    `python -m agentcut serve --host 127.0.0.1 --port <p>`；
2.  轮询 `/api/health` 直到就绪（超时 15s，失败弹窗并给日志路径）；
3.  退出/崩溃 → 先 `POST /api/jobs/{id}/cancel`，再 SIGTERM，5s 后强杀；
4.  日志写入 `<userData>/logs/sidecar-*.log`，任务中心提供“打开日志”。

## 4. 原生项目文件

建议项目包：

```
<name>.agentcut/
├─ project.json          # 元信息：schemaVersion、名称、创建/修改时间、画幅、fps、素材根
├─ timeline.ir.json      # IR v2（唯一时间线真相）
├─ ui.json               # 播放头、缩放、选中片段、面板布局（可重建）
├─ snapshots/            # 自动保存环形快照（保留最近 5 份）
│  ├─ 20261208-101500.timeline.ir.json
│  └─ ...
├─ history/              # 可选：命令日志（默认只存会话内）
└─ renders/              # 最近一次导出指针（不强制把 mp4 放项目内）
```

规则：

- `project.json` 带 `schemaVersion`，迁移器复用 IR v2 的迁移思路；
- 写入使用「临时文件 + 原子 rename」，避免半写；
- 保存前 `V2Plan.validate()`，失败则不覆盖磁盘版本；
- 同名工程已存在时自动加 `-2`，与 Concat `exit 3` 规避策略一致；
- 素材只存路径，不复制进项目；缺失素材在打开时列出并允许重链。

## 5. 编辑数据流

```
UI 操作（trim/split/ripple/undo）
        ↓ 命令
TimelineStore（IR v2 的内存副本 + 选区 + 播放头）
        ↓ 校验
IR v2 JSON（timeline.ir.json，自动保存）
        ↓ 显式“构建/预览”
Concat build_v2 → 代理片/成片
```

- 编辑只改 IR，不直接改 Concat 工程；Concat 工程是渲染产物；
- 预览用代理片（低分辨率）或 `media/stream`，避免每次拖动都构建；
- 保存是本地 JSON 写入，不需要启动 Concat；
- 构建/导出走 Job，任务中心显示进度与日志。

## 6. 自动保存与崩溃恢复

- 触发：编辑后 2s 防抖 + 窗口失焦 + 每 30s 定时；
- 位置：`snapshots/<timestamp>.timeline.ir.json`，环形保留 5 份；
- 原子写：`*.tmp` → rename；
- 崩溃恢复：启动时若发现「最后修改时间晚于 project.json 标记的正常退出时间」，
  弹出恢复对话框，列出快照时间与差异摘要；
- 正常退出写 `lastCleanExitAt`，避免误报；
- 恢复后不自动覆盖原项目，先另存为 `<name>-recovered.agentcut`。

## 7. 撤销/重做

- 命令模式：`TrimClip / SplitClip / DeleteClip / RippleDelete / MoveClip /
  AddTrack / RemoveTrack / ChangeTransform / ChangeCaption`；
- 每个命令实现 `apply(ir) / invert(ir)`，返回新 IR 或原地补丁；
- 拖动过程中合并为一条命令（pointerup 才入栈）；
- 栈上限 100；新建/打开项目清空；保存不清空；
- 撤销后播放头与选区恢复到命令前状态；
- 与自动保存解耦：撤销不触发快照，除非超过 2s 防抖。

P3-4 实际采用「快照式命令」：每条命令保存命令前/后的 IR 与选区/播放头，
`apply/invert` 即替换 after/before；拖动手势在 pointerup 合并为一条命令。
这样可直接复用 P3-3 的纯函数，实现见 `docs/p3-05-undo-redo.md`。

## 8. 里程碑拆分

| 里程碑 | 内容 | 退出条件 |
|---|---|---|---|
| P3-0 UX 线框 | 项目主页/编辑器/任务中心/模型管理 | 本文件 + `docs/p3-01-ux-wireframe.md` | 完成 |
| P3-1 Electron 壳 | 主进程/preload/renderer、sidecar 生命周期、健康检查、日志 | 双击启动→健康→退出无残留进程 | 完成（`docs/p3-02`） |
| P3-2 项目文件 | `.agentcut/` 打开/保存/另存/最近项目、原子写、缺失素材 | 重启后能打开同一项目 | 完成（`docs/p3-03`） |
| P3-3 多轨时间线 | 轨道/片段渲染、缩放/滚动、选中、trim/split/ripple delete、吸附 | 2 分钟工程完成 4 类编辑 | 完成（`docs/p3-04`） |
| P3-4 撤销重做 | 命令栈、快捷键、选区/播放头恢复 | 连续 20 步撤销/重做无误 | 完成（`docs/p3-05`） |
| P3-5 任务与导出 | 任务中心、模型管理占位、导出前检查、质量提示 | 全程不碰 CLI 导出 MP4 | 完成（`docs/p3-06`） |
| P3-6 恢复与验收 | 自动保存、崩溃恢复、E2E 验收、安全清单 | 退出条件 1–6 全部通过 | 完成（`docs/p3-07`） |

顺序建议：P3-0 → P3-1 → P3-2 → P3-3 → P3-4 → P3-5 → P3-6。P3 六个
里程碑已全部完成，验收结果见 `docs/p3-07-recovery-acceptance.md`。

## 9. 验收测试

### 9.1 功能

1. 新建项目 → 导入 3 段素材 → 自动装配 → 时间线出现 3 轨；
2. 裁剪首段、拆分中段、波纹删除尾段 → 时长变化正确；
3. 连续撤销 10 步回到初始，再重做 10 步回到编辑后；
4. 保存 → 关闭 → 重开 → 时间线、选中、缩放一致；
5. 构建并导出 MP4；同名工程自动加后缀；
6. 强杀 Electron → 重开 → 恢复对话框 → 另存 recovered 项目。

### 9.2 安全

- `nodeIntegration=false`、`contextIsolation=true`、`sandbox=true`；
- preload 只有白名单方法；渲染进程无法 `require`/`fs`；
- sidecar 仅 127.0.0.1，token 校验失败返回 401；
- 路径穿越测试：`../../` 被拒绝；
- 外部链接只允许白名单域名。

### 9.3 回归

- 现有 15 个 Python 回归脚本保持通过；
- `npm run build` 无 TS 错误；
- 打包后 sidecar 在干净目录能启动（P5 前可先手工指定 Python）。

### 9.4 验收结果（P3-6）

- 功能 1–6 全部通过：项目文件、编辑/撤销、自动保存重启、崩溃恢复另存、
  120s 导出（34.6 MB）与同名后缀、全程不碰 CLI；
- 安全清单全部通过：token 401、Electron 基线、快照穿越拒绝、
  媒体路径穿越拒绝、外链白名单；
- 详见 `docs/p3-07-recovery-acceptance.md`。

## 10. 风险与开放问题

| 风险 | 等级 | 缓解 |
|---|---|---|
| Electron 安全配置错误 | 高 | 安全基线 + 自动化检查 + 最小 preload |
| sidecar 崩溃/端口冲突 | 中 | 健康检查、端口递增、日志与重启按钮 |
| 撤销与自动保存竞态 | 中 | 命令串行化、原子写、快照与编辑解耦 |
| 大素材拖动卡顿 | 中 | 代理片、缩略图缓存、虚拟化时间线 |
| 项目格式再次膨胀 | 中 | 只用 IR v2 字段；复杂特效交给剪映 |
| Concat AGPL 打包合规 | 高 | 独立进程 + 首次下载，沿用 P2 结论 |
| 前端四视图与桌面交互差异 | 低 | 保留视图，新增桌面壳导航与快捷键 |

开放问题（开工前确认）：

1. Electron 45 的 Node/Chromium 版本是否与公司内部分发策略兼容？
2. sidecar 是用打包的 Python（PyInstaller）还是依赖系统 Python？（P5 再定，P3 可先系统 Python）
3. 项目包扩展名用 `.agentcut` 目录还是单文件 zip？→ 已定：`.agentcut` 目录
   （`docs/p3-03`）；
4. 最近项目列表存 `userData` 还是系统注册表/文件关联？→ 已定：存素材库
   home 的 `recent-projects.json`，桌面与 Web 共用；
5. 时间线是否需要帧级吸附？→ 已定：1 帧 + 0.1s 双档，取 `max(1/fps, 0.1)`
   （`docs/p3-04`）。

## 11. 参考资料

- `docs/p2-00-adr-desktop-shell.md`：Electron 45 + React 19 + sidecar 决策；
- `docs/p2-01-openfilm-audit.md`：可复用组件与不整体 fork 的边界；
- `docs/p2-03-ir-v2.md`、`docs/p2-10-ir-v2-implementation.md`：IR v2 字段与执行；
- `docs/p2-summary.md`：P2 交付与遗留；
- `docs/p3-01-ux-wireframe.md`：四个核心界面的线框与交互；
- `docs/p3-summary.md`：P3 交付、验收、遗留与经验；
- `docs/p4-00-readiness.md`：P4 产品化与发布验收计划。
