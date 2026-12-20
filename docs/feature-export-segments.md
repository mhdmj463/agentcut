# 导出分段与断点续传

> 2026-12-20 ｜ 对应 `scripts/test_export_segments.py`

## 1. 为什么做

Concat 一次只导出整条时间线：几十分钟的工程一旦在中途失败（磁盘、编码器、
进程被杀），只能从头再来；也没有「这一段已经渲完」的凭据。本批把导出拆成
可缓存、可续跑的段，最后无损拼接。

## 2. 行为约定

| 参数 | 默认 | 含义 |
|---|---|---|
| `segmentSec` | `null` | `null`=自动：总时长 >10 分钟按 5 分钟一段；`0`=不分段；`>0`=指定段长 |
| `resume` | `true` | 复用上次未完成的分段产物；`false` 会清空缓存重来 |
| `keepParts` | `false` | 成功后保留分段缓存（默认清掉，避免占磁盘） |
| `workers` | `1` | 并行渲染的段数，每个 worker 独立 Concat 进程；1=串行 |

导出返回里带 `segments`（总段数）、`resumed`（命中缓存段数）与 `workers`。

## 3. 实现要点

模块 `agentcut/export_segments.py`：

1. **切段计划** `plan_segments(plan, limit)`
   - 切点优先落在镜头边界（`clip.tl_in/tl_out`）；
   - 切点若落在标题/字幕内部，往后推到该元素结束，避免一句话被切成两半；
   - 总时长守恒，单段不超过 limit（被标题推后时允许略超）。
2. **IR 切片** `slice_plan(plan, seg)`
   - 跨切点的片段按 `speed` 换算源入出点，时间轴平移到 0；
   - 标题/字幕按时段裁剪，fade/transition 在切边界处清零；
   - media/tracks 只保留被引用项，切片后重新 `validate()`。
3. **断点缓存** `PartCache`
   - 目录 `<工程>/.export-cache/<key>/`，key = sha256(IR + 切段方案 + 编码参数)
     前 16 位；IR 或输出设置一变就换新缓存，不会拿旧段拼新片；
   - manifest 记录每段 `status/size/sha256/start/end`，`is_done` 以文件存在
     且大小一致为准（避免每次续跑重算 GB 级哈希）；
   - 失败写 `failed` 并抛错，缓存保留；成功后整目录删除。
4. **无损拼接** `concat_parts`
   - PyAV 打开 `concat` 解复用器 + `add_stream(template=...)` 流拷贝，
     不二次编码；单段时直接复制文件。

5. **并行渲染**（`workers>1`）
   - 每个 worker 用 `settings.adapter()` 起独立 Concat 进程，段之间无共享
     工程目录，互不干扰；
   - 进度按「各段最新段内进度之和 / 总段数」折算，并在同一把锁里更新与
     发送，保证多线程下进度不倒退；
   - manifest 写入用可重入锁串行化，避免并发覆盖；
   - 任一段失败会取消其余任务并保留缓存，重跑只补失败段。

   实测 Concat 0.2.12 支持多实例并发（E2E 用 `workers=2` 通过），但并发
   会成倍占用 CPU/内存，默认仍为 1；机器吃紧时不要开高。

## 4. 可信 IR 从哪来

分段必须拿到真实时间线，`_export_plan` 的取值顺序：

1. `project.ir.json` 比 `concat.json` 新 → 直接用（`executor.build` 现在会
   在工程目录写这份 IR）；
2. 否则用 `concat.json` 现场换算（`plan_from_concat`，只映射视频/音频片段）；
3. 出现文本/字幕片段、IR 里的关键帧/转场/变速曲线/冻结帧/overrides 时
   **不分段**，整段导出——这些特性一改就牵动整段语义，宁可慢也不要切错。

## 5. 使用方式

前端导出页：勾选「大工程分段导出（>10 分钟自动分 5 分钟一段，失败可续）」，
默认开启；「并行段数」可选 1/2/3（关闭分段时该项禁用）。

HTTP：

```jsonc
POST /api/projects/export
{ "folder": "...", "segmentSec": 300, "resume": true, "workers": 2 }
```

## 6. 已知局限

- 段与段之间是硬切，不做跨段的转场/音频过渡补偿；
- 只有同一套编码参数才能流拷贝拼接，改画幅/帧率会触发新缓存与新拼接；
- 失败重试依赖工程目录可写：缓存被删就只能从头渲。

## 7. 回归覆盖

`python scripts/test_export_segments.py`：切段守恒与边界、标题避让、切片
源入出点（含变速）、保守回退、缓存命中/失效/清理、PyAV 真实拼接、并行
调度（并发峰值、进度不倒退、全命中不起新进程）。
设 `AGENTCUT_E2E=1` 会额外跑真实 Concat 全链路（2 段切分 → 拼成 4 秒成片 →
重跑命中全部缓存 → `workers=2` 并行再跑一遍），已验证通过。
