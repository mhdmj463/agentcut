# P1-01 前端支撑接口（预览 / 编辑 / 代理片）

> 完成时间：2026-12-02
> 目标：让 Web 端能读素材、看预览、改时间线、逐条合并 diff。

## 1. 新增能力

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/media/stream?path=` | 视频预览，支持 HTTP Range |
| GET | `/api/library/keyframe?path=` | 关键帧图片 |
| GET | `/api/projects` | 导出目录下的 Concat 工程列表 |
| POST | `/api/projects/proxy` | 低码率代理片（长任务） |
| POST | `/api/timeline/load` | 读取并校验 IR |
| POST | `/api/timeline/save` | 保存 IR |
| POST | `/api/timeline/merge-diff` | 按逐条决策合并两份 IR |

`/api/projects/regen` 增加 `shotId`：人工指定候选替换，不再只能自动选。

## 2. 安全边界

`/api/media/stream` 不接受任意本地路径，只允许：

- 素材库 home 内的文件；
- 导出目录（`settings.location`）内的工程产物；
- 素材库 `media` 表已登记的源文件。

其他路径返回 403。关键帧只允许素材库 home 内，防止把服务变成文件读取器。

## 3. 低码率代理片

`timeline.proxy()` 的流程：

1. 读取 IR，按目标宽度等比缩放画幅，帧率默认 15fps；
2. 用同一份 IR 交给 Concat 构建并导出，`crf=30`；
3. 产物落在导出目录的 `*-proxy-时间戳/out.mp4`；
4. 前端通过 `/api/media/stream` 播放。

代理片只用于时间线显示；正式导出仍用原 IR 与原分辨率。

## 4. diff 逐条接受/拒绝

`diff.merge_choices(base, next, reject_ids)`：

- 默认全部接受，即直接采用 `next`；
- `add` 被拒 → 不加入该片段；
- `remove` 被拒 → 恢复旧片段；
- `replace` / `trim` / `speed` 被拒 → 旧片段内容填回新槽位；
- 合并后按单元顺序重排时间码，并按单元区间平移字幕与标题；
- 返回的 IR 会过一遍 `Plan.validate()`。

当前限制：只支持单视频轨；重排会消除片段间空隙，适合脚本装配产生的连续时间线。

## 5. 验证

```powershell
python scripts\test_p1_api.py
```

覆盖：工程列表、IR 读取、指定候选替换、diff 合并、IR 保存/重载、320p 代理片、媒体 Range、未登记文件被拒。

实测代理片：`320x180 @ 12fps`，180 帧，3.4 秒导出完成。
