# ADR-001：桌面壳选型（Electron 优先）

> 状态：已采纳（P2-0 决策门，2026-12-03）
> 决策人：项目所有者
> 关联：`docs/p2-plan-revision-proposal.md`、`docs/p2-01-openfilm-audit.md`

## 1. 背景

AgentCut 目前是「Python CLI + FastAPI + 本地 Web 前端」的形态，P1 已完成四视图。
目标形态是能力强大的**桌面程序**，同时要复用：

- 现有 `web/`（React 19 + TypeScript + Vite）；
- OpenFilm 的桌面工程实践（Electron、ACP Agent、更新器、插件）；
- 本地 Python 能力层（索引 / ASR / 视觉认知 / 装配）；
- Concat 这一独立 Rust NLE 进程（唯一渲染与时间线执行器）。

原提案默认 Tauri 2 + Python sidecar；完成 OpenFilm 审计后，该默认需要修正。

## 2. 决策

**采用 Electron 45 + React 19 + Vite 7 + Python sidecar。**

具体约束：

| 层 | 选型 | 说明 |
|---|---|---|
| 桌面壳 | Electron 45 | 与 OpenFilm `apps/desktop` 同代，组件/配置可直接参考 |
| 渲染层 | React 19 + TypeScript + Vite 7 | 现有 `web/` 几乎原样装入，改造成本最低 |
| 状态 | Zustand | 与 OpenFilm 一致；现有 `store.tsx` 可渐进迁移 |
| 样式 | Tailwind 4（可选） | 先保留现有 CSS，新增界面再引入，避免一次性重写 |
| 本地服务 | FastAPI + uvicorn，作为 sidecar | 复用 P0 的 `agentcut/server/`，不重写编排 |
| 进程通信 | 主进程 spawn sidecar，HTTP + 一次性 token | 保留 P1 的 SSE 任务流；后续补 stdio/MCP |
| 打包 | electron-builder + electron-updater | 与 OpenFilm 相同，签名与增量更新路径成熟 |
| 渲染执行 | Concat 独立进程 | 与壳解耦，见 `docs/p2-02-concat-capability-license.md` |

## 3. 备选方案对比

| 方案 | 复用 OpenFilm | 复用现有 web/ | 包体 | 进程/权限 | 结论 |
|---|---|---|---|---|---|
| Electron 45 + React + Python sidecar | 高（同栈、可抄配置与组件） | 高 | 较大（约 120–180 MB） | 主进程管理 sidecar，路径/子进程 API 成熟 | **采纳** |
| Tauri 2 + React + Python sidecar | 低（Rust 侧需重写 OpenFilm 的 Electron 能力） | 高 | 小（约 40–70 MB） | 权限模型更细，但 sidecar 管理需自行实现 | 备选 |
| Rust 重写核心 | 无 | 低 | 小 | 最好 | 本阶段不采纳 |

### 3.1 为什么放弃「Tauri 推荐」

原推荐的核心理由是包体小、与 Rust/Concat 协同好。但审计后发现：

1. OpenFilm 的桌面能力（ACP Agent 会话、插件加载、自动更新、编辑器 UX）全部围绕 Electron 实现，
   换 Tauri 等于把这些能力重写一遍，**复用价值归零**；
2. Concat 是独立二进制，通过 stdio/JSON-RPC 通信，桌面壳是 Electron 还是 Tauri 都不影响其调用方式，
   「Rust 协同」并不是实际收益；
3. 现有 `web/` 已是 React 19 + Vite，Electron 装入成本接近零；
4. Electron 的 Python sidecar 管理、路径处理、崩溃重启有大量成熟实践，P5 打包风险更低。

包体与内存代价已知，接受并用以下方式缓解：

- 安装包按平台拆分，模型不进安装包，首次启动按需下载；
- 主窗口懒加载编辑器，素材库与任务中心先启动；
- 预览统一走 480p 代理片，避免高码率解码拖慢 UI。

### 3.2 何时回退到 Tauri

只有同时满足以下条件才重新评估：

- 安装包体积成为用户流失的主因（有数据）；
- OpenFilm 组件复用被证明低于预期；
- 团队具备稳定的 Rust 维护能力。

## 4. 进程与安全模型

```
Electron main
├─ BrowserWindow（React UI，contextIsolation=true，nodeIntegration=false）
├─ preload：仅暴露白名单 IPC（打开项目/选择文件/窗口控制）
├─ spawn：agentcut serve --port 0 --token <random>
│    └─ FastAPI（127.0.0.1，仅本机，token 鉴权）
├─ spawn：concat --mcp（stdio JSON-RPC）
└─ electron-updater（仅签名包）
```

硬性要求：

- 渲染进程**不直接**访问文件系统、不直接 spawn 子进程；
- sidecar 只监听 `127.0.0.1`，每次启动生成随机 token，退出即失效；
- 外部 URL 一律 `shell.openExternal`，不在应用内加载远程页面；
- 项目目录、素材目录、导出目录为仅有的可写范围，写操作进审计日志；
- Concat 与 sidecar 的崩溃要能被主进程感知并给出可恢复提示。

## 5. 与 Concat AGPL 的边界

桌面壳本身不链接 Concat 代码，Concat 以**独立进程**运行，通过 stdio/JSON-RPC 通信。
这是「聚合（aggregate）」而非「衍生作品」的常见工程边界，但**最终定性需法务确认**。

工程上先执行以下约束（详见 Concat 许可文档）：

- 不静态链接、不复制 Concat 源码进 AgentCut；
- 默认首次启动**从上游下载** Concat，而不是静默打包；
- 若选择随包分发，必须同时提供对应源码/书面要约、AGPL 许可证与修改说明；
- 修改 Concat 时单独维护补丁仓库并公开发布。

## 6. 后果

正面：

- `web/` 与 OpenFilm 组件可低成本复用，P3 桌面 MVP 的起点从零变成 60%；
- 自动更新、安装包、崩溃日志有成熟方案；
- Python sidecar 与 Concat 都是子进程，架构边界清晰。

负面：

- 安装包与内存高于 Tauri；
- Electron 安全基线必须严格执行，否则风险高于 Tauri；
- Node 与 Python 两套运行时都要打包，CI 复杂度上升。

## 7. 验收

P3 开始前必须证明：

1. Electron 壳能拉起 sidecar 并完成「打开工程 → 读时间线 → 导出」；
2. 渲染进程无法直接读写任意路径（安全测试）；
3. sidecar 被杀后 3 秒内可重启并恢复任务状态；
4. Windows 安装包在干净机器可安装、可卸载、可自动更新。
