# P3-3 多轨时间线编辑

> 日期：2026-12-09
> 状态：已完成；里程碑见 `docs/p3-00-readiness.md` §8。
> 代码：`web/src/timeline/edit.ts`、`web/src/components/Timeline.tsx`、
> `web/src/views/TimelineView.tsx`、`web/src/components/VideoPlayer.tsx`。
> 测试：`web/tests/edit.test.mjs`、`scripts/test_timeline_edit.py`。

## 1. 目标与范围

在现有 Web 时间线视图上补齐桌面级手动编辑：多轨渲染、缩放/滚动、
播放头、片段选中、拖拽裁剪、拆分、删除、波纹删除、移动与吸附。
编辑只改 IR v2，不直接改 Concat 工程；撤销/重做留到 P3-4，任务与
导出 UI 留到 P3-5。

退出条件：一条 2 分钟工程能完成裁剪、拆分、删除、波纹删除四类编辑，
保存后的 IR 仍能通过 `V2Plan.validate()` 并交给 Concat 构建。

## 2. 编辑模型

编辑逻辑是纯函数，集中在 `web/src/timeline/edit.ts`，输入输出都是
`Plan`，不修改入参，便于测试与后续命令栈复用。

```ts
trimClip(plan, clipId, "start" | "end", targetTl, fps)
splitClip(plan, clipId, atTl, fps)
deleteClip(plan, clipId, ripple)
moveClip(plan, clipId, targetTl)
setClipRange(plan, clipId, srcIn, srcOut, fps)
ensureClipIds(plan)
snapTime(plan, time, { excludeId, playhead, fps, threshold })
snapMove(plan, clipId, rawStart, options)
```

片段时长与 IR v2 一致：

```
duration = (srcOut - srcIn) / speed + Σ freezeFrames.duration
end      = tlIn + duration
```

所有时间结果保留 6 位小数，避免拖动累积浮点误差。

## 3. 操作规则

| 操作 | 行为 |
|---|---|
| 裁剪头部 | 改变 `tlIn` 与 `srcIn`，右边缘不动；下限为前一片段结束点与 `srcIn=0` |
| 裁剪尾部 | 改变 `srcOut`，上限为下一片段起点与素材时长 |
| 拆分 | 播放头必须在片段内部（两端各留 1 帧/0.05s）；第二段继承源素材与轨道，生成唯一 id |
| 删除 | 移除片段，原位置留下空隙 |
| 波纹删除 | 移除片段后，同轨后续片段整体左移该片段时长 |
| 移动 | 片段夹在前后邻居之间，不允许重叠；轨道空间不足时保持不动 |
| 改入出点 | 检查器输入框提交，保持 `tlIn` 不变，受素材与下一片段限制 |
| 锁定片段 | 所有编辑操作直接返回原 plan |
| 冻结帧片段 | P3-3 暂不允许裁剪/拆分，避免源时间与冻结时间错位 |

同轨片段不重叠是硬约束；删除与波纹删除只作用于同一轨道，字幕/音频
轨不会被联动（跨轨联动留到后续）。

## 4. 吸附

- 候选点：时间 0、播放头、所有片段首尾、字幕首尾；
- 阈值：`max(1 帧, 0.1s)`，即 30fps 下为 0.1s；
- 裁剪吸附目标边缘；移动同时尝试首尾两端，取更近的一端；
- 吸附命中时显示青色辅助线；关闭「吸附」后不计算候选点。

## 5. 界面与交互

- 轨道：按 `order` 排序，画面/音频/字幕/特效用不同配色；空轨道显示提示；
- 缩放：8–240 px/s，按钮步进 ×1.4；超出容器时横向滚动；
- 标尺：按缩放自适应刻度，点击或拖动标尺移动播放头；
- 片段：拖动主体平移，拖动左右 8px 手柄裁剪；选中高亮，锁定态降低透明度；
- 工具栏：缩放、重置、吸附开关、拆分、删除、波纹删除；
- 快捷键：`S` 拆分，`Delete` 删除，`Shift+Delete` 波纹删除；
  焦点在输入框时不触发；
- 检查器：入点/出点可直接输入，Enter/失焦提交；
- 脏状态：任何编辑后标题栏显示「● 未保存」，保存 IR 后恢复；
- 预览：代理片随播放头 seek，编辑后标记「预览已过期」，重新生成后消失。

播放头与源片段预览解耦：时间线预览跟随播放头，检查器里的源片段
播放器仍按 `srcIn` 定位。

## 6. 数据流

```
拖拽/快捷键
  → edit.ts 纯函数生成新 Plan
  → TimelineView.applyPlan（置脏、标记预览过期）
  → store.plan
  → 「保存 IR」→ POST /api/timeline/save（服务端 V2Plan.validate）
  → 导出页 / Concat 构建
```

保存失败时服务端返回 400，磁盘 IR 不被覆盖；前端保留内存中的编辑结果。

## 7. 测试

`python scripts/test_timeline_edit.py`：

1. 静态检查：编辑模块、UI 接入、快捷键、播放头/吸附线/拖拽手柄、CSS；
2. Node 单测 `web/tests/edit.test.mjs` 13 项：
   时长/总长、补 id、尾部夹取、尾部缩短、头部裁剪、锁定、
   拆分连续性与 id、边界拆分、删除/波纹删除、移动夹取、
   改入出点、吸附边缘/播放头、平移首尾吸附；
3. `npm run build`：TypeScript 严格模式与 Vite 打包。

浏览器 E2E（sidecar + `web/dist`）：加载 `examples/script/talk44_plan.json`
（10 段 / 52.3s），选中第 2 段、点标尺移动播放头、点「拆分 S」，
状态栏从「10 段」变为「11 段」，提示「已在播放头拆分」。

全量 Python 回归（P0/P1/P2、模仿评测、IR v2、执行器、E3/E4、桌面壳、
项目文件、时间线编辑）全部通过。

## 8. 已知限制

- 撤销/重做未接入，编辑不可回退（P3-4）；
- 冻结帧片段不支持裁剪/拆分；
- 波纹删除只联动同轨，不联动字幕/音频；
- 不支持从素材库拖入轨道、转场/特效、关键帧曲线；
- 预览需要手动生成代理片，编辑后不会自动重建。

## 9. 下一步

P3-4 撤销/重做：把 `edit.ts` 的纯函数包成命令对象，实现 `apply/invert`、
100 步栈、选区与播放头恢复；快捷键 `Ctrl+Z` / `Ctrl+Shift+Z`。
