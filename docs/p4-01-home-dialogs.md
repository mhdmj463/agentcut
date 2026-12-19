# P4-1 项目主页与原生对话框

> 日期：2026-12-10
> 前置：P4 就绪报告 `docs/p4-00-readiness.md`；P3 项目包/编辑/恢复已完成。
> 目标：把「打开项目 → 编辑 → 自动保存 → 导出」的入口从开发者路径
> 收敛成普通用户可理解的项目主页，并接上系统对话框与文件关联。

## 1. 交付范围

| 能力 | 实现 |
|---|---|
| 四页导航 | 项目主页 / 编辑器 / 任务中心 / 模型管理 |
| 编辑器内部标签 | 素材库 / 脚本 / 时间线 / 导出（保持挂载，切换不丢状态） |
| 最近项目卡片 | 名称、路径、画幅/帧率、时长、打开时间、质量标记、待恢复标记 |
| 新建项目 | 原生目录选择 + 项目名弹窗（浏览器回退为路径输入弹窗） |
| 打开项目 | 原生目录选择；项目栏仍保留路径输入与回车打开 |
| 另存为 | 原生目录选择 + 新项目名弹窗 |
| 导入 Concat 工程 | 选择含 `project.ir.json` 的目录，转换为 `.agentcut` 项目 |
| 文件关联 | 启动参数与 `second-instance` 里的 `.agentcut` / `project.ir.json` 直接打开 |
| 应用菜单 | 新建/打开/导入转发主页；保存/另存转发时间线 |

## 2. 导航结构

```
项目主页（home）
├─ 新建项目
├─ 打开项目…
├─ 导入 Concat 工程…
└─ 最近项目卡片（打开 / 定位 / 移除）

编辑器（editor）
├─ 素材库
├─ 脚本
├─ 时间线
└─ 导出

任务中心（tasks）
模型管理（models）
```

编辑器四个标签始终挂载，仅用 `display` 切换。这样切换标签不会重建
`TimelineView`，撤销栈、选区、播放头与未保存改动都能保留；自动保存
逻辑继续生效。

## 3. 交互流程

### 3.1 新建

1. 主页点「新建项目」→ 系统目录对话框选择存放位置；
2. 弹窗输入项目名（默认「未命名项目」）；
3. `POST /api/project/new` → 进入编辑器时间线标签。

### 3.2 打开

1. 主页点「打开项目…」或最近卡片「打开」；
2. `POST /api/project/open`；
3. 结果写入 store 的 `pendingProject`，编辑器应用后清空；
4. 若检测到未正常退出，沿用 P3-6 恢复对话框；
5. 最近项目接口会返回 `needsRecovery` 卡片标记（最多检查前 8 个）。

### 3.3 另存

1. 项目栏「另存为…」→ 系统目录对话框；
2. 输入新项目名（默认 `<原名>-副本`）；
3. `POST /api/project/save-as`，完成后自动打开新包。

### 3.4 导入 Concat 工程

1. 主页点「导入 Concat 工程…」→ 选择工程目录；
2. 输入导入项目名（默认取 IR 的 `project.name`，其次目录名）；
3. `POST /api/project/import`：
   - 读取 `project.ir.json`（兼容 UTF-8 BOM）；
   - 旧 IR 自动迁移到 v2；
   - 相对素材路径按工程目录解析为绝对路径，不复制素材；
   - 写入 `<素材库 home>/projects/<名称>.agentcut/`（同名自动加序号）；
   - 记录 `importedFrom {source, ir, name}` 与 `materialRoot`。
4. 进入编辑器，可直接编辑、预览与导出。

## 4. 浏览器回退

桌面壳通过 preload 暴露 `projectDialog(mode)`，调用 Electron 原生目录
对话框。浏览器预览没有 `window.agentcut`，`useFolderPicker` 自动回退到
站内弹窗输入绝对路径，保证开发与自动化测试可用。

## 5. 文件关联

- 主进程 `extractOpenPath(argv)` 识别 `.agentcut` 目录与 `project.ir.json`；
- 首次启动：参数暂存，窗口加载完成后通过 `agentcut:openPath` 推给渲染进程；
- 已启动：`second-instance` 取新参数并转发，同时恢复/聚焦窗口；
- 渲染进程启动时先 `consumeOpenPath()` 兜底，再发 `agentcut:ready`
  握手；主进程收到握手后才推送待打开路径，避免事件早于监听注册。

安装包阶段的 `fileAssociations` 注册与卸载清理放在 P4-4。

## 6. 安全与边界

- 仍只监听 `127.0.0.1`，桌面壳请求带一次性 token；
- 导入不复制素材，不修改源工程；
- 媒体预览白名单扩展到「导入时登记的素材根目录」
  `<素材库 home>/media-roots.json`（最多 50 条），未登记路径仍返回 403；
- 项目名沿用 P3 的非法字符清理与同名序号；
- 导入失败（目录无 IR、JSON 非法、IR 校验失败）返回 400 并给出明确原因。

## 7. 关键文件

| 文件 | 作用 |
|---|---|
| `agentcut/services/project.py` | `import_project`、`register_media_root`、默认项目目录、BOM 兼容读取 |
| `agentcut/server/app.py` | `POST /api/project/import` |
| `agentcut/cli.py` | `project import <来源> --parent --name` |
| `web/src/store.tsx` | 四页导航、`editorTab`、`pendingProject` |
| `web/src/views/HomeView.tsx` | 主页入口、最近项目卡片、恢复标记 |
| `web/src/views/EditorView.tsx` | 编辑器四标签（保持挂载） |
| `web/src/components/Prompts.tsx` | 原生目录对话框 / 浏览器回退弹窗 |
| `web/src/App.tsx` | 文件关联、菜单转发 |
| `desktop/electron/main.mjs` | `extractOpenPath`、`second-instance`、对话框模式、菜单导入 |
| `desktop/electron/preload.cjs` | `onOpenPath`、`consumeOpenPath` |

## 8. 验证

`python scripts/test_p4_home.py`：

- 前端静态：四页导航、编辑器标签、主页入口、最近项目、原生对话框、
  菜单转发、文件关联监听；
- Electron 静态：参数解析、`second-instance`、对话框模式、菜单导入；
- HTTP：导入（相对路径转绝对、BOM 兼容、指定/默认父目录、最近项目、
  401、400、移除最近项目）、导入后媒体预览 200；
- CLI：`project import` 生成项目包；
- `npm run build`。

浏览器实测：

- 主页四导航与三个入口正常，最近项目显示「演示项目」；
- 最近卡片「打开」→ 编辑器四标签 + 项目栏；
- 「导入 Concat 工程…」→ 路径/名称弹窗 → 编辑器显示「导入演示」1 片段 4.0s。

回归：

- `python scripts/test_desktop_shell.py` 全部通过（含 Electron smoke/window）；
- `python scripts/test_p3_recovery.py` 全部通过。

## 9. 已知限制与后续

- 安装包尚未注册 `.agentcut` 文件关联（P4-4 与 NSIS 一起做）；
- 最近项目卡片的恢复状态只检查前 8 个，避免首屏过多请求；
- 导入只支持目录/JSON，不支持拖拽与压缩包（P4-3 再评估）；
- 素材根登记只增不减，P4-3 提供清理入口；
- 原生「新建」是「选目录 + 输入名称」两步，P4-3 可合并为保存对话框。
