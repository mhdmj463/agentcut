# P1-02 前端应用骨架（web/）

> 完成时间：2026-12-02
> 目标：React + TypeScript 单页应用，四视图共享状态与长任务进度。

## 1. 技术栈

- Vite 8 + React 19 + TypeScript 5.9
- 不用 UI 组件库：自定义深色编辑器主题，减少依赖与包体
- 构建产物 `web/dist/` 由 FastAPI 静态托管；开发时 Vite 代理 `/api` 到 `127.0.0.1:8765`

## 2. 目录

```
web/
├─ index.html
├─ vite.config.ts        # dev 代理 /api
├─ src/
│  ├─ main.tsx           # AppProvider + App
│  ├─ App.tsx            # 四视图切换 + 健康检查
│  ├─ store.tsx          # 跨视图共享：脚本、query、IR、diff
│  ├─ api.ts             # 全部 HTTP 接口与 URL 拼接
│  ├─ types.ts           # IR / 候选 / 任务 / 工程类型
│  ├─ styles.css         # 设计令牌与全部样式
│  ├─ hooks/useJob.ts    # SSE 订阅、日志、进度、取消
│  ├─ components/        # Layout / JobPanel / Timeline / DiffList 等
│  └─ views/             # Library / Script / Timeline / Export
```

## 3. 状态设计

`store.tsx` 只放跨视图数据：

- `scriptText` / `scriptDoc`
- `queryPlan`
- `rankReport`
- `plan` / `basePlan`（diff 基线）
- `diffReport`
- `planPath`
- 当前视图与 toast

图片、任务日志、候选缓存等留在各视图内部，避免全局状态膨胀。

## 4. 长任务

`useJob` 封装 EventSource：

- 连接 `/api/jobs/{id}/events`，先回放历史事件；
- 处理 `snapshot` / `log` / `progress` / `done` / `error` / `cancelled`；
- 日志最多保留 250 行；
- 组件卸载自动关闭连接；
- `cancel()` 调 `/api/jobs/{id}/cancel`。

索引、装配、代理片、构建、导出都走同一套 `JobPanel`。

## 5. 运行

生产模式（推荐）：

```powershell
cd web
npm install
npm run build
cd ..
python -m agentcut serve --port 8765
# 打开 http://127.0.0.1:8765
```

开发模式：

```powershell
python -m agentcut serve --port 8765
cd web
npm run dev        # http://127.0.0.1:5173，/api 代理到 8765
```

## 6. 设计要点

- 侧边栏四视图固定入口，顶部只放当前视图标题与状态；
- 所有面板统一 `panel / pill / btn / kv` 语义，视图之间不各写一套；
- 时间线片段块按轨道着色，锁定态用红色描边，选中态用琥珀色 outline；
- 窄屏（<1180px）自动改为单列，检查器从右侧移到下方。
