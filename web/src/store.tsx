import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type {
  DiffReport,
  Plan,
  ProjectOpenResult,
  QueryPlan,
  RankReport,
  ScriptDoc,
} from "./types";

/** P4-1：导航收敛为四页，原有四块能力收进「编辑器」内部标签。 */
export type ViewKey = "home" | "auto" | "editor" | "tasks" | "models";

/** AI 出片向导的三条入口。 */
export type AutoMode = "voice" | "script" | "reference";

export type EditorTab = "library" | "script" | "timeline" | "export";

interface AppStore {
  view: ViewKey;
  setView: (v: ViewKey) => void;
  editorTab: EditorTab;
  setEditorTab: (v: EditorTab) => void;
  /** 主页卡片选中的 AI 出片入口。 */
  autoMode: AutoMode;
  setAutoMode: (v: AutoMode) => void;
  /** 主页打开/导入后交给编辑器应用的项目结果。 */
  pendingProject: ProjectOpenResult | null;
  setPendingProject: (v: ProjectOpenResult | null) => void;
  scriptText: string;
  setScriptText: (v: string) => void;
  scriptDoc: ScriptDoc | null;
  setScriptDoc: (v: ScriptDoc | null) => void;
  queryPlan: QueryPlan | null;
  setQueryPlan: (v: QueryPlan | null) => void;
  rankReport: RankReport | null;
  setRankReport: (v: RankReport | null) => void;
  plan: Plan | null;
  setPlan: (v: Plan | null) => void;
  planPath: string;
  setPlanPath: (v: string) => void;
  basePlan: Plan | null;
  setBasePlan: (v: Plan | null) => void;
  diffReport: DiffReport | null;
  setDiffReport: (v: DiffReport | null) => void;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
  toast: { message: string; tone: "info" | "error" | "success" } | null;
}

const Ctx = createContext<AppStore | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [view, setView] = useState<ViewKey>("home");
  const [editorTab, setEditorTab] = useState<EditorTab>("timeline");
  const [autoMode, setAutoMode] = useState<AutoMode>("voice");
  const [pendingProject, setPendingProject] = useState<ProjectOpenResult | null>(
    null,
  );
  const [scriptText, setScriptText] = useState("");
  const [scriptDoc, setScriptDoc] = useState<ScriptDoc | null>(null);
  const [queryPlan, setQueryPlan] = useState<QueryPlan | null>(null);
  const [rankReport, setRankReport] = useState<RankReport | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planPath, setPlanPath] = useState("");
  const [basePlan, setBasePlan] = useState<Plan | null>(null);
  const [diffReport, setDiffReport] = useState<DiffReport | null>(null);
  const [toast, setToast] = useState<AppStore["toast"]>(null);

  const notify = useCallback((message: string, tone: "info" | "error" | "success" = "info") => {
    setToast({ message, tone });
    window.setTimeout(() => setToast(null), 3600);
  }, []);

  const value = useMemo<AppStore>(
    () => ({
      view,
      setView,
      editorTab,
      setEditorTab,
      autoMode,
      setAutoMode,
      pendingProject,
      setPendingProject,
      scriptText,
      setScriptText,
      scriptDoc,
      setScriptDoc,
      queryPlan,
      setQueryPlan,
      rankReport,
      setRankReport,
      plan,
      setPlan,
      planPath,
      setPlanPath,
      basePlan,
      setBasePlan,
      diffReport,
      setDiffReport,
      notify,
      toast,
    }),
    [
      view,
      editorTab,
      autoMode,
      pendingProject,
      scriptText,
      scriptDoc,
      queryPlan,
      rankReport,
      plan,
      planPath,
      basePlan,
      diffReport,
      toast,
      notify,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppStore {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useApp 必须在 AppProvider 内使用");
  return ctx;
}
