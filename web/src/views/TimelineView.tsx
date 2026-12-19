import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { DiffList } from "../components/DiffList";
import { JobPanel } from "../components/JobPanel";
import { useFolderPicker, useTextPrompt } from "../components/Prompts";
import { ScoreBars } from "../components/ScoreBars";
import { Timeline } from "../components/Timeline";
import { VideoPlayer } from "../components/VideoPlayer";
import { EmptyState, Field } from "../components/ui";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import {
  deleteClip,
  ensureClipIds,
  setClipRange,
  splitClip,
} from "../timeline/edit";
import {
  canRedo,
  canUndo,
  emptyHistory,
  makeCommand,
  pushCommand,
  redoCommand,
  undoCommand,
  type EditorSelection,
  type HistoryState,
} from "../timeline/history";
import type {
  Candidate,
  Clip,
  Plan,
  ProjectOpenResult,
  ProjectSnapshot,
} from "../types";

function clipDur(c: Clip) {
  return (c.srcOut - c.srcIn) / (c.speed || 1);
}

function mediaPath(plan: Plan | null, id: string) {
  return plan?.media.find((m) => m.id === id)?.path || "";
}

export function TimelineView() {
  const {
    plan,
    setPlan,
    basePlan,
    setBasePlan,
    planPath,
    setPlanPath,
    queryPlan,
    diffReport,
    setDiffReport,
    setEditorTab,
    pendingProject,
    setPendingProject,
    notify,
  } = useApp();

  const [loadPath, setLoadPath] = useState(planPath);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [pxPerSecond, setPxPerSecond] = useState(24);
  const [snapEnabled, setSnapEnabled] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [proxyStale, setProxyStale] = useState(false);
  const [proxyUrl, setProxyUrl] = useState<string | null>(null);
  const [candidateMap, setCandidateMap] = useState<Record<number, Candidate[]>>({});
  const [rankBusy, setRankBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [savePath, setSavePath] = useState("");
  const [decisions, setDecisions] = useState<Record<number, "accept" | "reject">>({});
  const [error, setError] = useState<string | null>(null);
  const proxyJob = useJob();
  const folder = useFolderPicker();
  const text = useTextPrompt();

  const [projectPkg, setProjectPkg] = useState(
    () => localStorage.getItem("agentcut.project") || "",
  );
  const [projectInput, setProjectInput] = useState(projectPkg);
  const [projectName, setProjectName] = useState("");
  const [projectSaving, setProjectSaving] = useState(false);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [lastSavedAt, setLastSavedAt] = useState<Date | null>(null);
  const [recovery, setRecovery] = useState<{
    package: string;
    latest: ProjectSnapshot | null;
    lastClean: string | null;
  } | null>(null);

  const planRef = useRef(plan);
  const dirtyRef = useRef(dirty);
  const playheadRef = useRef(playhead);
  const zoomRef = useRef(pxPerSecond);
  const selectedRef = useRef(selectedId);
  const bootRef = useRef(false);
  const pendingRef = useRef(false);

  useEffect(() => {
    planRef.current = plan;
  }, [plan]);
  useEffect(() => {
    dirtyRef.current = dirty;
  }, [dirty]);
  useEffect(() => {
    playheadRef.current = playhead;
  }, [playhead]);
  useEffect(() => {
    zoomRef.current = pxPerSecond;
  }, [pxPerSecond]);
  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);
  pendingRef.current = Boolean(pendingProject);

  const historyRef = useRef<HistoryState>(emptyHistory());
  const [history, setHistory] = useState<HistoryState>(historyRef.current);

  const applyHistory = useCallback((next: HistoryState) => {
    historyRef.current = next;
    setHistory(next);
  }, []);

  const recordCommand = useCallback(
    (
      label: string,
      before: Plan,
      after: Plan,
      beforeState?: EditorSelection,
      afterState?: EditorSelection,
    ) => {
      if (before === after) return;
      const current = { selectedId, playhead };
      applyHistory(
        pushCommand(
          historyRef.current,
          makeCommand(
            label,
            before,
            after,
            beforeState ?? current,
            afterState ?? current,
          ),
        ),
      );
    },
    [applyHistory, selectedId, playhead],
  );

  const undo = useCallback(() => {
    const step = undoCommand(historyRef.current);
    if (!step) {
      notify("没有可撤销的操作", "info");
      return;
    }
    applyHistory(step.history);
    setPlan(step.command.before);
    setSelectedId(step.command.beforeState.selectedId);
    setPlayhead(step.command.beforeState.playhead);
    setDirty(true);
    setProxyStale(true);
    notify(`已撤销：${step.command.label}`, "info");
  }, [applyHistory, notify, setPlan]);

  const redo = useCallback(() => {
    const step = redoCommand(historyRef.current);
    if (!step) {
      notify("没有可重做的操作", "info");
      return;
    }
    applyHistory(step.history);
    setPlan(step.command.after);
    setSelectedId(step.command.afterState.selectedId);
    setPlayhead(step.command.afterState.playhead);
    setDirty(true);
    setProxyStale(true);
    notify(`已重做：${step.command.label}`, "info");
  }, [applyHistory, notify, setPlan]);

  const commitDrag = useCallback(
    (before: Plan, after: Plan, action: "trim" | "move") => {
      recordCommand(action === "move" ? "移动片段" : "裁剪片段", before, after);
    },
    [recordCommand],
  );

  const selected = useMemo(() => {
    if (!plan || !selectedId) return null;
    return plan.clips.find((c) => c.id === selectedId) || null;
  }, [plan, selectedId]);

  const applyPlan = useCallback(
    (next: Plan) => {
      setPlan(next);
      setDirty(true);
      setProxyStale(true);
    },
    [setPlan],
  );

  const applyOpenResult = useCallback(
    (result: ProjectOpenResult) => {
      const doc = ensureClipIds(result.timeline);
      const ui = result.ui || {};
      const nextPlayhead =
        typeof ui.playhead === "number" ? ui.playhead : 0;
      const nextZoom = typeof ui.zoom === "number" ? ui.zoom : 24;
      const nextSelected =
        Array.isArray(ui.selected) && ui.selected.length
          ? String(ui.selected[0])
          : null;
      setPlan(doc);
      setBasePlan(doc);
      setPlayhead(nextPlayhead);
      setPxPerSecond(nextZoom);
      setSelectedId(nextSelected);
      planRef.current = doc;
      playheadRef.current = nextPlayhead;
      zoomRef.current = nextZoom;
      selectedRef.current = nextSelected;
      setProjectPkg(result.package);
      setProjectInput(result.package);
      setProjectName(result.summary?.name || result.project?.name || "");
      localStorage.setItem("agentcut.project", result.package);
      setDirty(false);
      dirtyRef.current = false;
      setProxyUrl(null);
      setProxyStale(false);
      setDiffReport(null);
      setSavePath(`${result.package}\\timeline.ir.json`);
      applyHistory(emptyHistory());
      if (result.missingMedia?.length) {
        notify(`缺失 ${result.missingMedia.length} 个素材，请重链`, "error");
      }
      if (result.recovery?.needsRecovery) {
        setRecovery({
          package: result.package,
          latest: result.recovery.latestSnapshot,
          lastClean: result.recovery.lastCleanExitAt,
        });
      } else {
        setRecovery(null);
      }
      notify(`已打开 ${result.summary?.name || result.package}`, "success");
    },
    [applyHistory, notify, setBasePlan, setPlan],
  );

  // 主页/文件关联把已打开的项目交进来，这里统一应用到编辑器。
  useEffect(() => {
    if (!pendingProject) return;
    applyOpenResult(pendingProject);
    setPendingProject(null);
  }, [pendingProject, applyOpenResult, setPendingProject]);

  const autosave = useCallback(async () => {
    const pkg = projectPkg;
    const doc = planRef.current;
    if (!pkg || !doc || !dirtyRef.current) return;
    setProjectSaving(true);
    try {
      await api.projectSave({
        package: pkg,
        timeline: doc,
        ui: {
          playhead: playheadRef.current,
          zoom: zoomRef.current,
          scroll: 0,
          selected: selectedRef.current ? [selectedRef.current] : [],
          activeTrack: null,
          panelHeights: {},
        },
        snapshot: true,
      });
      if (planRef.current === doc) {
        setDirty(false);
        dirtyRef.current = false;
      }
      setLastSavedAt(new Date());
      setProjectError(null);
    } catch (e) {
      setProjectError(String(e));
    } finally {
      setProjectSaving(false);
    }
  }, [projectPkg]);

  const openProject = useCallback(
    async (raw: string, silent = false) => {
      const pkg = raw.trim();
      if (!pkg) {
        notify("先填项目路径", "error");
        return;
      }
      setActionBusy("project");
      setError(null);
      setProjectError(null);
      try {
        const result = await api.projectOpen(pkg);
        applyOpenResult(result);
      } catch (e) {
        setError(String(e));
        if (!silent) notify("打开项目失败", "error");
      } finally {
        setActionBusy(null);
      }
    },
    [applyOpenResult, notify],
  );

  const newProject = async () => {
    const parent = await folder.pick(
      "newParent",
      "选择项目存放位置",
      projectPkg.replace(/[\\/][^\\/]+$/, ""),
    );
    if (!parent) return;
    const name = await text.ask(
      "新建项目",
      plan?.project.name || "未命名项目",
      `将创建在 ${parent}`,
    );
    if (!name) return;
    try {
      const result = await api.projectNew({
        parent,
        name,
        timeline: plan || undefined,
      });
      applyOpenResult(result);
    } catch (e) {
      setError(String(e));
    }
  };

  const pickProject = async () => {
    const picked = await folder.pick("open", "打开 AgentCut 项目", projectPkg);
    if (picked) await openProject(picked);
  };

  const saveProjectNow = async () => {
    if (!projectPkg || !plan) return;
    setProjectSaving(true);
    setProjectError(null);
    try {
      const doc = plan;
      await api.projectSave({
        package: projectPkg,
        timeline: doc,
        ui: {
          playhead,
          zoom: pxPerSecond,
          scroll: 0,
          selected: selectedId ? [selectedId] : [],
          activeTrack: null,
          panelHeights: {},
        },
        snapshot: true,
      });
      if (planRef.current === doc) {
        setDirty(false);
        dirtyRef.current = false;
      }
      setLastSavedAt(new Date());
      notify("项目已保存", "success");
    } catch (e) {
      setProjectError(String(e));
    } finally {
      setProjectSaving(false);
    }
  };

  const saveProjectAs = async () => {
    if (!projectPkg) return;
    const targetDir = await folder.pick(
      "saveAsParent",
      "选择另存位置",
      projectPkg.replace(/[\\/][^\\/]+$/, ""),
    );
    if (!targetDir) return;
    const name = await text.ask(
      "另存为新项目",
      `${projectName || "项目"}-副本`,
      `将复制到 ${targetDir}`,
    );
    if (!name) return;
    try {
      const result = await api.projectSaveAs({
        package: projectPkg,
        targetDir,
        name,
      });
      await openProject(result.package, true);
    } catch (e) {
      setError(String(e));
    }
  };

  const recoverNow = async () => {
    if (!recovery) return;
    try {
      const result = await api.projectRecover({ package: recovery.package });
      setRecovery(null);
      await openProject(result.package, true);
      notify("已从快照恢复并另存", "success");
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    if (bootRef.current) return;
    bootRef.current = true;
    // 主页已经打开了项目：交给 pending 逻辑，避免重复打开旧项目。
    if (pendingRef.current) return;
    const saved = localStorage.getItem("agentcut.project");
    if (saved) void openProject(saved, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!projectPkg || !dirty) return;
    const timer = window.setTimeout(() => void autosave(), 2000);
    return () => window.clearTimeout(timer);
  }, [projectPkg, dirty, plan, autosave]);

  useEffect(() => {
    if (!projectPkg) return;
    const timer = window.setInterval(() => void autosave(), 30000);
    const onBlur = () => void autosave();
    window.addEventListener("blur", onBlur);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("blur", onBlur);
    };
  }, [projectPkg, autosave]);

  useEffect(() => {
    const onUnload = () => {
      if (projectPkg && !dirtyRef.current) {
        api.projectCloseBeacon(projectPkg);
      }
    };
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, [projectPkg]);

  useEffect(() => {
    if (!plan) return;
    const next = ensureClipIds(plan);
    if (next !== plan) setPlan(next);
  }, [plan, setPlan]);

  useEffect(() => {
    if (!plan) return;
    if (selectedId && plan.clips.some((c) => c.id === selectedId)) return;
    const first = [...plan.clips].sort((a, b) => a.tlIn - b.tlIn)[0];
    setSelectedId(first?.id ?? null);
  }, [plan, selectedId]);

  useEffect(() => {
    if (!proxyJob.job || proxyJob.job.status !== "done" || !proxyJob.result?.output) return;
    setProxyUrl(api.mediaUrl(proxyJob.result.output));
    setProxyStale(false);
    notify("预览片已生成", "success");
  }, [proxyJob.job, proxyJob.result, notify]);

  const splitAtPlayhead = useCallback(() => {
    if (!plan || !selected?.id) {
      notify("先选一个片段", "error");
      return;
    }
    if (selected.locked) {
      notify("片段已锁定", "error");
      return;
    }
    const next = splitClip(plan, selected.id, playhead, plan.project.fps || 30);
    if (next === plan) {
      notify("播放头不在片段内部", "error");
      return;
    }
    const state = { selectedId: selected.id, playhead };
    applyPlan(next);
    recordCommand("拆分片段", plan, next, state, state);
    notify("已在播放头拆分", "success");
  }, [plan, selected, playhead, applyPlan, recordCommand, notify]);

  const removeSelected = useCallback(
    (ripple: boolean) => {
      if (!plan || !selected?.id) {
        notify("先选一个片段", "error");
        return;
      }
      if (selected.locked) {
        notify("片段已锁定", "error");
        return;
      }
      const next = deleteClip(plan, selected.id, ripple);
      if (next === plan) return;
      const remaining = next.clips
        .filter((c) => c.track === selected.track)
        .sort((a, b) => a.tlIn - b.tlIn);
      const picked =
        remaining.find((c) => c.tlIn >= selected.tlIn) ??
        remaining[remaining.length - 1] ??
        null;
      const beforeState = { selectedId: selected.id, playhead };
      const afterState = { selectedId: picked?.id ?? null, playhead };
      setSelectedId(afterState.selectedId);
      applyPlan(next);
      recordCommand(
        ripple ? "波纹删除" : "删除片段",
        plan,
        next,
        beforeState,
        afterState,
      );
      notify(ripple ? "已波纹删除" : "已删除", "success");
    },
    [plan, selected, playhead, applyPlan, recordCommand, notify],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (!plan) return;
      const mod = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      if (mod && key === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
        return;
      }
      if (mod && key === "y") {
        event.preventDefault();
        redo();
        return;
      }
      if (event.key === "s" || event.key === "S") {
        event.preventDefault();
        splitAtPlayhead();
      } else if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        removeSelected(event.shiftKey);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [plan, splitAtPlayhead, removeSelected, undo, redo]);

  const loadPlan = async () => {
    if (!loadPath.trim()) return;
    setActionBusy("load");
    setError(null);
    try {
      const doc = await api.loadPlan(loadPath.trim());
      const ready = ensureClipIds(doc);
      setPlan(ready);
      setBasePlan(ready);
      setPlanPath(loadPath.trim());
      setProjectPkg("");
      setProjectInput("");
      setProjectName("");
      localStorage.removeItem("agentcut.project");
      setSelectedId(null);
      setPlayhead(0);
      setDirty(false);
      setProxyStale(false);
      setProxyUrl(null);
      proxyJob.reset();
      applyHistory(emptyHistory());
      setDiffReport(null);
      setSavePath(loadPath.trim());
      notify(`已加载 ${doc.clips.length} 个片段`, "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const ensureCandidates = useCallback(async () => {
    if (!queryPlan || rankBusy) return;
    if (Object.keys(candidateMap).length) return;
    setRankBusy(true);
    try {
      const report = await api.rank({ plan: queryPlan, n: 10, top: 10 });
      const map: Record<number, Candidate[]> = {};
      report.units.forEach((u) => (map[u.unitId] = u.candidates));
      setCandidateMap(map);
    } catch (e) {
      setError(String(e));
    } finally {
      setRankBusy(false);
    }
  }, [queryPlan, candidateMap, rankBusy]);

  useEffect(() => {
    if (plan && queryPlan && selected?.origin?.unit != null) void ensureCandidates();
  }, [plan, queryPlan, selected, ensureCandidates]);

  const generateProxy = async () => {
    if (!plan) return;
    setError(null);
    setProxyStale(true);
    try {
      const snap = await api.proxy({
        plan,
        width: 480,
        fps: 15,
        crf: 30,
        name: `preview-${Date.now().toString().slice(-6)}`,
      });
      proxyJob.start(snap);
    } catch (e) {
      setError(String(e));
    }
  };

  const replaceWith = async (candidate: Candidate) => {
    if (!plan || !queryPlan || selected?.origin?.unit == null) return;
    setActionBusy("replace");
    setError(null);
    try {
      const res = await api.regen({
        base: plan,
        queryPlan,
        units: [selected.origin.unit],
        shotId: candidate.shotId,
      });
      applyPlan(res.document);
      recordCommand("替换素材", plan, res.document);
      notify(`单元 ${selected.origin.unit} 已替换`, "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const regenAuto = async () => {
    if (!plan || !queryPlan || selected?.origin?.unit == null) return;
    setActionBusy("regen");
    setError(null);
    try {
      const res = await api.regen({
        base: plan,
        queryPlan,
        units: [selected.origin.unit],
      });
      applyPlan(res.document);
      recordCommand("重生成片段", plan, res.document);
      notify(`单元 ${selected.origin.unit} 已自动重生成`, "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const toggleLock = async () => {
    if (!plan || selected?.origin?.unit == null) return;
    setActionBusy("lock");
    setError(null);
    try {
      const res = await api.lock({
        plan,
        units: [selected.origin.unit],
        unlock: !!selected.locked,
      });
      applyPlan(res.document);
      recordCommand(selected.locked ? "解锁片段" : "锁定片段", plan, res.document);
      notify(selected.locked ? "已解锁" : "已锁定", "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const compare = async () => {
    if (!plan) return;
    setActionBusy("diff");
    setError(null);
    try {
      const base = basePlan || plan;
      const report = await api.diff({ a: base, b: plan });
      setDiffReport(report);
      const init: Record<number, "accept" | "reject"> = {};
      report.changes.forEach((c) => (init[c.id] = "accept"));
      setDecisions(init);
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const applyDiff = async () => {
    if (!plan || !basePlan || !diffReport) return;
    setActionBusy("apply");
    setError(null);
    try {
      const reject = Object.entries(decisions)
        .filter(([, d]) => d === "reject")
        .map(([id]) => Number(id));
      const res = await api.mergeDiff({
        base: basePlan,
        nextPlan: plan,
        reject,
      });
      applyPlan(res.plan);
      recordCommand("合并改动", plan, res.plan);
      setBasePlan(res.plan);
      setDiffReport(null);
      notify(`已应用 ${reject.length} 条拒绝，其余接受`, "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const save = async () => {
    if (!plan || !savePath.trim()) {
      notify("先填保存路径", "error");
      return;
    }
    setActionBusy("save");
    try {
      await api.savePlan(plan, savePath.trim());
      setPlanPath(savePath.trim());
      setDirty(false);
      notify("IR 已保存", "success");
    } catch (e) {
      setError(String(e));
    } finally {
      setActionBusy(null);
    }
  };

  const menuActions = useRef<Record<string, () => void>>({});
  menuActions.current = {
    save: () => void saveProjectNow(),
    "save-as": () => void saveProjectAs(),
  };

  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      menuActions.current[detail]?.();
    };
    window.addEventListener("agentcut:project", handler);
    return () => window.removeEventListener("agentcut:project", handler);
  }, []);

  const projectBar = (
    <div className="project-bar">
      <span className={`pill ${projectPkg ? "ok" : "muted"}`}>
        {projectPkg ? projectName || "项目" : "未绑定项目"}
      </span>
      <input
        className="input mono"
        value={projectInput}
        placeholder="D:\\work\\demo.agentcut"
        onChange={(e) => setProjectInput(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && projectInput.trim()) {
            void openProject(projectInput);
          }
        }}
        spellCheck={false}
      />
      <div className="actions">
        <button
          className="btn ghost small"
          onClick={() => void pickProject()}
          disabled={actionBusy !== null}
        >
          打开项目…
        </button>
        <button className="btn ghost small" onClick={() => void newProject()}>
          新建项目
        </button>
        <button
          className="btn primary small"
          onClick={() => void saveProjectNow()}
          disabled={!projectPkg || !plan || projectSaving}
        >
          {projectSaving ? "保存中…" : "保存项目"}
        </button>
        <button
          className="btn ghost small"
          onClick={() => void saveProjectAs()}
          disabled={!projectPkg}
        >
          另存为…
        </button>
      </div>
      <span className="muted small project-save-state">
        {projectSaving
          ? "自动保存中…"
          : dirty && projectPkg
            ? "有未保存改动"
            : lastSavedAt
              ? `自动保存 ${lastSavedAt.toLocaleTimeString()}`
              : ""}
      </span>
    </div>
  );

  const recoveryModal = recovery ? (
    <div className="modal-backdrop">
      <div className="modal">
        <h2>检测到上次未正常退出</h2>
        <p className="muted small">项目：{recovery.package}</p>
        <p className="muted small">
          最近快照：{recovery.latest?.savedAt || "—"}
          {recovery.lastClean ? ` · 上次正常退出 ${recovery.lastClean}` : ""}
        </p>
        <div className="actions">
          <button className="btn primary" onClick={() => void recoverNow()}>
            恢复并另存
          </button>
          <button className="btn ghost" onClick={() => setRecovery(null)}>
            忽略
          </button>
        </div>
      </div>
    </div>
  ) : null;

  if (!plan) {
    return (
      <div className="view timeline-view">
        {projectBar}
        {recoveryModal}
        {folder.node}
        {text.node}
        <section className="panel narrow">
          <div className="panel-head">
            <div>
              <h2>加载时间线 IR</h2>
              <p>从脚本装配、读取已有 IR，或打开 .agentcut 项目</p>
            </div>
          </div>
          <Field label="IR 路径">
            <input
              className="input mono"
              value={loadPath}
              placeholder="examples\\script\\talk44_plan.json"
              onChange={(e) => setLoadPath(e.target.value)}
              spellCheck={false}
            />
          </Field>
          <div className="actions">
            <button className="btn primary" onClick={loadPlan} disabled={actionBusy !== null}>
              {actionBusy === "load" ? "加载中…" : "加载"}
            </button>
            <button className="btn ghost" onClick={() => setEditorTab("script")}>
              去脚本装配
            </button>
          </div>
          {error && <pre className="error-box">{error}</pre>}
          {projectError && <pre className="error-box">{projectError}</pre>}
          <EmptyState title="还没有时间线" hint="装配一个脚本，加载已有 IR，或打开项目。" />
        </section>
      </div>
    );
  }

  const unit = selected?.origin?.unit ?? null;
  const candidates = unit != null ? candidateMap[unit] || [] : [];
  const selectedMedia = selected ? mediaPath(plan, selected.media) : "";
  const total = Math.max(0.1, ...plan.clips.map((c) => c.tlIn + clipDur(c)));

  const commitRange = (nextIn: number, nextOut: number) => {
    if (!plan || !selected?.id) return;
    if (!Number.isFinite(nextIn) || !Number.isFinite(nextOut)) return;
    const next = setClipRange(
      plan,
      selected.id,
      nextIn,
      nextOut,
      plan.project.fps || 30,
    );
    if (next !== plan) {
      const state = { selectedId: selected.id, playhead };
      applyPlan(next);
      recordCommand("修改入出点", plan, next, state, state);
    }
  };

  return (
    <div className="view timeline-view">
      {projectBar}
      {recoveryModal}
      {folder.node}
      {text.node}
      <div className="plan-bar">
        <div>
          <strong>{plan.project.name}</strong>
          <span className="muted small">
            {plan.project.width}×{plan.project.height} @ {plan.project.fps}fps ·{" "}
            {plan.clips.length} 片段 · {total.toFixed(1)}s
          </span>
        </div>
        <div className="actions">
          <span className={`pill ${dirty ? "warn" : "muted"}`}>
            {dirty ? "● 未保存" : "已保存"}
          </span>
          <button className="btn ghost small" onClick={generateProxy} disabled={proxyJob.busy}>
            {proxyJob.busy ? "生成预览中…" : "生成低码率预览"}
          </button>
          <button className="btn ghost small" onClick={compare} disabled={actionBusy !== null}>
            对比改动
          </button>
          <button className="btn ghost small" onClick={() => setEditorTab("export")}>
            去导出
          </button>
        </div>
      </div>

      {error && <pre className="error-box">{error}</pre>}
      {projectError && <pre className="error-box">{projectError}</pre>}

      <div className="timeline-layout">
        <div className="timeline-main">
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>预览</h2>
                <p>只用于显示，导出仍按原分辨率走 Concat</p>
              </div>
              {proxyUrl && <span className="pill ok">480p proxy</span>}
              {proxyStale && <span className="pill warn">预览已过期</span>}
            </div>
            <VideoPlayer
              src={proxyUrl}
              seekTo={playhead}
              onTime={setPlayhead}
              label={proxyUrl ? "时间线预览" : undefined}
              emptyHint="点「生成低码率预览」后在这里播放"
            />
            <JobPanel
              title="预览生成"
              job={proxyJob.job}
              logs={proxyJob.logs}
              result={proxyJob.result}
              error={proxyJob.error}
              onCancel={proxyJob.cancel}
            />
          </section>

          <section className="panel flush">
            <div className="panel-head">
              <div>
                <h2>时间线</h2>
                <p>拖动片段或边缘编辑；S 拆分，Delete 删除，Shift+Delete 波纹删除</p>
              </div>
              <span className="pill muted">{plan.clips.length} 段</span>
            </div>
            <div className="tl-toolbar">
              <div className="tl-zoom">
                <button
                  className="btn ghost small"
                  onClick={() => setPxPerSecond((v) => Math.max(8, Math.round(v / 1.4)))}
                  title="缩小"
                >
                  −
                </button>
                <span className="pill muted mono">{pxPerSecond} px/s</span>
                <button
                  className="btn ghost small"
                  onClick={() => setPxPerSecond((v) => Math.min(240, Math.round(v * 1.4)))}
                  title="放大"
                >
                  ＋
                </button>
                <button className="btn ghost small" onClick={() => setPxPerSecond(24)}>
                  重置
                </button>
              </div>
              <label className="tl-snap">
                <input
                  type="checkbox"
                  checked={snapEnabled}
                  onChange={(e) => setSnapEnabled(e.target.checked)}
                />
                吸附
              </label>
              <div className="tl-edit-actions">
                <span className="pill muted mono">{history.past.length} 步</span>
                <button
                  className="btn ghost small"
                  onClick={undo}
                  disabled={!canUndo(history)}
                  title="Ctrl+Z"
                >
                  ↶ 撤销
                </button>
                <button
                  className="btn ghost small"
                  onClick={redo}
                  disabled={!canRedo(history)}
                  title="Ctrl+Shift+Z"
                >
                  ↷ 重做
                </button>
                <button
                  className="btn ghost small"
                  onClick={splitAtPlayhead}
                  disabled={!selected || !!selected.locked}
                >
                  拆分 S
                </button>
                <button
                  className="btn ghost small"
                  onClick={() => removeSelected(false)}
                  disabled={!selected || !!selected.locked}
                >
                  删除
                </button>
                <button
                  className="btn ghost small"
                  onClick={() => removeSelected(true)}
                  disabled={!selected || !!selected.locked}
                >
                  波纹删除 ⇧Del
                </button>
              </div>
            </div>
            <Timeline
              plan={plan}
              selectedId={selectedId}
              playhead={playhead}
              pxPerSecond={pxPerSecond}
              snapEnabled={snapEnabled}
              onSelect={setSelectedId}
              onSeek={setPlayhead}
              onChange={applyPlan}
              onCommit={commitDrag}
            />
          </section>

          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>保存</h2>
                <p>保存后可交给 CLI 或导出页构建</p>
              </div>
            </div>
            <div className="search-row">
              <input
                className="input mono"
                value={savePath}
                placeholder="C:\\Users\\moyu\\agentcut-test\\plan.json"
                onChange={(e) => setSavePath(e.target.value)}
                spellCheck={false}
              />
              <button className="btn" onClick={save} disabled={actionBusy !== null}>
                保存 IR
              </button>
            </div>
          </section>
        </div>

        <aside className="inspector">
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>片段</h2>
                <p>{unit != null ? `单元 ${unit}` : "未关联脚本单元"}</p>
              </div>
              {selected?.locked && <span className="pill warn">已锁定</span>}
            </div>
            {selected ? (
              <>
                <div className="clip-detail">
                  <div className="kv">
                    <span>台词</span>
                    <span>{selected.origin?.text || "—"}</span>
                  </div>
                  <div className="kv">
                    <span>素材</span>
                    <code className="ellipsis" title={selectedMedia}>
                      {selectedMedia.split(/[\\/]/).pop()}
                    </code>
                  </div>
                  <div className="kv">
                    <span>入出点</span>
                    <div className="tl-range">
                      <input
                        key={`in-${selected.id}-${selected.srcIn}`}
                        className="input mono tiny"
                        type="number"
                        step="0.1"
                        defaultValue={selected.srcIn.toFixed(2)}
                        disabled={!!selected.locked}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") e.currentTarget.blur();
                        }}
                        onBlur={(e) =>
                          commitRange(Number(e.target.value), selected.srcOut)
                        }
                      />
                      <span>–</span>
                      <input
                        key={`out-${selected.id}-${selected.srcOut}`}
                        className="input mono tiny"
                        type="number"
                        step="0.1"
                        defaultValue={selected.srcOut.toFixed(2)}
                        disabled={!!selected.locked}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") e.currentTarget.blur();
                        }}
                        onBlur={(e) =>
                          commitRange(selected.srcIn, Number(e.target.value))
                        }
                      />
                    </div>
                  </div>
                  <div className="kv">
                    <span>时间线</span>
                    <code>
                      {selected.tlIn.toFixed(2)} – {(selected.tlIn + clipDur(selected)).toFixed(2)}
                    </code>
                  </div>
                  <div className="kv">
                    <span>速度</span>
                    <code>{selected.speed || 1}×</code>
                  </div>
                </div>
                <div className="actions wrap">
                  <button className="btn ghost small" onClick={toggleLock} disabled={actionBusy !== null}>
                    {selected.locked ? "解锁" : "锁定"}
                  </button>
                  <button
                    className="btn ghost small"
                    onClick={regenAuto}
                    disabled={!queryPlan || actionBusy !== null}
                  >
                    重生成
                  </button>
                </div>
                <VideoPlayer
                  src={selectedMedia ? `${api.mediaUrl(selectedMedia)}#t=${selected.srcIn}` : null}
                  label="源片段"
                  emptyHint="该片段素材不可预览"
                />
              </>
            ) : (
              <EmptyState title="选一个片段" />
            )}
          </section>

          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>候选替换</h2>
                <p>{rankBusy ? "召回与重排中…" : `${candidates.length} 个候选`}</p>
              </div>
            </div>
            {!queryPlan && (
              <p className="muted small">没有检索意图，先在脚本页生成 query plan。</p>
            )}
            <div className="candidate-list">
              {candidates.slice(0, 6).map((c) => (
                <div className="candidate" key={c.shotId}>
                  <div className="candidate-head">
                    <span className="score">{c.total.toFixed(3)}</span>
                    <span className="ellipsis" title={c.basename}>
                      {c.basename}
                    </span>
                    <span className="pill muted">{c.shotSize || "—"}</span>
                  </div>
                  <ScoreBars parts={c.parts} />
                  <div className="candidate-foot">
                    <span className="muted small mono">
                      [{c.tIn.toFixed(2)}..{c.tOut.toFixed(2)}] · {c.duration.toFixed(1)}s
                    </span>
                    <button
                      className="btn primary small"
                      onClick={() => replaceWith(c)}
                      disabled={actionBusy !== null}
                    >
                      用这个
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>改动对比</h2>
                <p>逐条接受或拒绝，再合并回 IR</p>
              </div>
              {diffReport && <span className="pill muted">{diffReport.changes.length} 条</span>}
            </div>
            {diffReport ? (
              <>
                <DiffList changes={diffReport.changes} decisions={decisions} onToggle={(id, d) => setDecisions((p) => ({ ...p, [id]: d }))} />
                <div className="actions">
                  <button className="btn primary small" onClick={applyDiff} disabled={actionBusy !== null}>
                    应用决策
                  </button>
                  <button className="btn ghost small" onClick={() => setDiffReport(null)}>
                    收起
                  </button>
                </div>
              </>
            ) : (
              <p className="muted small">点上方「对比改动」查看相对装配初稿的修改。</p>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
