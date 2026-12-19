# P3-4 撤销/重做

> 日期：2026-12-09
> 状态：已完成；里程碑见 `docs/p3-00-readiness.md` §8。
> 代码：`web/src/timeline/history.ts`、`web/src/components/Timeline.tsx`、
> `web/src/views/TimelineView.tsx`。
> 测试：`web/tests/history.test.mjs`、`scripts/test_timeline_history.py`。

## 1. 目标与范围

给 P3-3 的编辑操作加撤销/重做：命令栈、快捷键、按钮、选区与播放头
恢复。撤销/重做只作用于时间线 IR，不触发项目自动保存或 Concat 构建。

退出条件：连续 20 步撤销/重做后 IR 与选区/播放头一致；打开新项目
清空历史；撤销后再编辑清空重做栈。

## 2. 命令模型

采用「快照式命令」：每条命令保存命令前后的 IR 与编辑器状态，
`apply` 换成 `after`，`invert` 换成 `before`。这样复用 P3-3 的纯函数，
不需要为每种操作单独写逆操作，也能覆盖替换素材、锁定、合并改动等
非几何编辑。

```ts
interface EditorSelection {
  selectedId: string | null;
  playhead: number;
}

interface EditCommand {
  id: string;
  label: string;        // 撤销提示用，如「拆分片段」
  before: Plan;
  after: Plan;
  beforeState: EditorSelection;
  afterState: EditorSelection;
}

interface HistoryState {
  past: EditCommand[];
  future: EditCommand[];
  limit: number;        // 默认 100
}
```

核心函数（纯函数，Node 可直接测试）：

```ts
emptyHistory(limit = 100)
makeCommand(label, before, after, beforeState, afterState)
pushCommand(history, command)
undoCommand(history) -> { history, command } | null
redoCommand(history) -> { history, command } | null
canUndo(history) / canRedo(history)
```

## 3. 栈规则

| 规则 | 实现 |
|---|---|
| 上限 | 100 步，超出淘汰最旧命令 |
| 新编辑 | 压入 `past` 并清空 `future` |
| 撤销 | `past` 末条移到 `future` 头部，应用 `before` |
| 重做 | `future` 首条移回 `past` 末尾，应用 `after` |
| 打开项目 | 清空历史（`applyHistory(emptyHistory())`） |
| 保存 | 不清空；保存后仍可撤销 |
| 撤销/重做后 | 标记「● 未保存」与「预览已过期」 |
| 自动保存 | 本阶段未接入；P3-6 接入时命令与快照解耦 |

## 4. 手势合并

拖动裁剪/移动时，`pointermove` 只做实时预览（不压栈）；`pointerup`
时把「手势开始 IR → 最后一次预览 IR」合并为一条命令：

```
pointerdown  记录 base（ensureClipIds 后的 plan）与 preview=base
pointermove  preview = 最新编辑结果，onChange 实时刷新 UI
pointerup    preview !== base 时 onCommit(base, preview, "trim"|"move")
```

拖回原位时 `preview` 回到 `base`，不会产生空命令。一次拖动无论移动
多少像素都只占一步撤销。

## 5. 覆盖的操作

| 操作 | 命令标签 |
|---|---|
| 拖动裁剪 | 裁剪片段 |
| 拖动片段 | 移动片段 |
| 拆分 | 拆分片段 |
| 删除 | 删除片段 |
| 波纹删除 | 波纹删除 |
| 检查器改入出点 | 修改入出点 |
| 候选替换 | 替换素材 |
| 重生成 | 重生成片段 |
| 锁定/解锁 | 锁定片段 / 解锁片段 |
| diff 合并 | 合并改动 |

未入栈：播放头移动、缩放、吸附开关、选中、生成预览、保存。

## 6. 快捷键与按钮

- `Ctrl/Cmd+Z`：撤销；`Ctrl/Cmd+Shift+Z` 或 `Ctrl+Y`：重做；
- 焦点在输入框/下拉框时不拦截快捷键；
- 工具栏显示「N 步」与「↶ 撤销 / ↷ 重做」，无历史时按钮禁用；
- 撤销/重做后 toast 提示命令标签，便于确认操作对象。

## 7. 选区与播放头恢复

命令同时保存 `beforeState` 与 `afterState`：

- 删除：撤销回到被删片段；重做后选到同轨相邻片段；
- 拆分：撤销/重做都停在拆分点；
- 拖动：撤销回到手势开始时的选区与播放头；
- 替换/锁定：选区保持不变。

若恢复的 id 已不存在（例如项目被外部修改），自动选中第一个片段。

## 8. 与自动保存的关系

- 撤销/重做只改内存 IR，不写 `snapshots/`；
- P3-6 的 2s 防抖自动保存会在撤销后按正常节奏落盘；
- 命令栈不持久化，关闭项目即丢失，符合「默认只存会话内」的设计。

## 9. 测试

`python scripts/test_timeline_history.py`：

1. 静态检查：命令栈导出、100 上限、快捷键、按钮、打开清空、拖拽合并；
2. Node 单测 5 项：
   空栈、撤销/重做快照与选区、撤销后编辑清空重做、3 步上限淘汰、
   连续 20 步撤销与重做；
3. `npm run build`（TypeScript 严格模式 + Vite）。

浏览器 E2E（sidecar + `web/dist`）：加载 `talk44_plan.json`，拆分 10→11 段，
点「↶ 撤销」回到 10 段、「0 步」，点「↷ 重做」回到 11 段、「1 步」，
提示分别为「已撤销：拆分片段」「已重做：拆分片段」。

全量 Python 回归（P0/P1/P2、模仿评测、IR v2、执行器、E3/E4、桌面壳、
项目文件、时间线编辑、撤销重做）全部通过。

## 10. 已知限制

- 快照式命令会持有整份 IR，长工程大量编辑时内存高于增量命令；100 步
  上限可控制规模；
- 撤销后即使回到保存时的内容，「未保存」标记仍为真（未做保存点比对）；
- 命令栈只在当前时间线视图内，切换视图不丢失，但关闭/重载页面丢失；
- 自动保存、崩溃恢复与命令栈的联动留到 P3-6。

## 11. 下一步

P3-5 任务与导出：任务中心接 `/api/jobs` SSE、模型管理占位、导出前检查
与质量门提示，目标全程不碰 CLI 导出 MP4。
