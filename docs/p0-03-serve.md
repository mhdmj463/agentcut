# P0-03 `agentcut serve` 与验收

> 完成时间：2026-12-02
> 目标：一条命令启动本地服务，能加载工程并通过 API 导出。

## 1. 命令

```powershell
python -m agentcut serve [--host 127.0.0.1] [--port 8765] [--web-dir web] [--location DIR]
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--host` | `127.0.0.1` | 默认只允许本机访问 |
| `--port` | `8765` | HTTP 端口 |
| `--web-dir` | `<项目>/web` | 前端静态目录，存在则托管 |
| `--location` | `AGENTCUT_LOCATION` 或 `~/agentcut-test` | 新工程父目录 |
| `--log-level` | `info` | uvicorn 日志级别 |

全局参数仍可用：`--concat` 指定 Concat 可执行文件，`--home` 指定素材库目录。

## 2. 启动

```powershell
cd C:\Users\moyu\Documents\Trae-CN\temp_20261126_01
python -m agentcut serve --port 8765
```

输出：

```
AgentCut 服务 http://127.0.0.1:8765  （素材库 ...\.agentcut）
INFO:     Uvicorn running on http://127.0.0.1:8765
```

## 3. 验收路径

### 3.1 服务可用

```powershell
Invoke-WebRequest http://127.0.0.1:8765/api/health -UseBasicParsing
```

返回版本、素材库路径、导出目录、Concat 路径。

### 3.2 加载已有工程

```powershell
Invoke-WebRequest "http://127.0.0.1:8765/api/projects/inspect?folder=C:\Users\moyu\agentcut-test\talk44-e4v7" -UseBasicParsing
```

返回 `project`（画幅/帧率）、`timeline`（轨道与片段）、`media`。

### 3.3 通过 API 导出

```powershell
$body = @{
  folder = "C:\Users\moyu\agentcut-test\e1-demo-105657"
  output = "C:\Users\moyu\agentcut-test\p0-export\out.mp4"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/api/projects/export `
  -ContentType "application/json" -Body $body
```

返回任务快照（`id`、`status=queued`）。随后：

```powershell
# 轮询
Invoke-RestMethod http://127.0.0.1:8765/api/jobs/<id>

# 或直接看 SSE
curl.exe -N http://127.0.0.1:8765/api/jobs/<id>/events
```

导出完成后 `result.output` 指向成片。

### 3.4 后台构建

```powershell
$body = @{
  path = "C:\Users\moyu\Documents\Trae-CN\temp_20261126_01\examples\demo.json"
  name = "p0-api-demo"
  export = $false
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/api/projects/build `
  -ContentType "application/json" -Body $body
```

任务完成后 `result.ok=true`，`result.folder` 是工程目录。

## 4. 实测结果（2026-12-02）

`python scripts\test_p0.py` 全部通过：

| 项目 | 结果 |
|---|---|
| `/api/health` | 200，版本 0.1.0 |
| 素材库 | 6 个素材 / 48 个镜头 / 342.28s |
| 读取 `talk44-e4v7` | 200，29 个片段 |
| 后台构建 `examples/demo.json` | done，IR 校验通过 |
| SSE 回放 | 含 `log` 与 `done` |
| 加载 `e1-demo-105657` 并导出 | done，450 帧 / 8.47s，成片非空 |

实际导出命令（Concat 日志）：`1920x1080 30fps h264_nvenc`，450 帧，8.47 秒。

## 5. 已知限制

- 无鉴权：只监听本机，不要直接暴露到局域网/公网。
- 导出取消不是即时的：Concat 的渲染作业已在跑时会先完成。
- 任务与进度只在内存里，服务重启后历史任务丢失。
- 同名工程仍会触发 Concat `exit 3`；P3 会做自动加后缀，当前请用不同 `name`。
- 前端尚未实现：`web/` 不存在时 `/` 只返回服务信息 JSON，P1 接手。

## 6. 下一步

- P1：`web/` 四视图（素材库 / 脚本 / 时间线 / 导出），直接消费本服务 API。
- P3：工程重名自动加后缀、Concat 能力探测、任务持久化。
