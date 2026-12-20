import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { VideoPlayer } from "../components/VideoPlayer";
import { EmptyState, Field } from "../components/ui";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import type {
  InspectResult,
  PreflightResult,
  ProjectInfo,
  ReleaseQualityStatus,
} from "../types";

export function ExportView() {
  const { plan, planPath, setPlanPath, notify } = useApp();
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [selected, setSelected] = useState<ProjectInfo | null>(null);
  const [inspect, setInspect] = useState<InspectResult | null>(null);
  const [name, setName] = useState("");
  const [savePath, setSavePath] = useState(planPath);
  const [outputPath, setOutputPath] = useState("");
  const [segmented, setSegmented] = useState(true);
  const [workers, setWorkers] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [buildUrl, setBuildUrl] = useState<string | null>(null);
  const [exportUrl, setExportUrl] = useState<string | null>(null);
  const [preflight, setPreflight] = useState<PreflightResult | null>(null);
  const [preflightBusy, setPreflightBusy] = useState(false);
  const [quality, setQuality] = useState<ReleaseQualityStatus | null>(null);
  const buildJob = useJob();
  const exportJob = useJob();

  const loadQuality = useCallback(async () => {
    try {
      setQuality(await api.qualityRelease());
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    void loadQuality();
  }, [loadQuality]);

  const loadProjects = useCallback(async () => {
    try {
      const r = await api.projects();
      setProjects(r.projects);
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    if (plan && !name) setName(plan.project.name ? `${plan.project.name}-web` : "agentcut-web");
  }, [plan, name]);

  const selectProject = async (p: ProjectInfo) => {
    setSelected(p);
    setInspect(null);
    setExportUrl(null);
    setOutputPath(`${p.folder}\\export-${Date.now().toString().slice(-6)}.mp4`);
    try {
      setInspect(await api.inspect(p.folder));
    } catch (e) {
      setError(String(e));
    }
  };

  const runPreflight = useCallback(
    async (silent = false): Promise<PreflightResult | null> => {
      if (!plan) {
        setPreflight(null);
        return null;
      }
      setPreflightBusy(true);
      try {
        const result = await api.preflight({
          plan,
          name: name.trim() || undefined,
        });
        setPreflight(result);
        return result;
      } catch (e) {
        if (!silent) setError(String(e));
        return null;
      } finally {
        setPreflightBusy(false);
      }
    },
    [plan, name],
  );

  useEffect(() => {
    if (!plan) {
      setPreflight(null);
      return;
    }
    const timer = window.setTimeout(() => void runPreflight(true), 500);
    return () => window.clearTimeout(timer);
  }, [plan, name, runPreflight]);

  const build = async () => {
    if (!plan) return;
    setError(null);
    const check = await runPreflight(true);
    if (check && !check.ok) {
      setError("导出前检查未通过：请先补齐缺失素材");
      notify("导出前检查未通过", "error");
      return;
    }
    try {
      const snap = await api.build({
        plan,
        name: check?.projectName ||
          name.trim() ||
          `agentcut-web-${Date.now().toString().slice(-6)}`,
        export: true,
      });
      buildJob.start(snap);
    } catch (e) {
      setError(String(e));
    }
  };

  const exportProject = async () => {
    if (!selected) return;
    setError(null);
    try {
      const snap = await api.exportProject({
        folder: selected.folder,
        output: outputPath.trim() || undefined,
        segmentSec: segmented ? undefined : 0,
        resume: true,
        workers,
      });
      exportJob.start(snap);
    } catch (e) {
      setError(String(e));
    }
  };

  const save = async () => {
    if (!plan || !savePath.trim()) {
      notify("先填保存路径", "error");
      return;
    }
    try {
      await api.savePlan(plan, savePath.trim());
      setPlanPath(savePath.trim());
      notify("IR 已保存", "success");
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    if (buildJob.job?.status === "done" && buildJob.result?.output) {
      setBuildUrl(api.mediaUrl(buildJob.result.output));
      notify("构建并导出完成", "success");
      void loadProjects();
    }
  }, [buildJob.job, buildJob.result, notify, loadProjects]);

  useEffect(() => {
    if (exportJob.job?.status === "done" && exportJob.result?.output) {
      setExportUrl(api.mediaUrl(exportJob.result.output));
      notify("工程导出完成", "success");
      void loadProjects();
    }
  }, [exportJob.job, exportJob.result, notify, loadProjects]);

  const planSummary = useMemo(() => {
    if (!plan) return null;
    const total = Math.max(
      0,
      ...plan.clips.map((c) => c.tlIn + (c.srcOut - c.srcIn) / (c.speed || 1)),
    );
    return {
      clips: plan.clips.length,
      duration: total,
      width: plan.project.width,
      height: plan.project.height,
      fps: plan.project.fps,
    };
  }, [plan]);

  const report = quality?.report;

  return (
    <div className="view export-view">
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>发布质量结论</h2>
            <p className="ellipsis" title={quality?.reportPath}>
              {quality?.reportPath || "读取中…"}
            </p>
          </div>
          <button className="btn ghost small" onClick={() => void loadQuality()}>
            刷新
          </button>
        </div>
        {!quality ? (
          <p className="muted small">读取中…</p>
        ) : quality.status !== "ready" || !report ? (
          <div className="error-box">
            未评测：运行 <code>python scripts/build_release_eval.py</code>{" "}
            生成发布质量报告。
            {quality.error ? `（${quality.error}）` : ""}
          </div>
        ) : (
          <>
            <div className="clip-detail">
              <div className="kv">
                <span>结论</span>
                <span className={`pill ${report.verdict.ok ? "ok" : "warn"}`}>
                  {report.verdict.ok ? "✓ 通过" : "— 未通过"}
                </span>
              </div>
              <div className="kv">
                <span>评测集</span>
                <span>
                  {report.suite.cases} 条 ·{" "}
                  {Object.entries(report.suite.coverage)
                    .map(([key, value]) => `${key} ${value}`)
                    .join(" / ")}
                </span>
              </div>
              <div className="kv">
                <span>人工标注</span>
                <span>
                  {report.annotations.mode === "single"
                    ? `单人两轮 ${report.annotations.completeA}/${
                        report.annotations.completeB ?? 0
                      } · 自一致样本 ${report.annotations.comparable ?? 0}/${
                        report.annotations.target
                      }`
                    : `${report.annotations.completeA}/${
                        report.annotations.target
                      } · 双人可比 ${report.annotations.comparable ?? 0}`}
                </span>
              </div>
              {report.annotations.mode === "single" &&
                report.annotations.caveat && (
                  <p className="muted small">{report.annotations.caveat}</p>
                )}
              {report.annotations.mode === "single" &&
                report.annotations.selfAgreement && (
                  <p className="muted small">
                    两轮间隔 {report.annotations.selfAgreement.gapHours ?? "—"}{" "}
                    小时 · 最小 κ{" "}
                    {report.annotations.selfAgreement.kappaMin ?? "—"} ·
                    最小 ICC{" "}
                    {report.annotations.selfAgreement.iccMin ?? "—"}
                  </p>
                )}
              <div className="kv">
                <span>冻结阈值</span>
                <code>
                  {report.thresholds.version} ·{" "}
                  {report.thresholds.fingerprint.slice(0, 12)}
                </code>
              </div>
            </div>
            {quality.drift && (
              <div className="error-box">
                阈值已变更，当前报告与代码不一致，请重跑评测。
              </div>
            )}
            {report.verdict.reasons.length > 0 && (
              <ul className="muted small reason-list">
                {report.verdict.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <div className="grid-2">
        <section className="panel flush">
          <div className="panel-head">
            <div>
              <h2>工程列表</h2>
              <p>导出目录下的 Concat 工程</p>
            </div>
            <button className="btn ghost small" onClick={() => void loadProjects()}>
              刷新
            </button>
          </div>
          {projects.length === 0 ? (
            <EmptyState title="还没有工程" hint="在时间线页构建，或先用 CLI 生成。" />
          ) : (
            <div className="project-list">
              {projects.map((p) => (
                <button
                  key={p.folder}
                  className={`project-row ${selected?.folder === p.folder ? "active" : ""}`}
                  onClick={() => void selectProject(p)}
                >
                  <span className="project-name">{p.name}</span>
                  <span className="muted small">
                    {p.hasOutput ? `${(p.outputSize / 1024 / 1024).toFixed(1)} MB` : "未导出"}
                  </span>
                  <span className="muted small mono">{formatTime(p.modifiedAt)}</span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>导出已有工程</h2>
              <p>加载工程 → 回读校验 → 渲染成片</p>
            </div>
          </div>
          {selected ? (
            <>
              <div className="clip-detail">
                <div className="kv">
                  <span>工程</span>
                  <code className="ellipsis">{selected.folder}</code>
                </div>
                {inspect && (
                  <>
                    <div className="kv">
                      <span>时间线</span>
                      <span>
                        {inspect.timeline.clips?.length ?? 0} 片段 ·{" "}
                        {(inspect.timeline.duration ?? 0).toFixed(1)}s
                      </span>
                    </div>
                    <div className="kv">
                      <span>画幅</span>
                      <span>
                        {inspect.project.width}×{inspect.project.height} @{" "}
                        {inspect.project.fps}fps
                      </span>
                    </div>
                  </>
                )}
              </div>
              <Field label="输出路径">
                <input
                  className="input mono"
                  value={outputPath}
                  onChange={(e) => setOutputPath(e.target.value)}
                  spellCheck={false}
                />
              </Field>
              <label className="check compact">
                <input
                  type="checkbox"
                  checked={segmented}
                  onChange={(e) => setSegmented(e.target.checked)}
                />
                大工程分段导出（&gt;10 分钟自动分 5 分钟一段，失败可续）
              </label>
              <label className="check compact">
                并行段数
                <select
                  className="input"
                  value={workers}
                  onChange={(e) => setWorkers(Number(e.target.value))}
                  disabled={!segmented}
                >
                  <option value={1}>1（串行，最稳）</option>
                  <option value={2}>2</option>
                  <option value={3}>3</option>
                </select>
              </label>
              <div className="actions">
                <button className="btn primary" onClick={exportProject} disabled={exportJob.busy}>
                  导出成片
                </button>
              </div>
            </>
          ) : (
            <EmptyState title="选一个工程" hint="从左侧列表选择要导出的工程。" />
          )}
          <VideoPlayer src={exportUrl} label="导出结果" emptyHint="导出完成后在这里播放" />
          <JobPanel
            title="导出进度"
            job={exportJob.job}
            logs={exportJob.logs}
            result={exportJob.result}
            error={exportJob.error}
            onCancel={exportJob.cancel}
          />
        </section>
      </div>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>构建当前 IR</h2>
            <p>时间线页的改动直接构建，不经过 Concat 工程文件</p>
          </div>
          {planSummary && <span className="pill ok">{planSummary.clips} 片段</span>}
        </div>
        {planSummary ? (
          <>
            <div className="preflight">
              <div className="preflight-head">
                <strong>导出前检查</strong>
                {preflightBusy ? (
                  <span className="pill muted">检查中…</span>
                ) : preflight ? (
                  <span className={`pill ${preflight.ok ? "ok" : "failed"}`}>
                    {preflight.ok ? "通过" : "需处理"}
                  </span>
                ) : null}
                <button
                  className="btn ghost small"
                  onClick={() => void runPreflight()}
                  disabled={preflightBusy}
                >
                  重新检查
                </button>
              </div>
              {preflight?.checks.map((check) => (
                <div className={`check-row ${check.status}`} key={check.id}>
                  <span className="check-label">{check.label}</span>
                  <span className="check-detail">{check.detail}</span>
                </div>
              ))}
            </div>
            <div className="summary-grid">
              <div>
                <span className="muted small">时长</span>
                <strong>{planSummary.duration.toFixed(1)}s</strong>
              </div>
              <div>
                <span className="muted small">画幅</span>
                <strong>
                  {planSummary.width}×{planSummary.height}
                </strong>
              </div>
              <div>
                <span className="muted small">帧率</span>
                <strong>{planSummary.fps}</strong>
              </div>
            </div>
            <div className="search-row">
              <input
                className="input"
                value={name}
                placeholder="工程名"
                onChange={(e) => setName(e.target.value)}
              />
              <button
                className="btn primary"
                onClick={build}
                disabled={
                  buildJob.busy ||
                  preflightBusy ||
                  (preflight !== null && !preflight.ok)
                }
              >
                {buildJob.busy ? "构建中…" : "构建并导出"}
              </button>
            </div>
            <div className="search-row">
              <input
                className="input mono"
                value={savePath}
                placeholder="保存 IR 到…"
                onChange={(e) => setSavePath(e.target.value)}
                spellCheck={false}
              />
              <button className="btn ghost" onClick={save}>
                保存 IR
              </button>
            </div>
          </>
        ) : (
          <EmptyState title="当前没有 IR" hint="先在脚本页装配，或时间线页加载。" />
        )}
        {error && <pre className="error-box">{error}</pre>}
        <VideoPlayer src={buildUrl} label="构建结果" emptyHint="构建完成后在这里播放" />
        <JobPanel
          title="构建进度"
          job={buildJob.job}
          logs={buildJob.logs}
          result={buildJob.result}
          error={buildJob.error}
          onCancel={buildJob.cancel}
        />
      </section>
    </div>
  );
}

function formatTime(ts: number): string {
  const d = new Date(ts * 1000);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(
    d.getMinutes(),
  ).padStart(2, "0")}`;
}
