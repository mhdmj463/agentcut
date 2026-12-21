import { useEffect, useState } from "react";
import { api } from "./api";
import { Layout } from "./components/Layout";
import { desktop } from "./desktop";
import { useApp } from "./store";
import { EditorView } from "./views/EditorView";
import { HomeView } from "./views/HomeView";
import { AutoView } from "./views/AutoView";
import { ModelsView } from "./views/ModelsView";
import { TasksView } from "./views/TasksView";

export default function App() {
  const { view, setView, setEditorTab, setPendingProject, notify } = useApp();
  const [health, setHealth] = useState<{
    version: string;
    home: string;
    concat: string;
  } | null>(null);

  useEffect(() => {
    api
      .health()
      .then((h) => setHealth({ version: h.version, home: h.home, concat: h.concat }))
      .catch(() => setHealth(null));
  }, []);

  // 文件关联 / 命令行参数：双击 .agentcut 时由主进程把路径送进来。
  useEffect(() => {
    if (!desktop?.onOpenPath) return;
    const open = async (pkg: string) => {
      try {
        const result = await api.projectOpen(pkg);
        setPendingProject(result);
        setEditorTab("timeline");
        setView("editor");
      } catch (e) {
        notify(`打开失败：${e}`, "error");
      }
    };
    const off = desktop.onOpenPath((pkg) => void open(pkg));
    // 先拉起启动参数里的路径，再握手；主进程随后只推新增事件。
    void desktop
      .consumeOpenPath?.()
      .then((pkg) => {
        if (pkg) void open(pkg);
      })
      .catch(() => undefined)
      .finally(() => desktop?.ready?.());
    return off;
  }, [notify, setEditorTab, setPendingProject, setView]);

  // 应用菜单：新建/打开/导入交给主页，保存类动作交给时间线。
  useEffect(() => {
    if (!desktop?.onMenu) return;
    const relayHome = (action: string) => {
      setView("home");
      window.setTimeout(
        () => window.dispatchEvent(new CustomEvent("agentcut:home", { detail: action })),
        0,
      );
    };
    return desktop.onMenu(({ action }) => {
      if (action === "project:new") relayHome("new");
      else if (action === "project:open") relayHome("open");
      else if (action === "project:import") relayHome("import");
      else if (action === "project:save" || action === "project:save-as") {
        window.dispatchEvent(
          new CustomEvent("agentcut:project", {
            detail: action === "project:save" ? "save" : "save-as",
          }),
        );
      }
    });
  }, [setView]);

  return (
    <Layout health={health}>
      {view === "home" && <HomeView />}
      {view === "auto" && <AutoView />}
      {view === "editor" && <EditorView />}
      {view === "tasks" && <TasksView />}
      {view === "models" && <ModelsView />}
    </Layout>
  );
}
