import type { ReactNode } from "react";
import { useApp } from "../store";
import type { ViewKey } from "../store";

const NAV: { key: ViewKey; label: string; code: string; hint: string }[] = [
  { key: "home", label: "项目主页", code: "HOME", hint: "新建/打开/最近项目" },
  { key: "auto", label: "AI 出片", code: "AI", hint: "口播视频/脚本/参考片" },
  { key: "editor", label: "编辑器", code: "EDIT", hint: "素材/脚本/时间线/导出" },
  { key: "tasks", label: "任务中心", code: "JOB", hint: "进度/日志/取消" },
  { key: "models", label: "模型管理", code: "MOD", hint: "本机组件状态" },
];

const TITLES: Record<ViewKey, { title: string; sub: string }> = {
  home: { title: "项目主页", sub: "新建、打开或继续最近的项目" },
  auto: { title: "AI 出片", sub: "口播粗剪 / 按稿拼片 / 参考片拆解" },
  editor: { title: "编辑器", sub: "素材 → 脚本 → 时间线 → 导出" },
  tasks: { title: "任务中心", sub: "后台任务进度、日志与取消" },
  models: { title: "模型管理", sub: "本机模型、素材库与 Concat 状态" },
};

export function Layout({
  children,
  health,
}: {
  children: ReactNode;
  health: { version: string; home: string; concat: string } | null;
}) {
  const { view, setView, toast } = useApp();
  const meta = TITLES[view];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">AC</div>
          <div>
            <div className="brand-name">AgentCut</div>
            <div className="brand-sub">本地 AI 剪辑</div>
          </div>
        </div>

        <nav className="nav">
          {NAV.map((item) => (
            <button
              key={item.key}
              className={`nav-item ${view === item.key ? "active" : ""}`}
              onClick={() => setView(item.key)}
            >
              <span className="nav-code">{item.code}</span>
              <span className="nav-text">
                <span>{item.label}</span>
                <small>{item.hint}</small>
              </span>
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="dot-row">
            <span className={`dot ${health ? "ok" : "bad"}`} />
            <span>{health ? `服务 ${health.version}` : "服务未连接"}</span>
          </div>
          {health && <div className="path" title={health.home}>{health.home}</div>}
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <h1>{meta.title}</h1>
            <p>{meta.sub}</p>
          </div>
          <div className="top-actions">
            <span className="pill muted">CLI 同一内核</span>
            <span className="pill">P4-1</span>
          </div>
        </header>
        <section className="content">{children}</section>
      </main>

      {toast && <div className={`toast ${toast.tone}`}>{toast.message}</div>}
    </div>
  );
}
