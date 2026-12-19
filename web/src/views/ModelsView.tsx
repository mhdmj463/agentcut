import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { EmptyState } from "../components/ui";
import { desktop } from "../desktop";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import type { JobSnapshot, ModelsStatus } from "../types";

interface ConcatInfo {
  installed: boolean;
  binary: string;
  version: string;
  manifest: string;
  error: string;
}

type Doctor = Awaited<ReturnType<typeof api.doctor>>;
type Health = Awaited<ReturnType<typeof api.health>>;

export function ModelsView() {
  const { notify } = useApp();
  const [health, setHealth] = useState<Health | null>(null);
  const [doctor, setDoctor] = useState<Doctor | null>(null);
  const [status, setStatus] = useState<ModelsStatus | null>(null);
  const [musicDir, setMusicDir] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [concat, setConcat] = useState<ConcatInfo | null>(null);
  const [concatBusy, setConcatBusy] = useState(false);
  const [concatProgress, setConcatProgress] = useState<number | null>(null);
  const [concatMessage, setConcatMessage] = useState("");
  const job = useJob();

  const refresh = useCallback(async () => {
    setLoading(true);
    const results = await Promise.allSettled([
      api.health(),
      api.doctor(),
      api.models(),
    ]);
    if (results[0].status === "fulfilled") setHealth(results[0].value);
    if (results[1].status === "fulfilled") setDoctor(results[1].value);
    if (results[2].status === "fulfilled") setStatus(results[2].value);
    const failed = results.filter((r) => r.status === "rejected");
    setError(
      failed.length
        ? failed
            .map((r) => String((r as PromiseRejectedResult).reason))
            .join("；")
        : null,
    );
    setLoading(false);
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    void desktop?.concatStatus?.().then(setConcat).catch(() => undefined);
    return desktop?.onConcatProgress?.((payload) => {
      setConcatProgress(payload.progress ?? null);
      setConcatMessage(
        payload.message ||
          (payload.file ? `下载 ${payload.file}` : ""),
      );
    });
  }, []);

  useEffect(() => {
    if (!musicDir && status?.music.dir) setMusicDir(status.music.dir);
  }, [status, musicDir]);

  useEffect(() => {
    if (job.job?.status === "done") {
      setBusy(null);
      notify("任务完成", "success");
      void refresh();
    } else if (
      job.job?.status === "failed" ||
      job.job?.status === "cancelled" ||
      job.job?.status === "interrupted"
    ) {
      setBusy(null);
    }
  }, [job.job?.status, notify, refresh]);

  const run = async (key: string, starter: () => Promise<JobSnapshot>) => {
    setBusy(key);
    setError(null);
    try {
      job.start(await starter());
    } catch (e) {
      setBusy(null);
      setError(String(e));
    }
  };

  const downloadConcat = async () => {
    if (!desktop?.ensureConcat) return;
    setConcatBusy(true);
    setError(null);
    setConcatMessage("准备下载…");
    try {
      const result = await desktop.ensureConcat();
      if (result.ok) {
        notify("Concat 已就绪", "success");
        setConcat(await desktop.concatStatus?.() || null);
        await refresh();
      } else {
        setError(result.error || "Concat 下载失败");
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setConcatBusy(false);
      setConcatProgress(null);
    }
  };

  const models = status?.models || [];
  const missing = models.filter((m) => !m.installed).length;

  return (
    <div className="view models-view">
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>模型</h2>
            <p>
              {missing
                ? `${missing} 个模型未下载；首次加载会自动下载`
                : "模型均已就绪；可重新加载以刷新缓存"}
            </p>
          </div>
          <div className="actions">
            {loading && <span className="pill muted">读取中…</span>}
            <button className="btn ghost small" onClick={() => void refresh()}>
              刷新
            </button>
          </div>
        </div>
        {error && <pre className="error-box">{error}</pre>}
        <div className="model-table">
          <div className="model-row model-head">
            <span>模型</span>
            <span>状态</span>
            <span>大小</span>
            <span>路径</span>
            <span>操作</span>
          </div>
          {models.map((model) => (
            <div className="model-row" key={model.id}>
              <strong>{model.label}</strong>
              <span className={`pill ${model.installed ? "ok" : "warn"}`}>
                {model.installed ? "✓ 已下载" : "— 未下载"}
              </span>
              <span className="mono small">
                {model.installed
                  ? `${model.sizeMb} MB`
                  : `约 ${model.expectedMb} MB`}
              </span>
              <code className="ellipsis small" title={model.path || model.note}>
                {model.path || model.note}
              </code>
              <button
                className="btn ghost small"
                disabled={busy !== null}
                onClick={() => void run(`model:${model.id}`, () => api.ensureModel(model.id))}
              >
                {busy === `model:${model.id}`
                  ? "处理中…"
                  : model.installed
                    ? "重新加载"
                    : "下载并加载"}
              </button>
            </div>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>索引维护</h2>
            <p>
              {status
                ? `${status.library.media} 个素材 · ${status.library.shots} 个镜头 · 视觉向量 ${status.library.visualShots} 个镜头`
                : "读取素材库状态…"}
            </p>
          </div>
          <button
            className="btn primary small"
            disabled={busy !== null}
            onClick={() => void run("reindex", api.reindexLibrary)}
          >
            {busy === "reindex" ? "重建中…" : "重建索引"}
          </button>
        </div>
        <p className="muted small">
          重算镜头卡（景别/画质），补齐缺失的文本向量与视觉向量；不改动原始素材。
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>音乐目录</h2>
            <p>
              {status
                ? `已缓存 ${status.music.cachedTracks} 首，可用 ${status.music.usableTracks} 首`
                : "读取中…"}
            </p>
          </div>
          <span className={`pill ${status?.music.exists ? "ok" : "warn"}`}>
            {status?.music.exists ? "目录存在" : "目录不存在"}
          </span>
        </div>
        <div className="search-row">
          <input
            className="input mono"
            value={musicDir}
            placeholder="D:\\music"
            onChange={(e) => setMusicDir(e.target.value)}
            spellCheck={false}
          />
          <button
            className="btn"
            disabled={busy !== null || !musicDir.trim()}
            onClick={() =>
              void run("music", () => api.scanMusic({ dir: musicDir.trim() }))
            }
          >
            {busy === "music" ? "扫描中…" : "保存并扫描"}
          </button>
        </div>
        <p className="muted small">
          扫描目录顶层音频，记录时长与响度；一键出片未显式指定目录时会使用这里。
        </p>
      </section>

      <JobPanel
        title="模型 / 索引任务"
        job={job.job}
        logs={job.logs}
        result={job.result}
        error={job.error}
        onCancel={job.cancel}
      />

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>本机组件</h2>
            <p>运行环境与服务状态</p>
          </div>
        </div>
        <div className="model-table">
          <div className="model-row model-head">
            <span>组件</span>
            <span>状态</span>
            <span>版本 / 数量</span>
            <span>路径</span>
            <span>说明</span>
          </div>
          <div className="model-row">
            <strong>Concat</strong>
            <span className={`pill ${doctor || concat?.installed ? "ok" : "muted"}`}>
              {doctor || concat?.installed ? "✓ 就绪" : "— 未连接"}
            </span>
            <span className="mono small">
              {doctor
                ? `API ${doctor.apiVersion} · ${doctor.tools} 个工具`
                : concat?.version
                  ? `v${concat.version}`
                  : "—"}
            </span>
            <code className="ellipsis small"
              title={concat?.binary || doctor?.binary || health?.concat}>
              {concat?.binary || doctor?.binary || health?.concat || "—"}
            </code>
            <div>
              {desktop?.ensureConcat ? (
                <button
                  className="btn ghost small"
                  disabled={concatBusy}
                  onClick={() => void downloadConcat()}
                  title={concat?.error || concat?.manifest}
                >
                  {concatBusy
                    ? concatProgress != null
                      ? `下载 ${Math.round(concatProgress * 100)}%`
                      : "下载中…"
                    : concat?.installed
                      ? "校验 / 更新"
                      : "下载 Concat"}
                </button>
              ) : (
                <span className="muted small">桌面端可用</span>
              )}
              {concatMessage && (
                <div className="muted small">{concatMessage}</div>
              )}
            </div>
          </div>
          <div className="model-row">
            <strong>素材库</strong>
            <span className={`pill ${status && status.library.media > 0 ? "ok" : "muted"}`}>
              {status && status.library.media > 0 ? "✓ 就绪" : "— 空"}
            </span>
            <span className="mono small">
              {status
                ? `${status.library.media} 个素材 · ${status.library.shots} 个镜头`
                : "—"}
            </span>
            <code className="ellipsis small" title={health?.home}>
              {health?.home || "—"}
            </code>
            <span className="muted small">SQLite 存储，索引与关键帧在 home</span>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>质量门</h2>
            <p>自动工作流默认 strict；手动导出只做构建后回读校验</p>
          </div>
        </div>
        <div className="clip-detail">
          <div className="kv">
            <span>运行时模式</span>
            <code>strict / warn / off（环境变量 AGENTCUT_QUALITY_MODE）</code>
          </div>
          <div className="kv">
            <span>评测阈值</span>
            <span className="muted small">
              拆解、模仿、全自动三组指标见 docs/p2-15-imitation-eval.md
            </span>
          </div>
        </div>
      </section>

      {!loading && !health && !doctor && <EmptyState title="服务未连接" />}
    </div>
  );
}
