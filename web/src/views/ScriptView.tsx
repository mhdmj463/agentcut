import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { ScoreBars } from "../components/ScoreBars";
import { EmptyState, Field } from "../components/ui";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import type { RankReport } from "../types";

export function ScriptView() {
  const {
    scriptText,
    setScriptText,
    scriptDoc,
    setScriptDoc,
    queryPlan,
    setQueryPlan,
    rankReport,
    setRankReport,
    setPlan,
    setBasePlan,
    setPlanPath,
    setEditorTab,
    notify,
  } = useApp();

  const [scriptPath, setScriptPath] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const assembleJob = useJob();
  const job = assembleJob;

  useEffect(() => {
    if (!name && scriptDoc) setName(`script-cut-${Date.now().toString().slice(-5)}`);
  }, [scriptDoc, name]);

  const parse = async () => {
    setBusy("parse");
    try {
      const doc = scriptPath.trim()
        ? await api.parseScript({ path: scriptPath.trim() })
        : await api.parseScript({ text: scriptText });
      setScriptDoc(doc);
      setQueryPlan(null);
      setRankReport(null);
      notify(`解析出 ${doc.units.length} 个语义单元`, "success");
    } catch (e) {
      notify(String(e), "error");
    } finally {
      setBusy(null);
    }
  };

  const buildQuery = async () => {
    if (!scriptDoc) return;
    setBusy("query");
    try {
      const q = await api.buildQuery({ units: scriptDoc, maxCandidates: 8 });
      setQueryPlan(q);
      setRankReport(null);
      notify(`生成 ${q.units.length} 条检索意图`, "success");
    } catch (e) {
      notify(String(e), "error");
    } finally {
      setBusy(null);
    }
  };

  const rank = async () => {
    if (!queryPlan) return;
    setBusy("rank");
    try {
      const r = await api.rank({ plan: queryPlan, n: 10, top: 5 });
      setRankReport(r);
      notify("候选重排完成", "success");
    } catch (e) {
      notify(String(e), "error");
    } finally {
      setBusy(null);
    }
  };

  const assemble = async () => {
    if (!queryPlan) return;
    try {
      const snap = await api.assemble({
        plan: queryPlan,
        name: name.trim() || `script-cut-${Date.now().toString().slice(-5)}`,
        n: 12,
        captions: true,
        captionStyle: "lecture",
      });
      job.start(snap);
    } catch (e) {
      notify(String(e), "error");
    }
  };

  useEffect(() => {
    if (job.job?.status === "done" && job.result?.plan) {
      const plan = job.result.plan;
      setPlan(plan);
      setBasePlan(plan);
      setPlanPath("");
      notify(`装配完成：${plan.clips.length} 个片段`, "success");
      setEditorTab("timeline");
    }
  }, [job.job?.status, job.result, setPlan, setBasePlan, setPlanPath, setEditorTab, notify]);

  const missing = scriptDoc?.stats.missing || {};
  const missingText = Object.entries(missing)
    .filter(([, v]) => v > 0)
    .map(([k, v]) => `${k} ${v}`)
    .join(" · ");

  const rankedMap = useMemo(() => {
    const map = new Map<number, RankReport["units"][number]>();
    rankReport?.units.forEach((u) => map.set(u.unitId, u));
    return map;
  }, [rankReport]);

  return (
    <div className="view script">
      <div className="grid-2 script-top">
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>脚本文本</h2>
              <p>按句拆单元，抽主体 / 动作 / 场景 / 时间 / 地点 / 情绪</p>
            </div>
            <span className="pill muted">E4</span>
          </div>
          <textarea
            className="input textarea"
            value={scriptText}
            placeholder="把口播脚本粘贴到这里，或填下方文件路径…"
            onChange={(e) => setScriptText(e.target.value)}
          />
          <Field label="或读取文本文件">
            <input
              className="input mono"
              value={scriptPath}
              placeholder="examples\\script\\talk44.txt"
              onChange={(e) => setScriptPath(e.target.value)}
              spellCheck={false}
            />
          </Field>
          <div className="actions">
            <button
              className="btn primary"
              onClick={parse}
              disabled={busy !== null || (!scriptText.trim() && !scriptPath.trim())}
            >
              {busy === "parse" ? "解析中…" : "解析脚本"}
            </button>
            <button className="btn ghost" onClick={buildQuery} disabled={!scriptDoc || busy !== null}>
              生成检索意图
            </button>
            <button className="btn ghost" onClick={rank} disabled={!queryPlan || busy !== null}>
              {busy === "rank" ? "重排中…" : "候选重排"}
            </button>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>装配</h2>
              <p>检索 → 七项约束重排 → 时长填充 → 原声字幕</p>
            </div>
            <span className="pill muted">时间线</span>
          </div>
          <Field label="工程名">
            <input
              className="input"
              value={name}
              placeholder="script-cut"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <div className="summary-grid">
            <div>
              <span className="muted small">语义单元</span>
              <strong>{scriptDoc?.units.length ?? "—"}</strong>
            </div>
            <div>
              <span className="muted small">检索意图</span>
              <strong>{queryPlan?.units.length ?? "—"}</strong>
            </div>
            <div>
              <span className="muted small">候选</span>
              <strong>{rankReport?.units.length ?? "—"}</strong>
            </div>
          </div>
          {missingText && <p className="warn">抽取缺口：{missingText}</p>}
          <div className="actions">
            <button className="btn primary" onClick={assemble} disabled={!queryPlan || job.busy}>
              装配时间线
            </button>
            <button className="btn ghost" onClick={() => setEditorTab("library")}>
              去素材库
            </button>
          </div>
          <JobPanel
            title="装配进度"
            job={job.job}
            logs={job.logs}
            result={job.result}
            error={job.error}
            onCancel={job.cancel}
          />
        </section>
      </div>

      {scriptDoc && (
        <section className="panel flush">
          <div className="panel-head">
            <div>
              <h2>语义单元</h2>
              <p>来源 {scriptDoc.source || "内联文本"}</p>
            </div>
            <span className="pill muted">{scriptDoc.units.length} 条</span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>台词</th>
                  <th>主体</th>
                  <th>动作</th>
                  <th>场景</th>
                  <th>时间</th>
                  <th>地点</th>
                  <th>情绪</th>
                </tr>
              </thead>
              <tbody>
                {scriptDoc.units.map((u) => (
                  <tr key={u.id}>
                    <td className="mono">{u.id}</td>
                    <td>{u.text}</td>
                    <Cell v={u.subject} />
                    <Cell v={u.action} />
                    <Cell v={u.scene} />
                    <Cell v={u.time} />
                    <Cell v={u.place} />
                    <Cell v={u.emotion} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {queryPlan && (
        <section className="panel flush">
          <div className="panel-head">
            <div>
              <h2>检索意图</h2>
              <p>
                画幅 {queryPlan.project.aspect || `${queryPlan.project.width}×${queryPlan.project.height}`} ·
                每单元召回 {queryPlan.defaults?.maxCandidates ?? 8}
              </p>
            </div>
            <span className="pill muted">{queryPlan.units.length} 条</span>
          </div>
          <div className="query-grid">
            {queryPlan.units.map((q) => {
              const ranked = rankedMap.get(q.unitId);
              return (
                <article className="query-card" key={q.unitId}>
                  <header>
                    <span className="unit-no">#{q.unitId}</span>
                    <span className="pill muted">{q.shotSize}</span>
                    <span className="pill muted">{q.duration.toFixed(1)}s</span>
                    {q.emotion && <span className="pill soft">{q.emotion}</span>}
                  </header>
                  <p className="query-text">{q.text}</p>
                  <div className="keywords">
                    {q.keywords.map((k) => (
                      <span className="chip" key={k}>
                        {k}
                      </span>
                    ))}
                  </div>
                  <div className="query-query mono">{q.semanticQuery}</div>
                  <p className="muted small">{q.reason}</p>
                  {ranked && (
                    <div className="candidate-mini">
                      {ranked.candidates.slice(0, 3).map((c) => (
                        <div className="mini-row" key={c.shotId}>
                          <span className="mono">{c.total.toFixed(3)}</span>
                          <span className="ellipsis">{c.basename}</span>
                          <span className="muted small">{c.shotSize || "—"}</span>
                        </div>
                      ))}
                      {ranked.candidates[0] && (
                        <details>
                          <summary className="muted small">七项分数</summary>
                          <ScoreBars parts={ranked.candidates[0].parts} />
                        </details>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}

      {!scriptDoc && (
        <EmptyState
          title="从脚本开始"
          hint="粘贴一段口播稿，解析成语义单元，再生成检索意图。"
        />
      )}
    </div>
  );
}

function Cell({ v }: { v: string }) {
  return <td className={v ? "" : "muted"}>{v || "—"}</td>;
}
