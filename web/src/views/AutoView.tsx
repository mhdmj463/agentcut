/**
 * AI 出片向导（P4-8）。
 *
 * 之前 AI 能力散在编辑器四个标签与命令行里，新用户找不到入口。这一页按
 * 「你手上有什么」分三条路：
 *
 *   · 我有口播视频：/api/cut/analyze 先给建议删除区间，确认后
 *     /api/cut/run 出工程并导出（转写 → 去口误/停顿 → 字幕 → 初剪）；
 *   · 我有口播稿：转到编辑器的脚本页，那里是「解析 → 检索 → 装配」的完整流程；
 *   · 我有参考片：界面还没接，先把命令行用法摆在这里，不假装有按钮。
 */

import { useCallback, useState } from "react";
import { api } from "../api";
import { desktop } from "../desktop";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import type { AutoMode } from "../store";

const MODES: { key: AutoMode; label: string; hint: string }[] = [
  { key: "voice", label: "我有口播视频", hint: "转写 → 删口误与停顿 → 字幕 → 初剪" },
  { key: "script", label: "我有口播稿", hint: "按稿子从素材库里挑画面" },
  { key: "reference", label: "我有参考片", hint: "拆结构节奏，再套到自己的素材上" },
];

interface Analysis {
  duration?: number;
  speechSeconds?: number;
  removedSeconds?: number;
  cutRatio?: number;
  outDuration?: number;
  cuts?: { id: string; tIn: number; tOut: number; duration: number; kind: string; reason: string; confidence: number }[];
}

function fmt(value: number | undefined, unit = "s"): string {
  if (typeof value !== "number") return "-";
  return `${value.toFixed(1)}${unit}`;
}

