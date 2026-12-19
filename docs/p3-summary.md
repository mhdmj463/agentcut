# P3 总结：桌面端可用闭环

> 日期：2026-12-10
> 范围：P3-0 ～ P3-6
> 相关文档：`docs/p3-00-readiness.md`、`docs/p3-01` ～ `docs/p3-07`

## 1. 一句话结论

P3 把 AgentCut 从「Web 四视图 + CLI」推进到「Electron 桌面端 + `.agentcut`
项目 + 多轨编辑 + 撤销重做 + 任务/导出 + 自动保存/崩溃恢复」，
主链路「打开项目 → 编辑 → 自动保存 → 崩溃恢复 → 导出 MP4」已跑通，
可以不打开终端完成 2 分钟工程的编辑与导出。

## 2. 交付物

### 2.1 代码

| 模块 | 文件 | 说明 |
|---|---|---|
| Electron 壳 | `desktop/electron/{main.mjs,preload.cjs,sidecar.mjs,splash.html}` | 窗口、菜单、原生目录对话框、sidecar 生命周期、token、日志 |
| 项目包 | `agentcut/services/project.py` | 新建/打开/保存/另存/最近项目、原子写、快照、恢复、重链 |
| 时间线编辑 | `web/src/timeline/edit.ts` | 裁剪/拆分/删除/波纹删除/移动/改入出点/吸附 |
| 撤销重做 | `web/src/timeline/history.ts` | 快照式命令栈 100 步、选区/播放头恢复 |
| 编辑器 UI | `web/src/components/Timeline.tsx`、`web/src/views/TimelineView.tsx` | 多轨渲染、缩放滚动、播放头、项目栏、自动保存、恢复弹窗 |
| 任务与导出 | `web/src/views/{TasksView,ModelsView,ExportView}.tsx` | 任务中心、模型管理、preflight 检查 |
| 导出检查 | `agentcut/services/timeline.py`、`agentcut/executor.py` | preflight 五项检查、同名工程自动后缀、v2 感知加载 |
| 服务接口 | `agentcut/server/app.py`、`agentcut/cli.py` | `/api/project/*`、`/api/projects/preflight`、`project` 子命令 |

### 2.2 文档

| 文档 | 内容 |
|---|---|
| `p3-00-readiness.md` | P3 架构、项目包、里程碑、验收、风险 |
| `p3-01-ux-wireframe.md` | 项目主页/编辑器/任务中心/模型管理线框 |
| `p3-02-electron-shell.md` | Electron 45 + sidecar 生命周期与安全基线 |
| `p3-03-project-file.md` | `.agentcut` 包、原子写、快照/恢复、最近项目 |
| `p3-04-timeline-editing.md` | 多轨编辑、缩放、吸附、快捷键 |
| `p3-05-undo-redo.md` | 快照式命令栈与手势合并 |
| `p3-06-tasks-export.md` | 任务中心、模型管理、preflight、同名后缀 |
| `p3-07-recovery-acceptance.md` | 自动保存、崩溃恢复、P3 验收与安全清单 |

## 3. 验收结果

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 新建/打开/保存/另存/最近项目 | ✅ | P3-2 回归 + P3-6 浏览器打开项目 |
| 2 | 裁剪/拆分/波纹删除/撤销重做 | ✅ | 13 项编辑单测 + 5 项命令栈单测；浏览器 10→11→10→11 |
| 3 | 重启回到最近自动保存 | ✅ | 浏览器：拆分后 4s 自动保存，刷新仍 11 段 |
| 4 | 强杀恢复且不覆盖原项目 | ✅ | 浏览器：恢复弹窗 → `crash-demo-recovered` |
| 5 | 导出 MP4、同名自动后缀 | ✅ | 120.0s / 34.6 MB `out.mp4`；同名 `-2` |
| 6 | 全程不打开终端 | ✅ | 浏览器项目/任务/导出 + HTTP 任务链路 |

