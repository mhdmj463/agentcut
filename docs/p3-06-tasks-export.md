# P3-5 任务中心与导出

> 日期：2026-12-09
> 状态：已完成；里程碑见 `docs/p3-00-readiness.md` §8。
> 代码：`web/src/views/TasksView.tsx`、`web/src/views/ModelsView.tsx`、
> `web/src/views/ExportView.tsx`、`agentcut/services/timeline.py`、
> `agentcut/executor.py`、`agentcut/server/app.py`。
> 测试：`scripts/test_p3_export.py`。

## 1. 目标与范围

把后台任务与导出收进桌面 UI：任务中心查看进度/日志/取消，模型管理
展示本机组件状态，导出前做检查并在同名工程时自动加后缀。目标是
不打开终端也能完成「检查 → 构建 → 导出」。

P3-5 不做：模型下载/替换、失败任务一键重试、任务持久化、导出后自动
上传或云同步。

## 2. 任务中心

页面：`任务中心`（导航 `JOB`）。

- 数据源：`GET /api/jobs`，每 2.5 秒轮询；任务由 `JobManager` 维护；
- 筛选：全部 / 运行中 / 失败 / 已完成，显示数量；
- 行内信息：类型、状态、消息、进度条、开始时间；
- 操作：运行中可取消（`POST /api/jobs/{id}/cancel`）；「日志」选中任务；
- 详情：复用 `useJob` 订阅 `/api/jobs/{id}/events`，SSE 会回放历史日志
  与终态事件，所以已完成任务也能看到完整日志和结果；
- 结果：任务产出 `output` 时在详情下方用 `VideoPlayer` 播放成片。

## 3. 模型管理

页面：`模型管理`（导航 `MOD`），只读占位。

| 行 | 数据源 | 说明 |
|---|---|---|
| Concat | `/api/doctor` | 版本 API、工具数、二进制路径；AGPL 提示 |
| 素材库 | `/api/library/stats` | 素材数、镜头数、SQLite 路径 |
| ASR | 静态 | faster-whisper base，按需加载 |
| 文本向量 | `/api/library/stats` | BGE-small-zh，随索引生成 |
| 视觉向量 | `/api/library/visual` | 已建镜头/总镜头、模型名 |
| 音乐库 | 静态 | 未配置，一键出片时指定目录 |

四路请求用 `Promise.allSettled`，单个失败不影响其它行；下载、替换、
重建索引按钮留到 P5。

## 4. 导出前检查

新端点：`POST /api/projects/preflight`，服务层
`timeline_service.preflight(settings, plan, location, name)`。

检查项：

| id | 检查 | error 条件 |
|---|---|---|
| `ir` | IR 校验、画幅/帧率/时长 | 解析或校验失败 |
| `clips` | 片段完整性 | 时间线没有片段 |
| `media` | 素材可用 | 任一素材路径不存在 |
| `name` | 工程名 | 同名时自动 `-2`、`-3`，降级为 warn |
| `quality` | 质量提示 | 仅 info：手动导出只做回读校验 |

返回 `ok`、`checks`、`folder`、`output`、`projectName`、`renamed`、
`missingMedia`、时长/画幅/片段数。

导出页行为：

- 当前 IR 变化后 500ms 自动检查，也可点「重新检查」；
- 检查项按 ok/warn/error/info 着色；
- `media` 为 error 时禁用「构建并导出」，提示先补齐素材；
- 构建使用 preflight 解析后的 `projectName`，与检查结果一致。

## 5. 同名工程自动加后缀

`agentcut/executor.py` 新增：

```python
unique_project_name(location, name) -> str
```

- 清理 `<>:"/\|?*` 与控制字符，空名回退 `agentcut-project`；
- 目标目录已存在时依次尝试 `-2`、`-3`；
- `build()` 建工程前统一使用该函数，避免 Concat `project_create`
  因同名失败；
- preflight 与实际构建共用同一逻辑，检查结果就是最终工程名。

## 6. IR v2 加载修正

`timeline_service._load_plan` 现在按 `irVersion` 选择校验器：

- 2.x → `V2Plan.from_dict(...).validate()`，允许空工程（P3-2 项目包
  可以新建空时间线）；
- 1.x → 原 `Plan` 校验。

这修复了「空 v2 工程 preflight/构建报 media 不能为空」的问题，也让
v2 的轨道类型、透明度等约束在服务层生效。

## 7. API 与前端

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/projects/preflight` | 导出前检查 |
| GET | `/api/jobs` | 任务列表（已有） |
| GET | `/api/jobs/{id}/events` | SSE 日志/结果回放（已有） |
| POST | `/api/jobs/{id}/cancel` | 取消任务（已有） |
| GET | `/api/doctor` | Concat 状态（已有） |
| GET | `/api/library/stats` | 素材库统计（已有） |
| GET | `/api/library/visual` | 视觉索引（已有） |

`web/src/api.ts` 新增 `preflight`、`doctor`、`visualStats`；
`ViewKey` 增加 `tasks`、`models`，导航变为六项（P3-6 再按线框收敛）。

## 8. 测试

`python scripts/test_p3_export.py`：

1. 服务层：5 个检查项、通过/缺失素材/空时间线、同名 `-2`、非法字符；
2. HTTP：无 token 401、preflight 200、缺失素材 `ok=false`；
3. 前端：任务中心/模型管理/导航/preflight 接入静态检查；
4. `npm run build`。

浏览器 E2E：

- 任务中心显示 `library.index` 任务行与四个筛选芯片；
- 模型管理 Concat `API 0.2 · 46 个工具`、素材库 `6 个素材 · 48 个镜头`；
- 加载 `talk44_plan.json` 后导出页「导出前检查」显示「通过」，
  含 `IR 校验` 与 `素材可用 3 个素材均在本地`。

全量 Python 回归（P0/P1/P2、模仿评测、IR v2、E3/E4、桌面壳、项目文件、
时间线编辑、撤销重做、P3-5）全部通过。

## 9. 已知限制

- 任务只在 `JobManager` 内存中，sidecar 重启后列表清空；
- 失败任务没有一键重试（缺少原始参数快照）；
- 模型管理只读，下载/替换/重建索引在 P5；
- 手动导出只提示质量门，不运行模仿评测；
- 导航暂为六项，P3-6 按「项目主页/编辑器/任务中心/模型管理」收敛。

## 10. 下一步

P3-6 恢复与验收：自动保存（2s 防抖/失焦/30s）、崩溃恢复对话框、
2 分钟工程不碰 CLI 的 E2E、安全清单与 P3 验收。
