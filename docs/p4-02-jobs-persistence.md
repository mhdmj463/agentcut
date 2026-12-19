# P4-2 任务持久化与重试

> 日期：2026-12-10
> 前置：P4-1 项目主页与原生对话框已完成（`docs/p4-01-home-dialogs.md`）。
> 目标：应用被杀或崩溃后，任务中心仍能看到「已中断」的任务，并能用
> 原参数一键重试；已完成任务可清理，避免状态文件无限增长。

## 1. 交付范围

| 能力 | 实现 |
|---|---|
| 状态持久化 | `<素材库 home>/jobs.json`，原子替换写入 |
| 中断识别 | 启动时把 `queued` / `running` 标为 `interrupted` |
| 参数记录 | 创建任务时保存 JSON 参数，用于重建执行函数 |
| 一键重试 | `POST /api/jobs/{id}/retry`，创建新任务并记录 `retryOf` |
| 清理策略 | `POST /api/jobs/cleanup` 删除已完成/失败/取消，保留中断 |
| 结果回放 | 完成任务只落盘路径类 `resultHint`，重启后可播放成片 |
| 事件回放 | 恢复任务预置终止事件，SSE 立即返回并关闭 |
| 前端 | 任务中心新增「已中断」筛选、「重试」「清理已完成」 |

## 2. 数据格式

`jobs.json`：

```json
{
  "version": 1,
  "savedAt": 1796879000.0,
  "jobs": [
    {
      "id": "crashed1",
      "kind": "library.cards",
      "status": "interrupted",
      "progress": 0.4,
      "message": "上次运行被中断，可重试",
      "createdAt": 1796878990.0,
      "startedAt": 1796878991.0,
      "finishedAt": 1796879010.0,
      "error": null,
      "params": {},
      "attempt": 1,
      "retryOf": null,
      "resultHint": null
    }
  ]
}
```

约定：

- 只保留最近 100 条（`JOB_PERSIST_KEEP`）；
- 参数序列化后超过 256 KB 时不落盘（任务仍可运行，但不可重试）；
- `resultHint` 只保留 `output/folder/project/path/out/report/name/package`
  等标量，避免把整份 IR 写进状态文件；
- 写入使用 `.{name}.{pid}.tmp` + `os.replace`，失败不影响任务本身。

## 3. 生命周期

```
create ──→ queued ──(线程启动)──→ running ──→ done / failed / cancelled
   │                              │
   └──────── 落盘 ────────────────┘
进程被杀：下次启动把 queued/running → interrupted（预置 interrupted 事件）
```

- `JobManager.register(kind, builder)` 注册「参数 → 执行函数」工厂；
- 服务启动时 `register_builders()` 为 8 种任务类型注册工厂：
  `library.index`、`library.cards`、`script.assemble`、`project.build`、
  `project.export`、`project.proxy`、`cut.analyze`、`cut.run`；
- `retry()` 用持久化参数重建执行函数，新任务 `attempt` 递增；
- `retryable` 由服务端动态计算：有参数 + 已注册工厂 + 状态为
  `failed` / `interrupted`。

## 4. HTTP 与 CLI

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/jobs` | 任务列表，含 `retryable` |
| GET | `/api/jobs/{id}` | 任务详情 + `result` |
| POST | `/api/jobs/{id}/cancel` | 取消运行中任务 |
| POST | `/api/jobs/{id}/retry` | 重试失败/中断任务，返回新任务 |
| POST | `/api/jobs/cleanup` | 清理已结束任务（保留中断） |
| GET | `/api/jobs/{id}/events` | SSE；恢复任务立即回放终止事件并关闭 |

CLI 的 `serve` 与桌面壳共用同一份 `jobs.json`；CLI 直接调用服务层时
不创建任务，因此不受影响。

## 5. 前端

- 任务状态新增 `interrupted`，文案「已中断」；
- 筛选新增「已中断」，顶栏新增「清理已完成」；
- 失败/中断且 `retryable` 的任务显示「重试」按钮，点击后选中新任务；
- `useJob` 处理 `interrupted` 事件，避免 SSE 一直等待；
- 任务行保留 attempt 信息（接口字段），后续可用于展示重试次数。

## 6. 安全与边界

- `jobs.json` 只保存在本地素材库 home，不上传；
- 参数落盘前做 JSON 序列化与大小检查，不接受任意可执行内容；
- 重试只允许注册过的任务类型，找不到工厂返回 409；
- 运行中任务不能重试（409），不存在的任务返回 404；
- 状态写入失败只记录，不影响任务执行结果。

## 7. 关键文件

| 文件 | 作用 |
|---|---|
| `agentcut/services/jobs.py` | Job 状态、持久化、恢复、重试、清理 |
| `agentcut/server/app.py` | 任务工厂注册、retry/cleanup 接口、SSE |
| `web/src/types.ts` | `interrupted` 与 `attempt/retryOf/retryable` |
| `web/src/api.ts` | `retryJob`、`cleanupJobs` |
| `web/src/hooks/useJob.ts` | 中断事件处理 |
| `web/src/views/TasksView.tsx` | 中断筛选、重试、清理按钮 |

## 8. 验证

`python scripts/test_p4_jobs.py`：

- 前端静态：持久化常量、中断状态、重试/清理接口、按钮与样式；
- 单元：运行中用文件快照模拟进程被杀 → 新实例标记 interrupted →
  重试完成 → attempt 递增 → 完成状态与成片提示跨重启保留；
- HTTP：预置 running 任务 → 重启后列表显示已中断且可重试 →
  SSE 立即回放 interrupted → 重试完成 → 原中断任务保留 →
  404/清理 → `jobs.json` 同步 → 二次重启仍显示中断；
- `npm run build`。

回归：

- `python scripts/test_p4_home.py` 全部通过；
- `python scripts/test_p3_export.py` 全部通过。

浏览器实测（任务中心）：

- 预置 `library.cards` 中断任务显示「已中断」与「重试」；
- 点击重试后约 3 秒出现新的 `library.cards` 任务并显示「完成」。

## 9. 已知限制与后续

- 任务进度只在状态转换时落盘，强杀后进度可能停留在开始或完成时刻；
- 参数超过 256 KB 的任务（超大内联时间线）不可重试，需先保存为文件再构建；
- 仅保留最近 100 条，更早的记录会被自动淘汰；
- 清理不影响正在运行或已中断的任务；
- 任务队列仍是「创建即并发执行」，并发上限与排队策略留给 P4-3/P4-6 评估；
- `jobs.json` 跟随素材库 home；打包后需把 home 指到 Electron `userData`，
  避免写入安装目录（P4-4 处理）。
