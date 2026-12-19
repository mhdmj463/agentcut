# P3-2 项目文件与自动保存

> 日期：2026-12-08
> 状态：已完成；P3-2 里程碑见 `docs/p3-00-readiness.md` §8。
> 代码：`agentcut/services/project.py`、`agentcut/server/app.py`、
> `agentcut/cli.py`、`desktop/electron/{main.mjs,preload.cjs}`。
> 测试：`scripts/test_desktop_project.py`。

## 1. 目标与范围

让工程脱离 CLI：新建、打开、保存、另存、最近项目、缺失素材重链，
以及自动保存快照与崩溃恢复。P3-2 只做项目文件与元信息，不做时间线
交互编辑（P3-3）、撤销重做（P3-4）与导出 UI（P3-5）。

退出条件：重启应用后能打开同一项目，时间线与 UI 状态一致；强杀后
能从快照另存恢复，且不覆盖原项目。

## 2. 项目包结构

```
<名称>.agentcut/
├─ project.json          # 元信息、会话时间、正常退出标记
├─ timeline.ir.json      # IR v2，唯一时间线真相
├─ ui.json               # 播放头/缩放/选中/面板，可重建
├─ snapshots/            # 自动保存环形快照（默认保留 5 份）
│  ├─ 20261208-183124-120.timeline.ir.json
│  └─ 20261208-183124-120.ui.json
└─ renders/              # 导出指针（成片可放项目外）
```

注意与 E13-5 自动交付的 `project.agentcut/` 区分：后者是 Concat 工程
目录（含 `project.ir.json`），没有 `project.json`。打开时会明确提示
「这是 Concat 工程目录，不是 AgentCut 项目包」。

## 3. project.json

| 字段 | 说明 |
|---|---|
| `schemaVersion` | 项目包格式版本，当前 1 |
| `name` | 项目显示名（可改，不随目录改名） |
| `createdAt` / `updatedAt` | 创建/最近保存时间（本地时区 ISO） |
| `openedAt` | 最近一次打开时间 |
| `sessionStartedAt` | 本次会话开始时间；正常退出置空 |
| `lastCleanExitAt` | 正常退出时间；崩溃恢复判定依据 |
| `width` / `height` / `fps` | 来自时间线 project 字段 |
| `materialRoot` | 可选素材根目录 |
| `recoveredFrom` | 恢复包记录：原包、快照名、恢复时间 |
| `copiedFrom` | 另存为记录的原包路径 |

时间线与 UI 的写盘顺序：先 `timeline.ir.json`，再 `ui.json`，最后
`project.json`。任何一步失败都不会留下半写的目标文件。

## 4. 写入规则

- **原子写**：同目录 `.文件名.<pid>.tmp` → `os.replace`，避免半写；
- **保存前校验**：`V2Plan.from_dict(doc).validate()`，失败抛
  `ProjectError`，磁盘版本保持原样；
- **旧 IR 迁移**：打开或新建时遇到 1.x 自动调用 `migrate_doc`，返回
  `migrated: true`；
- **唯一命名**：同名包自动 `-2`、`-3`；非法字符替换为 `-`；
- **素材不复制**：只存绝对路径；相对路径按项目包目录解析。

## 5. 自动保存与快照

- 快照文件：`snapshots/<timestamp>.timeline.ir.json`，相邻
  `<timestamp>.ui.json` 保存同刻 UI；
- 环形保留：按文件名倒序保留最近 `SNAPSHOT_KEEP=5` 份，其余连同 UI
  一起删除；
- 同一毫秒重复写入自动加 `-1`、`-2` 后缀；
- P3-2 提供 `save_project(snapshot=True)` 与独立 `snapshot` 接口；
  2s 防抖、失焦、30s 定时由 P3-6 的编辑器接入。

## 6. 崩溃恢复

`status()` 判定：

```
需要恢复 = 存在快照 且（lastCleanExitAt 为空 或 最新快照晚于正常退出时间）
```

- 打开项目：记录 `sessionStartedAt`、清空 `lastCleanExitAt`；
- 正常退出：`close_project()` 写 `lastCleanExitAt`；
- 恢复：`recover_project()` 读取指定/最新快照，另存为
  `<名称>-recovered.agentcut`，原项目只读不改；
- 恢复包继承原 `project.json` 的字段，并写入 `recoveredFrom`。

## 7. 缺失素材与重链

- `missing_media()` 遍历 `media`，`path` 与 `proxy` 都不存在才判定缺失；
- 打开项目返回 `missingMedia: [{id, path, proxy, basename}]`；
- `relink_media(package, mapping)`：键可以是 media id 或旧路径，值必须
  是存在的文件；更新后重新校验 IR 并原子写盘；
