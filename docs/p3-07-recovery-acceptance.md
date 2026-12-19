# P3-6 自动保存、崩溃恢复与 P3 验收

> 日期：2026-12-09
> 状态：已完成；P3 里程碑全部完成。
> 代码：`web/src/views/TimelineView.tsx`、`web/src/api.ts`、
> `agentcut/services/project.py`（P3-2）、`agentcut/executor.py`。
> 测试：`scripts/test_p3_recovery.py`、`scripts/test_p3_e2e_export.py`。

## 1. 目标

把 P3-2 的项目包能力接到编辑器：自动保存、崩溃恢复对话框、关闭标记，
并完成 P3 验收清单。P3 结束时，用户可以不打开终端完成：
打开项目 → 编辑 → 自动保存 → 关闭/崩溃 → 恢复 → 导出 MP4。

## 2. 项目栏

时间线页顶部新增项目栏：

- 输入 `.agentcut` 路径，点「打开项目」；
- 「新建项目」：父目录 + 项目名，可把当前 IR 一起写入；
- 「保存项目」：显式保存，写时间线、UI 与快照；
- 「另存为…」：目标目录 + 新名称，自动加序号；
- 状态胶囊显示当前项目名；右侧显示「自动保存 HH:MM:SS」或「有未保存改动」。

上次项目路径存 `localStorage["agentcut.project"]`；页面打开时自动恢复
该项目。手动加载普通 IR 会解绑项目，避免自动保存覆盖原工程。

## 3. 自动保存

| 触发 | 行为 |
|---|---|
| 编辑后 2s 防抖 | 时间线与 UI 写入项目包，并打一份快照 |
| 窗口失焦 | 立即保存一次 |
| 每 30s | 若仍有未保存改动则保存 |
| 手动「保存项目」 | 立即保存，不等待防抖 |

保存调用 `POST /api/project/save`：

```json
{
  "package": "D:/work/demo.agentcut",
  "timeline": { "...": "IR v2" },
  "ui": { "playhead": 2.5, "zoom": 24, "selected": ["c2"] },
  "snapshot": true
}
```

服务端仍做 `V2Plan.validate()` 和原子写；快照环形保留 5 份。

## 4. 崩溃恢复

`project.json` 的 `lastCleanExitAt` 是判定依据：

- 打开项目：记录 `sessionStartedAt`，清空 `lastCleanExitAt`；
- 正常关闭：`beforeunload` 时若没有未保存改动，用 `sendBeacon`
  调 `/api/project/close` 写正常退出时间；
- 崩溃/强杀：不会触发 `beforeunload`，下次打开时
  `status.needsRecovery = true`。

编辑器打开项目后，如返回 `recovery.needsRecovery`，弹出模态框：

- 标题「检测到上次未正常退出」；
- 显示项目路径、最近快照时间、上次正常退出时间；
- 「恢复并另存」→ `POST /api/project/recover`，生成
  `<名称>-recovered.agentcut`，原项目只读不改；
- 「忽略」→ 继续使用磁盘上的时间线。

恢复包打开后 `lastCleanExitAt` 为空、快照为空，不会再次弹恢复框。

## 5. P3 验收清单

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 新建/打开/保存/另存/最近项目可用 | ✅ | P3-2 `test_desktop_project.py`；P3-6 项目栏与浏览器打开 |
| 2 | 裁剪/拆分/波纹删除/撤销重做稳定 | ✅ | P3-3/P3-4 单测；浏览器拆分 10→11、撤销 11→10、重做 10→11 |
| 3 | 重启回到最近一次自动保存 | ✅ | 浏览器：拆分后等待「自动保存」，刷新仍为 11 段 |
| 4 | 强杀后恢复对话框，恢复不覆盖原项目 | ✅ | 浏览器：弹窗「检测到上次未正常退出」→「恢复并另存」→ `crash-demo-recovered` |
| 5 | 构建导出 MP4；同名自动后缀 | ✅ | `test_p3_e2e_export.py`：120.0s、34.6 MB、`out.mp4`；同名 `-2` 由 `test_p3_export.py` 覆盖 |
| 6 | 全程不打开终端 | ✅ | 浏览器完成任务中心/模型管理/恢复/自动保存；导出走 HTTP 任务，脚本不调用 CLI |

## 6. 安全清单

| 项 | 结果 | 证据 |
|---|---|---|
| 仅监听 127.0.0.1 + 一次性 token | ✅ | `test_p3_recovery.py` 无 token 401；桌面壳 smoke |
| `contextIsolation=true` / `sandbox=true` / `nodeIntegration=false` | ✅ | `test_desktop_shell.py` 静态检查 |
| preload 白名单 | ✅ | 仅 `bootstrap/info/openLogs/relaunchSidecar/openExternal/projectDialog/showInFolder/onMenu` |
| 路径穿越拒绝 | ✅ | 快照 `../project.json` 拒绝（P3-2）；`/api/media/stream` 穿越返回 403/404 |
| 外部链接白名单 | ✅ | Electron `setWindowOpenHandler` deny + `openExternal` 仅 http(s) |
| 生产不暴露 devtools / token 不入日志 | ✅ | `webPrefs` 仅开发打开 devtools；sidecar 参数输出脱敏 |

## 7. 测试

- `python scripts/test_p3_recovery.py`：自动保存/恢复/关闭标记静态检查，
  HTTP 新建 → 打开 → 保存快照 → 崩溃标记 → 恢复另存 → 正常退出，
  token 401 与媒体路径穿越；
- `python scripts/test_p3_e2e_export.py`：真实素材拼 120s IR →
  preflight → build 任务 → 轮询 → 校验 `out.mp4` 34.6 MB / 120.0s；
- 浏览器 E2E：
  - 打开种子项目 → 恢复弹窗 → 恢复并另存 → 10 段加载；
  - 拆分到 11 段 → 4s 后显示「自动保存」→ 刷新 → 自动打开同一项目仍为 11 段；
- 全量回归 18 个脚本（P0/P1/P2、模仿评测、IR v2、E3/E4、桌面壳、
  项目文件、时间线编辑、撤销重做、P3-5、P3-6）全部通过。

## 8. 已知限制

- 新建/另存对话框目前用浏览器 `prompt`，Electron 原生目录选择已在
  preload 暴露，后续可替换；
- 关闭标记依赖 `beforeunload` + beacon；进程被直接 kill 时会走恢复；
- 任务列表仍在 sidecar 内存，重启清空；
- 两分钟导出 E2E 走 HTTP 任务而非浏览器点击，二者使用同一套
  `/api/projects/build` + JobManager；
- 模型管理只读，下载/替换/重建索引留给 P5。

## 9. P3 结论与下一步

P3 的六个里程碑全部完成：Electron 壳、项目文件、多轨编辑、撤销重做、
任务与导出、自动保存与恢复。桌面端已能覆盖「打开项目 → 编辑 → 自动
保存 → 崩溃恢复 → 导出成片」的主链路。

P4 建议优先：

1. 原生目录对话框替换 prompt，最近项目卡片与项目主页；
2. 任务持久化与失败重试；
3. 模型管理动作（下载/重建索引）与打包分发；
4. 2 分钟工程的浏览器全链路回归纳入 CI（开启 GPU 时）。
