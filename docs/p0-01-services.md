# P0-01 服务层下沉（agentcut/services/）

> 完成时间：2026-12-02
> 目标：把 CLI 里的编排逻辑抽到服务层，让 CLI 与 HTTP 共用同一条代码路径。

## 1. 为什么要下沉

P0 之前所有编排都写在 `agentcut/cli.py` 的 `cmd_*` 函数里。HTTP 若直接 import CLI：

- 业务逻辑和 `print` 绑死，接口拿不到结构化结果；
- 修一处 bug 要改两遍，CLI 与 HTTP 行为容易漂移。

现在的边界：

```
CLI（参数 + 打印） ─┐
                    ├─→ agentcut/services/ ─→ 现有能力模块
HTTP（校验 + 任务） ─┘        （library / cut / executor / rank ...）
```

服务层只做**编排与序列化**，不重复实现底层算法。

## 2. 目录与职责

| 文件 | 职责 | 主要入口 |
|---|---|---|
| `services/config.py` | 默认二进制/素材库/导出目录的统一配置 | `Settings`、`emit()` |
| `services/library.py` | 探测、索引、检索、镜头卡 | `doctor/probe/stats/index/search_hits/cards` |
| `services/timeline.py` | IR 构建、工程读取、导出、diff、锁定、局部重生成 | `build/inspect/export/diff/lock/regen` |
| `services/cut.py` | 口播粗剪分析与执行 | `analyze/analysis_dict/run` |
| `services/script.py` | 脚本解析、检索意图、重排、装配 | `parse_script/build_query/rank_plan/assemble` |
| `services/jobs.py` | 后台任务、进度事件、取消 | `Job`、`JobManager`、`job_log` |

## 3. 统一约定

1. **返回值可 JSON 序列化**：字段统一 camelCase，HTTP 直接返回，CLI 直接打印。
2. **日志是回调**：服务函数接收 `log`，CLI 传 `print`，HTTP 任务传 `job_log(job)`。
   带进度的日志用 `emit(log, msg, progress=0.4)`，普通 `print` 会自动忽略进度。
3. **错误不吞**：`PlanError`、`ConcatError`、`AssemblyError`、`RegenError`、
   `CutAborted`、`NoSpeechError` 继续向上抛；HTTP 层统一映射成状态码。
4. **路径三件套**：`concat_bin`、`home`、`location` 全部来自 `Settings`，
   环境变量 `CONCAT_BIN` / `AGENTCUT_HOME` / `AGENTCUT_LOCATION` 仍生效。

## 4. CLI 迁移对照

| 命令 | 现在调用 |
|---|---|
| `doctor` / `probe` / `library` / `index` / `search` / `cards` | `services.library` |
| `build` / `inspect` / `diff` / `lock` / `regen` | `services.timeline` |
| `script` / `query` / `rank` / `assemble` | `services.script` |
| `segment` / `cutlist` / `cut` | `services.cut` |
| `serve` | `services` + `server.app` |

CLI 原有参数、退出码与可读输出保持不变；只是不再自己拼装业务流程。

## 5. 验证

```powershell
python -m agentcut doctor
python -m agentcut library
python -m agentcut script examples\script\demo_script.txt
python -m agentcut query examples\script\script_units.json --max-candidates 3
python scripts\test_e4.py
```

实测：`doctor` 46 个工具、`library` 6 个素材 / 48 个镜头、E4 全量回归通过。

## 6. 设计取舍

- **没做依赖注入容器**：`Settings` 是普通 dataclass，显式传参即可；当前规模用不上。
- **没把 print 全部换成日志框架**：日志回调足够 CLI/HTTP 两种消费方，避免引入配置面。
- **没拆更细的服务**：`timeline` 仍包含 diff/lock/regen，因为它们共享 IR 文档模型，
  拆开只会增加来回转换。
