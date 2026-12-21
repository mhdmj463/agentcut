/**
 * P4-1 项目主页。
 *
 * 新建 / 打开 / 导入 Concat 工程三个入口优先走原生目录对话框；
 * 最近项目卡片显示分辨率、时长与恢复状态，可打开、定位或移除。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useFolderPicker, useTextPrompt } from "../components/Prompts";
import { EmptyState } from "../components/ui";
import { desktop } from "../desktop";
import { useApp } from "../store";
import type { RecentProject } from "../types";

interface RecentCard extends RecentProject {
  needsRecovery?: boolean;
}

function formatWhen(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function HomeView() {
  const { setPendingProject, setEditorTab, setView, setAutoMode, notify } = useApp();
  const [items, setItems] = useState<RecentCard[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const folder = useFolderPicker();
  const text = useTextPrompt();

  const enterEditor = useCallback(
    (result: Awaited<ReturnType<typeof api.projectOpen>>) => {
      setPendingProject(result);
      setEditorTab("timeline");
      setView("editor");
    },
    [setEditorTab, setPendingProject, setView],
  );

  const refresh = useCallback(async () => {
    try {
      const data = await api.projectRecent(14);
      setItems(data.items);
      const targets = data.items.slice(0, 8).filter((item) => !item.missing);
      const statuses = await Promise.allSettled(
        targets.map((item) => api.projectStatus(item.package)),
      );
      setItems((prev) =>
        prev.map((item) => {
          const index = targets.findIndex((t) => t.package === item.package);
          const status = index >= 0 ? statuses[index] : null;
          if (!status || status.status !== "fulfilled") return item;
          return { ...item, needsRecovery: status.value.needsRecovery };
        }),
      );
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const openPath = useCallback(
    async (pkg: string) => {
      setBusy("open");
      setError(null);
      try {
        enterEditor(await api.projectOpen(pkg));
      } catch (e) {
        setError(String(e));
        notify("打开项目失败", "error");
      } finally {
        setBusy(null);
      }
    },
    [enterEditor, notify],
  );

  const pickAndOpen = useCallback(async () => {
    const pkg = await folder.pick("open", "打开 AgentCut 项目");
    if (pkg) await openPath(pkg);
  }, [folder.pick, openPath]);

  const newProject = useCallback(async () => {
    setError(null);
    const parent = await folder.pick("newParent", "选择项目存放位置");
    if (!parent) return;
    const name = await text.ask("新建项目", "未命名项目", `将创建在 ${parent}`);
    if (!name) return;
    setBusy("new");
    try {
      enterEditor(await api.projectNew({ parent, name }));
    } catch (e) {
      setError(String(e));
      notify("新建项目失败", "error");
    } finally {
      setBusy(null);
    }
  }, [enterEditor, folder.pick, notify, text.ask]);

  const importProject = useCallback(async () => {
    setError(null);
    const source = await folder.pick("importSource", "选择 Concat 工程目录");
    if (!source) return;
    const fallback =
      source.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "导入项目";
    const name = await text.ask(
      "导入项目名称",
      fallback,
      "读取 project.ir.json，转换为 .agentcut 项目（不复制素材）",
    );
    if (!name) return;
    setBusy("import");
    try {
      const result = await api.projectImport({ source, name });
      enterEditor(result);
    } catch (e) {
      setError(String(e));
      notify("导入失败", "error");
    } finally {
      setBusy(null);
    }
  }, [enterEditor, folder.pick, notify, text.ask]);

  const removeRecent = async (pkg: string) => {
    try {
      await api.projectRecentRemove(pkg);
      await refresh();
      notify("已从最近项目移除", "info");
    } catch (e) {
      setError(String(e));
    }
  };

  const actionsRef = useRef<Record<string, () => void>>({});
  actionsRef.current = {
    new: () => void newProject(),
    open: () => void pickAndOpen(),
    import: () => void importProject(),
  };

  useEffect(() => {
    const handler = (event: Event) => {
      const action = (event as CustomEvent<string>).detail;
      actionsRef.current[action]?.();
    };
    window.addEventListener("agentcut:home", handler);
    return () => window.removeEventListener("agentcut:home", handler);
  }, []);

  return (
    <div className="view home-view">
      <section className="home-hero">
        <div className="home-hero-text">
          <span className="home-eyebrow">LOCAL-FIRST AI EDITOR</span>
          <h2>从素材到成片，全程在本机完成</h2>
          <p>
            本地素材优先：不复制参考画面、不做生成式视频、不上传云端。
            新建一个项目，或继续最近的工作。
          </p>
        </div>
        <div className="home-actions">
          <button
            className="btn primary"
            onClick={() => void newProject()}
            disabled={busy !== null}
          >
            新建项目
          </button>
          <button
            className="btn ghost"
            onClick={() => void pickAndOpen()}
            disabled={busy !== null}
          >
            打开项目…
          </button>
          <button
            className="btn ghost"
            onClick={() => void importProject()}
            disabled={busy !== null}
          >
            导入 Concat 工程…
          </button>
        </div>
      </section>

      {error && <pre className="error-box">{error}</pre>}

      {/* 新手多半不是从「新建项目」开始的，而是手上有素材/稿子/参考片。 */}
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>AI 出片</h2>
            <p>选一条最接近你现在情况的入口，流水线会给出可继续精修的时间线</p>
          </div>
        </div>
        <div className="project-grid">
          {[
            { mode: "voice" as const, title: "我有口播视频", desc: "转写 → 删口误与停顿 → 字幕 → 初剪" },
            { mode: "script" as const, title: "我有口播稿", desc: "按稿子从素材库里挑画面拼片" },
            { mode: "reference" as const, title: "我有参考片", desc: "拆结构节奏，再套到自己的素材上" },
          ].map((card) => (
            <article className="project-card" key={card.mode}>
              <div className="project-card-head">
                <strong>{card.title}</strong>
              </div>
              <p className="field-hint">{card.desc}</p>
              <div className="actions">
                <button
                  className="btn primary small"
                  onClick={() => {
                    setAutoMode(card.mode);
                    setView("auto");
                  }}
                >
                  开始
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>最近项目</h2>
            <p>{items.length ? `${items.length} 个最近打开的项目` : "还没有最近项目"}</p>
          </div>
          <button className="btn ghost small" onClick={() => void refresh()}>
            刷新
          </button>
        </div>
        {items.length ? (
          <div className="project-grid">
            {items.map((item) => (
              <article
                className={`project-card ${item.missing ? "missing" : ""}`}
                key={item.package}
              >
                <div className="project-card-head">
                  <strong className="ellipsis" title={item.name}>
                    {item.name || "未命名项目"}
                  </strong>
                  {item.missing && <span className="pill error">路径失效</span>}
                  {!item.missing && item.needsRecovery && (
                    <span className="pill warn">待恢复</span>
                  )}
                  {item.quality && <span className="pill muted">{item.quality}</span>}
                </div>
                <code className="ellipsis" title={item.package}>
                  {item.package}
                </code>
                <div className="project-card-meta">
                  <span>
                    {item.width}×{item.height} @ {item.fps}fps
                  </span>
                  <span>{Number(item.duration || 0).toFixed(1)}s</span>
                  <span>{formatWhen(item.openedAt)}</span>
                </div>
                <div className="actions">
                  <button
                    className="btn primary small"
                    disabled={busy !== null || item.missing}
                    onClick={() => void openPath(item.package)}
                  >
                    打开
                  </button>
                  {desktop?.showInFolder && (
                    <button
                      className="btn ghost small"
                      onClick={() => void desktop?.showInFolder?.(item.package)}
                    >
                      定位
                    </button>
                  )}
                  <button
                    className="btn ghost small"
                    onClick={() => void removeRecent(item.package)}
                  >
                    移除
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <EmptyState
            title="还没有项目"
            hint="点「新建项目」开始，或打开已有的 .agentcut 项目包。"
          />
        )}
      </section>

      {folder.node}
      {text.node}
    </div>
  );
}
