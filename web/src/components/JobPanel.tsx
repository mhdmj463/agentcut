import { useEffect, useRef } from "react";
import type { JobSnapshot } from "../types";

const LABELS: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  done: "完成",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "已中断",
};

export function JobPanel({
  job,
  logs,
  result,
  error,
  onCancel,
  title = "任务进度",
}: {
  job: JobSnapshot | null;
  logs: string[];
  result: any;
  error: string | null;
  onCancel?: () => void;
  title?: string;
}) {
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [logs.length]);

  if (!job) return null;
  const busy = job.status === "queued" || job.status === "running";
  const pct = Math.round((job.progress || 0) * 100);

  return (
    <div className={`job-panel ${job.status}`}>
      <div className="job-head">
        <div className="job-title">
          <span className={`status-dot ${job.status}`} />
          <strong>{title}</strong>
          <span className="muted small">{job.kind}</span>
        </div>
        <div className="job-actions">
          <span className={`pill ${job.status}`}>{LABELS[job.status] || job.status}</span>
          {busy && onCancel && (
            <button className="btn ghost small" onClick={onCancel}>
              取消
            </button>
          )}
        </div>
      </div>

      <div className="progress">
        <div className="progress-bar" style={{ width: `${pct}%` }} />
      </div>
      <div className="job-message">
        <span>{job.message || "等待开始"}</span>
        <span className="mono">{pct}%</span>
      </div>

      {logs.length > 0 && (
        <div className="log" ref={logRef}>
          {logs.map((line, i) => (
            <div key={i} className="log-line">
              {line}
            </div>
          ))}
        </div>
      )}

      {error && <pre className="error-box">{error}</pre>}
      {result && !busy && (
        <details className="result-box" open>
          <summary>结果</summary>
          {result.output && (
            <div className="kv">
              <span>成片</span>
              <code>{result.output}</code>
            </div>
          )}
          {result.folder && (
            <div className="kv">
              <span>工程</span>
              <code>{result.folder}</code>
            </div>
          )}
          {typeof result.ok === "boolean" && (
            <div className="kv">
              <span>校验</span>
              <span>{result.ok ? "通过" : `未通过 ${result.issues?.length || 0} 项`}</span>
            </div>
          )}
          <details>
            <summary className="muted small">原始结果</summary>
            <pre>{JSON.stringify(result, null, 2)}</pre>
          </details>
        </details>
      )}
    </div>
  );
}
