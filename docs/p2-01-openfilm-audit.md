# OpenFilm 审计报告

> 状态：审计完成（2026-12-03）
> 对象：`https://github.com/openfilm/openfilm`
> 结论：**MIT 许可，可代码级复用；但渲染模型与数据模型和 AgentCut 不同，只做参考 + 组件级复用，不整体 fork。**

## 1. 基本信息

| 项 | 结论 |
|---|---|
| 仓库真实性 | 真实公开仓库，约 10k stars |
| 许可证 | MIT（允许商用、修改、再分发，需保留版权与许可声明） |
| 语言/形态 | TypeScript monorepo |
| 主要包 | `packages/openfilm` 0.4.1（Studio / CLI / agent skills） |
| 共享层 | `packages/shared` 0.5.3 |
| 桌面端 | `apps/desktop` 0.5.3 |
| 桌面技术栈 | Electron 45、React 19、Vite 7、Tailwind 4、Zustand、electron-updater、electron-builder |
| Agent 集成 | 内置 Claude / Codex ACP agent，依赖 `@agentclientprotocol/*` |
| 导出 | FCP、Premiere、Resolve 工程（互操作方向） |

MIT 对本项目友好：不会像 AGPL 那样约束 AgentCut 的分发方式。
仍需在 `THIRD_PARTY_NOTICES` 中保留其版权声明与 MIT 全文；其第三方依赖需单独核对许可证。

## 2. 核心设计：影片即网页

OpenFilm 的影片格式是 `film.html`：

- 一支影片就是一个网页；
- 通过 `frame(t)` 在时间 `t` 上**确定性绘制**一帧；
- 播放与渲染依赖浏览器（桌面端用 Electron，服务端可用 Playwright）；
- 用户的修改不直接改源文件，而是存成 **overrides** 覆盖层；
- 提供 screening / edit / canvas / color 四个编辑器；
- 有插件、技能、素材社区，可导出到专业 NLE。

这是一套「**代码化影片 + 浏览器渲染**」的模型，优点是可编程、可版本控制、易做确定性重放；
缺点是依赖浏览器渲染、不适合作为传统多轨 NLE 的时间线内核。

## 3. 与 AgentCut 的关键差异

| 维度 | OpenFilm | AgentCut |
|---|---|---|
| 时间线模型 | `film.html` 中的绘制函数 + overrides | IR（JSON）为唯一合同 |
| 渲染 | 浏览器逐帧绘制 | Concat（Rust）确定性渲染 |
| 编辑单位 | 代码/图层/参数 | 片段/轨道/关键帧 |
| 预览 | 浏览器实时 | 480p 代理片（Concat 渲染） |
| 导出 | FCP/Premiere/Resolve 工程 | 成片 mp4 + 后续 NLE 工程 |
| 强项 | 程序化影片、Agent 生成、Web 生态 | 帧级精准、确定性、多轨编辑 |

**结论：OpenFilm 不能替换 Concat，也不能替换 IR；它是另一条渲染路线。**

## 4. 可复用清单

### 4.1 直接复用（高价值）

| 模块 | 复用方式 | 价值 |
|---|---|---|
| Electron 主进程骨架 | 参考/裁剪 `apps/desktop` 的窗口、菜单、路径、单实例、崩溃处理 | 省去 P3 桌面壳从零搭建 |
| preload + IPC 白名单 | 采用同样的安全基线（`contextIsolation`、禁用 `nodeIntegration`） | 降低 Electron 安全风险 |
| electron-builder / updater 配置 | 参考打包、签名、增量更新、渠道配置 | P5 直接受益 |
| ACP Agent 会话层 | 参考 `@agentclientprotocol/*` 的接入方式与消息流 | P4 Agent 部署少走弯路 |
| 插件/技能加载模式 | 参考清单格式、权限声明、隔离方式 | E6 插件接口可对齐 |
| 编辑器 UX | screening / edit / canvas / color 的布局与交互 | P3 手动编辑 MVP 的参考 |

### 4.2 概念复用（需改造）

| 概念 | 改造方式 |
|---|---|
| `overrides` 人工改动层 | 引入 IR v2：人工修改以「目标 id + 字段 + 值 + 时间 + 来源」记录，自动流程只建议不覆盖 |
| 逐帧确定性 | 保留「同一输入必然同一输出」的原则，但执行者是 Concat |
| 项目即文件夹 | 与 AgentCut 的 `*.agentcut/` 项目包对齐 |
| Agent skills | 转成 AgentCut 的 MCP 工具 + 技能清单，不直接沿用其运行时 |

### 4.3 不复用

- 浏览器逐帧渲染管线（与 Concat 冲突，禁止引入第二套渲染引擎）；
- `film.html` 作为项目存储格式（会架空 IR）；
- 其时间线/图层数据模型（无法映射到 Concat 的 track/clip/keyframe）；
- 其预览播放器内核（AgentCut 用代理片 + Concat 预览帧）。

## 5. 复用原则

1. **只搬组件与工程模式，不搬运行时内核**；
2. **不引入第二套时间线模型**：所有编辑必须先落 IR；
3. **不引入第二套渲染引擎**：成片只由 Concat 产出；
4. 复制代码时保留 MIT 声明，并在 `THIRD_PARTY_NOTICES` 登记来源与版本；
5. 对复制来的代码做适配层封装，避免未来上游变更造成大面积冲突。

## 6. 风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 上游演进快 | 0.5.x 仍在快速迭代，API 可能变 | 只抄稳定骨架，锁定参考版本 |
| Electron 安全基线 | 抄错配置会把 Node 暴露给页面 | 安全清单 + 自动化检查 |
| 许可证传染误判 | MIT 本身宽松，但依赖可能不是 | 依赖许可证扫描 |
| 概念混用 | 团队误把 `film.html` 当项目格式 | ADR 明确「IR 唯一合同」 |
| 包体增大 | Electron + Python + 模型 | 模型按需下载、平台分包 |

## 7. 结论

- **许可证**：MIT，可复用，需保留声明；
- **技术栈**：Electron 45 + React 19 + Vite 7 + Zustand，与现有 `web/` 和拟选桌面壳高度一致；
- **复用策略**：桌面壳、IPC 安全、打包更新、ACP 会话、编辑器 UX 做组件级复用；
  渲染与时间线模型**不复用**；
- **对 ADR 的影响**：桌面壳由 Tauri 改为 Electron 优先，理由见 `docs/p2-00-adr-desktop-shell.md`。
