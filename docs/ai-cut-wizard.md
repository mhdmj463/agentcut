# AI 出片向导

**问题**：0.1.0 的 AI 能力大多只存在于命令行（`cut` / `reference` / `imitate` /
`map` / `auto`），界面只露出「脚本 → 装配 → 时间线 → 导出」这一小段。用户第一次
打开只看到四个按模块切分的标签，不知道「AI 剪辑」在哪里。

**做法**：新增独立页面「AI 出片」，按「你手上有什么」分三条入口，把已有的
流水线真正接到按钮上；接不上的就写明没有，不放假按钮。

## 三条入口

| 入口 | 界面行为 | 后端 |
|---|---|---|
| 我有口播视频 | 选视频 → 先分析（给建议删除区间与置信度）→ 确认后生成初剪 → 直接进时间线 | `POST /api/cut/analyze`、`POST /api/cut/run` |
| 我有口播稿 | 跳到编辑器「脚本」页，那里是完整的解析 → 检索 → 装配流程 | `/api/script/parse`、`/api/script/query`、`/api/script/assemble` |
| 我有参考片 | **暂未接入界面**，页面直接给出 `reference` / `imitate` / `map` / `auto` 命令 | 暂无 |

口播视频这条路的两步设计是有意的：

1. `cut.analyze` 只读不写，先告诉你「原片 12:30、有效语音 9:40、可删 2:50（22%）、
   预计成片 9:40」，并列出前 12 条建议删除区间（时间码、类型、理由、置信度）；
2. `cut.run` 才真正建工程并导出。删除比例超过 40% 时会拒绝执行，需要勾选
   「我确认继续」（对应 `force`）。

## 实现位置

- 页面：`web/src/views/AutoView.tsx`
- 导航与路由：`web/src/components/Layout.tsx`、`web/src/App.tsx`、`web/src/store.tsx`
  （`ViewKey` 增加 `auto`，并记住上次选的入口 `autoMode`）
- 主页入口：`web/src/views/HomeView.tsx` 顶部三张卡片
- 接口封装：`web/src/api.ts` 的 `cutAnalyze` / `cutRun`
- 原生文件选择：`desktop/electron/main.mjs` 的 `projectDialog` 增加 `mediaFile`
  模式（`openFile` + 视频过滤器），`web/src/desktop.ts` 同步类型

## 边界

- 口播流量依赖本机 ASR 模型，首次使用仍需先下载模型（与 CLI 一致）；
- 参考片路线需要先把 `reference/imitate/map/auto` 拆成可中断的后台任务并暴露
  进度，工作量比前两条大，当前只保证命令行可用；
- 不做生成式画面、不上传素材，这一点不因入口变化而改变。

## 验证

- `npm run build`（`tsc -b` + vite）通过；
- `scripts/test_p4_home.py` 增加「导航含 AI 出片」「出片向导三条入口」两项静态检查；
- 端点契约：用 TestClient 对 `/api/cut/analyze`、`/api/cut/run` 提交 camelCase
  请求体，返回 `kind` 分别为 `cut.analyze` / `cut.run`（不触发真实转写）。