- 重链失败返回 400，磁盘不变。

## 8. 最近项目

- 位置：`<素材库 home>/recent-projects.json`（默认工作区 `.agentcut/`）；
- 桌面与 Web 共用同一份列表；
- 打开/新建/另存/恢复自动置顶，按规范化路径去重，最多 12 条；
- 记录名称、画幅、时长、质量标记、修改/打开时间；
- 读取时检查 `project.json`，路径失效标记 `missing: true`；
- 支持 `remove_recent` 移除记录（不删项目文件）。

## 9. HTTP API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/project/recent` | 最近项目 |
| GET | `/api/project/status?package=` | 恢复状态与快照 |
| GET | `/api/project/snapshots?package=` | 快照列表 |
| POST | `/api/project/new` | 新建（`parent/name/timeline/width/height/fps`） |
| POST | `/api/project/open` | 打开（返回时间线、UI、缺失素材、恢复状态） |
| POST | `/api/project/save` | 保存（`timeline/ui/meta/snapshot/keep`） |
| POST | `/api/project/save-as` | 另存（`targetDir/name`） |
| POST | `/api/project/snapshot` | 给当前磁盘状态或传入时间线打快照 |
| POST | `/api/project/recover` | 用快照恢复为 `-recovered` 包 |
| POST | `/api/project/relink` | 重链素材（`mapping`） |
| POST | `/api/project/close` | 标记正常退出 |
| POST | `/api/project/recent/remove` | 移除最近记录 |

所有端点走 `_TokenMiddleware`，桌面壳请求需带 `X-AgentCut-Token`。

## 10. CLI

```bash
python -m agentcut project new D:\work --name 手机摄影-01
python -m agentcut project open D:\work\手机摄影-01.agentcut
python -m agentcut project save <包> --timeline timeline.ir.json --ui ui.json --snapshot
python -m agentcut project save-as <包> --target-dir D:\work --name 副本
python -m agentcut project recent
python -m agentcut project status <包>
python -m agentcut project recover <包> [--snapshot 20261208-183124-120]
python -m agentcut project relink <包> --map m2=D:\media\new.mp4
python -m agentcut project close <包>
```

`project new` 的位置参数也可以直接给父目录，`--name` 缺省为「未命名项目」。

## 11. 桌面壳接入

P3-2 在 Electron 主进程补了项目文件相关的最小能力：

- `agentcut:projectDialog`：`open` / `new` / `saveAs` 三种目录选择；
- `agentcut:showInFolder`：在资源管理器中定位项目；
- 菜单「文件」新增新建/打开/保存/另存为，通过 `agentcut:menu` 事件
  通知渲染进程（`{action: "project:new" | "project:open" |
  "project:save" | "project:save-as"}`）；
- preload 暴露 `projectDialog`、`showInFolder`、`onMenu`，仍不暴露
  `ipcRenderer`，保持 `contextIsolation/sandbox` 基线。

渲染进程接这些事件、维护脏状态与自动保存定时器放到 P3-3/P3-6。

## 12. 测试

`python scripts/test_desktop_project.py` 覆盖 9 组：

1. 包结构、唯一命名、非法字符、v1→v2 迁移；
2. 非法 IR 拒绝且不覆盖磁盘、原子写、快照环形 5 份、无 `.tmp` 残留；
3. 打开一致、正常退出标记、崩溃判定；
4. 恢复另存、`recoveredFrom`、重复恢复加序号、快照路径穿越拒绝；
5. 缺失素材列表、按 id 重链、无效目标拒绝；
6. 最近项目去重/置顶/移除/失效标记；
7. HTTP 全端点 + 无 token 401 + 无效包 400；
8. CLI `project new` / `project recent`；
9. Electron 对话框与菜单静态检查。

全量回归（P0/P1/P2、模仿评测、IR v2、执行器、参考拆解、E3/E4、
桌面壳、项目文件）全部通过。

## 13. 已知限制

- 自动保存节奏与脏状态由 P3-6 接入，本阶段只有服务与接口；
- 项目包不打包素材，移动素材后需要重链；
- 暂不复制 `renders/` 与 `history/`，另存/恢复只带时间线与 UI；
- 与 Concat 工程目录的导入转换（`project.ir.json` → IR v2）留到 P3-5
  导出/任务中心时处理。

## 14. 下一步

P3-3 多轨时间线：轨道/片段渲染、缩放滚动、选中、trim/split/ripple
delete、吸附；编辑结果通过本模块的 `save_project` 落盘。