export function AutoView() {
  const { autoMode, setAutoMode, setView, setEditorTab, setPendingProject, notify } =
    useApp();
  const analyze = useJob();
  const run = useJob();
  const [media, setMedia] = useState("");
  const [fillers, setFillers] = useState(true);
  const [repetition, setRepetition] = useState(true);
  const [captions, setCaptions] = useState(true);
  const [force, setForce] = useState(false);

  const analysis = (analyze.result?.analysis || null) as Analysis | null;
  const runResult = run.result || null;

  const pickVideo = useCallback(async () => {
    if (typeof desktop?.projectDialog !== "function") {
      notify("浏览器预览无法选择文件，请直接粘贴视频路径", "info");
      return;
    }
    const picked = await desktop.projectDialog("mediaFile");
    if (picked) setMedia(picked);
  }, [notify]);

  const startAnalyze = useCallback(async () => {
    if (!media.trim()) {
      notify("先选择或粘贴口播视频路径", "error");
      return;
    }
    try {
      const job = await api.cutAnalyze({
        media: media.trim(),
        style: "lecture",
        fillers,
        repetition,
        captions,
      });
      analyze.start(job);
    } catch (e) {
      notify(`分析失败：${e}`, "error");
    }
  }, [analyze, captions, fillers, media, notify, repetition]);

  const startRun = useCallback(async () => {
    if (!media.trim()) return;
    try {
      const job = await api.cutRun({
        media: media.trim(),
        style: "lecture",
        fillers,
        repetition,
        captions,
        force,
      });
      run.start(job);
    } catch (e) {
      notify(`生成失败：${e}`, "error");
    }
  }, [captions, fillers, force, media, notify, repetition, run]);

  const openTimeline = useCallback(async () => {
    const pkg = runResult?.build?.project || runResult?.build?.folder;
    if (!pkg) return;
    try {
      const opened = await api.projectOpen(pkg);
      setPendingProject(opened);
      setEditorTab("timeline");
      setView("editor");
    } catch (e) {
      notify(`打开工程失败：${e}`, "error");
    }
  }, [notify, runResult, setEditorTab, setPendingProject, setView]);

  return (
    <div className="view">
      <section className="home-hero">
        <div className="home-hero-text">
          <span className="home-eyebrow">AI 出片</span>
          <h2>先说你手上有什么，剩下的交给流水线</h2>
          <p>
            全程本机完成：不上传素材、不做生成式画面。三条路都产出可继续精修的
            时间线，不满意可以在编辑器里逐段改。
          </p>
        </div>
      </section>

      <div className="filter-row">
        {MODES.map((m) => (
          <button
            key={m.key}
            className={`filter-chip${autoMode === m.key ? " active" : ""}`}
            onClick={() => setAutoMode(m.key)}
            title={m.hint}
          >
            {m.label}
          </button>
        ))}
      </div>

      {autoMode === "voice" && (
        <section className="panel">
          <h3>口播视频 → 初剪</h3>
          <p className="field-hint">
            第一步只做分析：转写、找出可删的口误/长停顿/重复句，不会改动你的文件。
            确认后再生成工程并导出。
          </p>

          <div className="form-row">
            <div className="field">
              <span className="field-label">口播视频</span>
              <input
                className="input"
                value={media}
                placeholder="C:\videos\talk.mp4"
                onChange={(e) => setMedia(e.target.value)}
              />
            </div>
            <button className="btn ghost" onClick={() => void pickVideo()}>
              选择文件…
            </button>
          </div>

          <div className="check-row">
            <label className="check">
              <input
                type="checkbox"
                checked={fillers}
                onChange={(e) => setFillers(e.target.checked)}
              />
              删除口头禅（嗯、那个…）
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={repetition}
                onChange={(e) => setRepetition(e.target.checked)}
              />
              删除重复句
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={captions}
                onChange={(e) => setCaptions(e.target.checked)}
              />
              生成字幕
            </label>
          </div>

          <div className="actions">
            <button
              className="btn primary"
              onClick={() => void startAnalyze()}
              disabled={analyze.busy || run.busy}
            >
              {analyze.busy ? "分析中…" : "先看能删掉哪些"}
            </button>
            {analysis && (
              <button
                className="btn primary"
                onClick={() => void startRun()}
                disabled={run.busy}
              >
                {run.busy ? "生成中…" : "确认，生成初剪"}
              </button>
            )}
            {(analyze.busy || run.busy) && (
              <button
                className="btn ghost"
                onClick={() => void (analyze.busy ? analyze.cancel() : run.cancel())}
              >
                取消
              </button>
            )}
          </div>

          {analyze.job?.message && <p className="field-hint">{analyze.job.message}</p>}
          {analyze.error && <div className="error-box">{analyze.error}</div>}

          {analysis && (
            <div className="check-row">
              <span className="check-row ok">
                原片 {fmt(analysis.duration)}｜有效语音 {fmt(analysis.speechSeconds)}｜
                可删 {fmt(analysis.removedSeconds)}（{Math.round((analysis.cutRatio || 0) * 100)}%）｜
                预计成片 {fmt(analysis.outDuration)}
              </span>
            </div>
          )}

          {analysis?.cuts?.length ? (
            <ul className="diff-list">
              {analysis.cuts.slice(0, 12).map((c) => (
                <li key={c.id} className="diff-item">
                  <span className="diff-reason">
                    {c.tIn.toFixed(1)}s–{c.tOut.toFixed(1)}s · {c.kind} · {c.reason}
                  </span>
                  <span className="diff-text">
                    置信度 {Math.round(c.confidence * 100)}%
                  </span>
                </li>
              ))}
            </ul>
          ) : null}

          {(analysis?.cutRatio || 0) > 0.4 && (
            <label className="check">
              <input
                type="checkbox"
                checked={force}
                onChange={(e) => setForce(e.target.checked)}
              />
              删除比例超过 40%，我确认继续
            </label>
          )}

          {run.error && <div className="error-box">{run.error}</div>}
          {run.job?.message && <p className="field-hint">{run.job.message}</p>}
          {runResult && (
            <div className="actions">
              <span className="check-row ok">初剪已生成</span>
              <button className="btn primary" onClick={() => void openTimeline()}>
                在时间线里继续改
              </button>
            </div>
          )}
        </section>
      )}

      {autoMode === "script" && (
        <section className="panel">
          <h3>口播稿 → 用素材库拼片</h3>
          <p className="field-hint">
            这条路的完整流程在编辑器的「脚本」页：粘贴稿子 → 解析成句级单元 →
            从已索引素材里检索 → 装配成时间线。素材还没索引的话先去「素材库」建索引。
          </p>
          <div className="actions">
            <button
              className="btn primary"
              onClick={() => {
                setEditorTab("script");
                setView("editor");
              }}
            >
              去脚本页
            </button>
            <button
              className="btn ghost"
              onClick={() => {
                setEditorTab("library");
                setView("editor");
              }}
            >
              先去索引素材
            </button>
          </div>
        </section>
      )}

      {autoMode === "reference" && (
        <section className="panel">
          <h3>参考片 → 拆解再套用</h3>
          <div className="error-box">
            界面还没接入这条流水线（拆解 / 模仿 / 映射 / 全自动目前只有命令行）。
            先把命令摆在这里，不做假按钮。
          </div>
          <pre className="code-block">{`python -m agentcut reference <参考视频>              # 拆解结构与节奏
python -m agentcut imitate <profile.json> --out plan.json
python -m agentcut map plan.json --out ir.json
python -m agentcut auto <参考视频> --topic "我的主题"   # 一条命令走完`}</pre>
          <p className="field-hint">
            拆解只提取结构、节奏、字幕样式与配乐情绪的约束，画面和台词仍来自你自己的
            素材与脚本，不复刻参考片内容。
          </p>
        </section>
      )}
    </div>
  );
}
