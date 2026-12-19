# P0-02 本地 HTTP 服务（agentcut/server/）

> 完成时间：2026-12-02
> 目标：FastAPI 暴露服务层能力，长任务用 SSE 推进度，静态资源可托管。

## 1. 结构

```
agentcut/server/
├─ __init__.py      # create_app
└─ app.py           # 路由、请求模型、SSE、静态托管、错误映射
```

启动方式（详见 `p0-03-serve.md`）：

```powershell
python -m agentcut serve --port 8765
```

- 所有业务端点都是同步函数，FastAPI 放进线程池执行；
  Concat / ASR / 渲染不会阻塞事件循环。
- 默认只监听 `127.0.0.1`，不做鉴权，定位是本机单用户工具。

## 2. API 一览

### 诊断

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 版本、素材库、导出目录、Concat 路径 |
| GET | `/api/doctor` | Concat 版本、MCP 模式、可写目录、工具数 |
| GET | `/api/probe?path=` | 探测单个素材 |

### 素材库

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/library/stats` | 素材数 / 镜头数 / 总时长 |
| GET | `/api/library/search?q=&n=&semantic=` | 关键词 + 可选语义检索 |
| POST | `/api/library/index` | 长任务：扫描目录并索引 |
| GET | `/api/library/cards?refresh=` | 景别与画质分布 |
| POST | `/api/library/cards/refresh` | 长任务：重算镜头卡 |

### 脚本 → 时间线

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/script/parse` | 解析脚本文本或文件 |
| POST | `/api/script/query` | 生成检索意图 |
| POST | `/api/script/rank` | 七项约束重排 |
| POST | `/api/script/assemble` | 长任务：装配 IR + 报告 |

### 工程

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/projects/inspect?folder=&plan=` | 读取工程时间线，可选一致性校验 |
| POST | `/api/projects/build` | 长任务：IR → 工程（可导出） |
| POST | `/api/projects/export` | 长任务：加载已有工程并导出 |
| POST | `/api/projects/diff` | 两份 IR 的内容改动 |
| POST | `/api/projects/lock` | 按单元锁定/解锁 |
| POST | `/api/projects/regen` | 局部重生成，其他时间码不动 |

### 粗剪

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/cut/analyze` | 长任务：转写 + 断句 + cut list |
| POST | `/api/cut/run` | 长任务：分析 → 构建 → 导出 |

### 任务

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/jobs?limit=` | 最近任务列表 |
| GET | `/api/jobs/{id}` | 任务快照 + 结果 |
| POST | `/api/jobs/{id}/cancel` | 请求取消 |
| GET | `/api/jobs/{id}/events` | SSE 事件流 |

请求字段使用 camelCase，例如：

```json
{
  "path": "examples/demo.json",
  "name": "p0-api-202104",
  "export": false
}
```

## 3. 长任务与 SSE

`services/jobs.py` 用后台线程执行任务，每个任务维护可回放事件流：

```
event: snapshot   {id, kind, status, progress, message, ...}
event: log        {message, progress}
event: progress   {progress, message}
event: done       {result, job}
event: error      {error, job}
event: cancelled  {job}
```

- 连接时先回放已有事件，因此任务结束后仍可 `GET /events` 拿到完整终态；
- 15 秒无事件发送 `: ping` 心跳；
- 取消通过 `JobCancelled`（继承 `BaseException`）中断，避免被业务层
  `except Exception` 吃掉；
- 事件最多保留 1000 条。

取消粒度：索引/分析在每条日志处检查；导出只能在轮询边界检查，
Concat 已开始的渲染会先跑完，这是当前已知限制。

## 4. 静态资源托管

- `web/` 目录存在时，挂载到 `/`（`StaticFiles(html=True)`）；
- 不存在时，`/` 返回服务信息 JSON，不影响 `/api/*`；
- P1 的 React 前端直接放进 `web/` 即可，无需改服务端。

## 5. 错误映射

| 异常 | HTTP |
|---|---|
| `PlanError` | 400 |
| `ValueError` / `AssemblyError` | 400 |
| `FileNotFoundError` | 404 |
| `RegenError`（含锁定冲突） | 409 |
| `ConcatError` | 502 |

长任务内部异常不会打断服务，会写进任务的 `error` 字段。

## 6. 验证

```powershell
python scripts\test_p0.py
```

覆盖：健康检查、素材库统计/检索、读取已有工程、后台构建、SSE 回放、
加载已有工程并通过 API 导出。