安全清单：token 401、`contextIsolation/sandbox/nodeIntegration` 基线、
preload 白名单、快照与媒体路径穿越拒绝、外链白名单，全部通过。

## 4. 关键决策

1. **Electron 45 + Python sidecar**：Concat 仍是独立进程，AGPL 合规；
   sidecar 只监听 `127.0.0.1`，一次性 token 同时支持 Header 与查询参数
   （SSE/媒体无法自定义头）。
2. **IR v2 是唯一时间线合同**：项目包只存 `timeline.ir.json`，UI 状态
   放 `ui.json`，编辑操作全部是 IR 纯函数。
3. **`.agentcut` 目录包**：`project.json` + `timeline.ir.json` + `ui.json`
   + `snapshots/` + `renders/`；原子写，保存前 `V2Plan.validate()`。
4. **快照式命令**：命令保存 before/after IR 与选区/播放头；拖拽在
   `pointerup` 合并为一条，减少逆操作实现成本。
5. **手动导出不跑模仿质量门**：preflight 只做 IR/片段/素材/命名检查，
   避免把 P2 评测链路耦合进手动导出。
6. **同名工程自动 `-2`、`-3`**：检查与构建共用 `unique_project_name`，
   避免 Concat `project_create` 因重名失败。

## 5. 质量数据

- Python 回归：19 个脚本全部通过（含 P3-6 后新增的 recovery、E2E）；
- 前端：`npm run build` 通过，TS 严格模式无错误；
- 浏览器 E2E：项目打开/恢复/自动保存/刷新持久化/导出检查；
- 导出 E2E：真实素材 120s、720×1280@30、成片 34.6 MB；
- 桌面壳：`--smoke` 与 `--smoke-window` 通过，退出无残留 sidecar。

## 6. 遗留问题

| 问题 | 影响 | 建议阶段 |
|---|---|---|
| 新建/另存仍用浏览器 `prompt` | 体验与桌面不一致 | P4-1 |
| 导航六项，未按线框收敛为「项目主页/编辑器/任务中心/模型管理」 | 信息架构混乱 | P4-1 |
| 任务只在 `JobManager` 内存，重启清空、失败不能重试 | 长任务体验差 | P4-2 |
| 模型管理只读，无法下载/重建索引 | 新机器门槛高 | P4-3 |
| 未打安装包，依赖系统 Python/Node | 无法交付普通用户 | P4-4 |
| P2 评测集未搭（人工标注 0/47、风格向量为空、视觉增益未证明） | 质量门缺乏真实数据 | P4-5 |
| 没有性能基线（冷启动、打开 2 分钟工程、导出耗时、内存） | 无法判断回归 | P4-6 |

## 7. 经验与教训

- **长任务不要用 `PIPE` 不读**：E2E 中 sidecar 的 stdout 管道被 Concat
  日志写满会阻塞服务；测试脚本改用 `DEVNULL`。桌面壳已有日志流消费，
  但后续脚本仍需注意。
- **v2 感知加载是必要修复**：`_load_plan` 之前按 v1 校验，空 v2 工程会
  报「media 不能为空」；按 `irVersion` 分流后，空项目与 v2 约束都正确。
- **拖拽必须手势合并**：每次 pointermove 入栈会淹没历史；以手势起点
  到终点生成一条命令，撤销符合直觉。
- **自动保存与命令栈解耦**：撤销/重做只改内存 IR，2s 防抖再落盘，
  避免一次拖动产生多个快照。
- **恢复必须另存**：`-recovered` 包保证原项目不被覆盖，用户可对比。

## 8. 对 P4 的含义

P3 解决了「能不能用」，P4 要解决「能不能交付」：

1. 先做**项目主页与原生对话框**，把六项导航收敛；
2. 再做**任务持久化/重试**，让长任务可恢复；
3. 接着做**模型下载/索引重建**与**打包分发**；
4. 最后用**真实评测集与性能基线**完成发布验收。

P4 里程碑与验收见 `docs/p4-00-readiness.md`。
