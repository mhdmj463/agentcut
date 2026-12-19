import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { VideoPlayer } from "../components/VideoPlayer";
import { EmptyState } from "../components/ui";
import { useJob } from "../hooks/useJob";
import type { JobSnapshot } from "../types";

const LABELS: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  done: "完成",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "已中断",
};

type Filter = "all" | "running" | "failed" | "interrupted" | "done";

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "全部" },
  { key: "running", label: "运行中" },
  { key: "failed", label: "失败" },
  { key: "interrupted", label: "已中断" },
  { key: "done", label: "已完成" },
];

function matches(job: JobSnapshot, filter: Filter): boolean {
  if (filter === "all") return true;
  if (filter === "running") {
    return job.status === "running" || job.status === "queued";
  }
  return job.status === filter;
}

export function TasksView() {
  const [jobs, setJobs] = useState<JobSnapshot[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [focus, setFocus] = useState<string | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const log = useJob();

  const refresh = useCallback(async () => {
    try {
      const r = await api.jobs();
      setJobs(r.jobs);
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 2500);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (log.result?.output) setVideoUrl(api.mediaUrl(log.result.output));
  }, [log.result]);

  const selectJob = (job: JobSnapshot) => {
    setFocus(job.id);
    setVideoUrl(null);
    log.start(job);
  };

  const cancel = async (job: JobSnapshot) => {
    try {
      await api.cancelJob(job.id);
      void refresh();
    } catch (e) {
      setError(String(e));
    }
  };

  const retry = async (job: JobSnapshot) => {
    try {
      const snap = await api.retryJob(job.id);
      await refresh();
      selectJob(snap);
    } catch (e) {
      setError(String(e));
    }
  };

  const cleanup = async () => {
    try {
      await api.cleanupJobs();
      await refresh();
    } catch (e) {
      setError(String(e));
    }
  };

  const visible = jobs.filter((job) => matches(job, filter));
  const running = jobs.filter((job) => matches(job, "running")).length;
  const focused = jobs.find((job) => job.id === focus) || null;

  return (
    <div className="view tasks-view">
      <section className="panel flush">
        <div className="panel-head">
          <div>
            <h2>任务中心</h2>
            <p>每 2.5 秒刷新；重启后中断任务可一键重试</p>
          </div>
          <div className="actions">
            <span className="pill ok">{running} 运行中</span>
            <button className="btn ghost small" onClick={() => void cleanup()}>
              清理已完成
            </button>
            <button className="btn ghost small" onClick={() => void refresh()}>
              刷新
            </button>
          </div>
        </div>

        <div className="filter-row">
          {FILTERS.map((item) => {
            const count = jobs.filter((job) => matches(job, item.key)).length;
            return (
              <button
                key={item.key}
                className={`filter-chip ${filter === item.key ? "active" : ""}`}
                onClick={() => setFilter(item.key)}
              >
                {item.label}
                <span>{count}</span>
              </button>
            );
          })}
        </div>

        {error && <pre className="error-box">{error}</pre>}

        <div className="task-list">
          {visible.map((job) => {
            const busy = job.status === "queued" || job.status === "running";
            const pct = Math.round((job.progress || 0) * 100);
            return (
              <div
                key={job.id}
                className={`task-row ${focus === job.id ? "active" : ""}`}
                onClick={() => selectJob(job)}
              >
                <span className={`status-dot ${job.status}`} />
                <div className="task-main">
                  <div className="task-title">
                    <strong>{job.kind}</strong>
                    <span className={`pill ${job.status}`}>
                      {LABELS[job.status] || job.status}
                    </span>
                  </div>
                  <div className="task-msg">{job.message || "等待开始"}</div>
                  <div className="progress">
                    <div className="progress-bar" style={{ width: `${pct}%` }} />
                  </div>
                </div>
                <div className="task-meta">
                  <span className="mono">{pct}%</span>
                  <span className="muted small mono">
                    {formatTime(job.createdAt)}
                  </span>
                </div>
                <div className="task-actions">
                  {busy && (
                    <button
                      className="btn ghost small"
                      onClick={(event) => {
                        event.stopPropagation();
                        void cancel(job);
                      }}
                    >
                      取消
                    </button>
                  )}
                  {job.retryable &&
                    (job.status === "interrupted" || job.status === "failed") && (
                      <button
                        className="btn primary small"
                        onClick={(event) => {
                          event.stopPropagation();
                          void retry(job);
                        }}
                      >
                        重试
                      </button>
                    )}
                  <button
                    className="btn ghost small"
                    onClick={(event) => {
                      event.stopPropagation();
                      selectJob(job);
                    }}
                  >
                    日志
                  </button>
                </div>
              </div>
            );
          })}
          {visible.length === 0 && (
            <EmptyState
              title="没有符合条件的任务"
              hint="在导出页构建，或在一键出片/索引后回来查看。"
            />
          )}
        </div>
      </section>

      {focus && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>任务详情</h2>
              <p className="mono">{focus}</p>
            </div>
          </div>
          <JobPanel
            title="任务进度"
            job={log.job || focused}
            logs={log.logs}
            result={log.result}
            error={log.error}
            onCancel={log.cancel}
          />
          <VideoPlayer
            src={videoUrl}
            label="任务成片"
            emptyHint="任务完成且产出成片后在这里播放"
          />
        </section>
      )}
    </div>
  );
}

function formatTime(ts: number): string {
  if (!ts) return "—";
  const d = new Date(ts * 1000);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(
    2,
    "0",
  )}:${String(d.getMinutes()).padStart(2, "0")}`;
}
