# P3-1 Electron 壳实施记录

> 日期：2026-12-08
> 范围：Electron 45 主进程/preload/renderer、Python sidecar 生命周期、
> 一次性 token、日志、健康检查、退出清理、自动化 smoke。
> 上游：`docs/p3-00-readiness.md`、`docs/p3-01-ux-wireframe.md`。

## 1. 目标与结果

P3-1 的退出条件：双击启动 → 服务健康 → 渲染进程可用 → 退出无残留进程。

已达成：

- Electron 45.6.1 启动，加载 sidecar 托管的 `web/dist`；
- 自动选择空闲端口、生成一次性 token、健康检查通过后才加载页面；
- 渲染进程通过 preload 拿到 token，API/SSE/媒体/关键帧全部带鉴权；
- 退出时用 `taskkill /T` 清理 Python 进程树，端口释放；
- 提供 `--smoke` 与 `--smoke-window` 两种无头/隐藏窗口自检。

## 2. 文件

```
desktop/
├─ package.json              # electron ^45.6.1，start/dev/smoke/smoke:window
├─ electron/
│  ├─ main.mjs               # 主进程、窗口、菜单、IPC、CSP、退出清理
│  ├─ preload.cjs            # contextBridge 白名单 + bootstrap token
│  ├─ sidecar.mjs            # 端口、spawn、健康检查、进程树清理
│  └─ splash.html            # 启动/错误页，重试/日志/退出
└─ tests/sidecar.test.mjs    # node:test：参数/端口/健康检查
```

新增/修改的 Python 侧：

- `agentcut/server/app.py`：`create_app(..., token=...)` 增加 ASGI token 中间件；
  只拦 `/api/*`，支持 `X-AgentCut-Token` 与 `?token=`（SSE/媒体）；
- `agentcut/cli.py`：`serve --token`；
- `web/src/api.ts`：从 `window.agentcut.token` 注入请求头，并给媒体/关键帧/SSE
  自动追加 token 查询参数（普通 Web 模式无 token 时行为不变）。

## 3. 启动流程

```
Electron ready
 ├─ 注册 IPC / CSP
 ├─ 生成 token（24 字节随机）
 ├─ 选端口：prod 8765 起找空闲；dev 固定 8765（配合 Vite proxy）
 ├─ 创建窗口 → splash.html
 ├─ spawn `python -m agentcut serve --host 127.0.0.1 --port P --token T`
 ├─ 轮询 /api/health（30s 超时，带 token）
 ├─ 成功 → loadURL(http://127.0.0.1:P/)
 └─ 失败 → splash 显示错误 + 重试/日志/退出
```

开发模式：`npm run dev` 加载 `http://localhost:5173/`，Vite `/api` 代理到
8765；token 仍由 preload 注入，代理会转发请求头与查询参数。

## 4. 安全基线

| 项 | 实现 |
|---|---|
| 上下文隔离 | `contextIsolation: true` |
| Node 禁用 | `nodeIntegration: false` |
| 沙箱 | `sandbox: true` |
| preload 白名单 | 只暴露 token/port/info/openLogs/relaunchSidecar/openExternal |
| 打开新窗口 | `setWindowOpenHandler` 一律 deny |
| 导航限制 | 只允许 sidecar URL / dev URL |
| CSP | 仅对 `127.0.0.1` 响应注入，允许 self + inline style + blob 媒体 |
| API 鉴权 | 一次性 token；无 token 返回 401 |
| 外部链接 | 仅 http/https，经 IPC 校验后 `shell.openExternal` |
| 进程清理 | Windows `taskkill /pid /T /F`，其它 SIGTERM→SIGKILL |

## 5. 日志与错误

- sidecar stdout/stderr 写入 `<userData>/logs/sidecar-<时间>.log`；
- 同时打印到主进程控制台，便于开发；
- 菜单「打开日志目录」与 splash「打开日志目录」都可用；
- sidecar 异常退出弹窗提示日志目录，可「重新启动服务」；
- 启动失败（未构建/端口/健康超时）落到 splash 错误页，不白屏。

## 6. 自检与测试

```bash
# 只启 sidecar + 健康检查
cd desktop && npm run smoke

# 启 sidecar + 隐藏窗口 + 渲染进程检查（标题/React 根/ token/ API 200）
cd desktop && npm run smoke:window

# 完整 P3-1 回归
python scripts/test_desktop_shell.py
```

`scripts/test_desktop_shell.py` 覆盖：

1. 文件与安全基线（contextIsolation/sandbox/无 nodeIntegration/preload 白名单）；
2. sidecar token：无 token 401、带 token 200、静态首页 200；
3. `node --test`：参数构造、空闲端口、健康检查；
4. `--smoke`：健康输出、退出码、端口释放（无残留 sidecar）；
5. `--smoke-window`：页面标题、React 根节点、preload token、渲染进程 API 200、
   端口释放。

本轮实测：`smoke-window` 输出 `P3-1 WINDOW OK`，页面
`AgentCut · AI 自动剪辑`、`rootChildren=1`、`hasBridge=true`、`api=200`，
媒体关键帧请求均带 token 且 200；退出后 8765 端口释放。

## 7. 已知边界与下一步

- 目前 renderer 仍加载 `web/dist`，尚未把 `web/src` 迁入 `desktop/renderer`；
- 端口 dev 模式固定 8765，若被占用需手动处理；
- 未做安装包与 Python 打包（P5）；当前依赖系统 Python；
- 未接原生文件对话框、最近项目、自动保存（P3-2）；
- 未做窗口状态持久化、崩溃报告与自动更新（后续）。

下一步 P3-2：`.agentcut/` 项目包、打开/保存/另存、最近项目、原子写、
自动保存环形快照与崩溃恢复。
