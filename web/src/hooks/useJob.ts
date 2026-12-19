import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { JobSnapshot } from "../types";

function parseMessage(e: MessageEvent): any {
  try {
    return JSON.parse(e.data);
  } catch {
    return e.data;
  }
}

export function useJob() {
  const [job, setJob] = useState<JobSnapshot | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const esRef = useRef<EventSource | null>(null);

  const close = useCallback(() => {
    esRef.current?.close();
    esRef.current = null;
  }, []);

  const start = useCallback(
    (initial: JobSnapshot) => {
      close();
      setJob(initial);
      setLogs([]);
      setResult(null);
      setError(null);

      const es = new EventSource(api.eventsUrl(initial.id));
      esRef.current = es;

      es.addEventListener("snapshot", (e) => {
        const data = parseMessage(e as MessageEvent);
        setJob((prev) => ({ ...(prev as JobSnapshot), ...data }));
      });
      es.addEventListener("log", (e) => {
        const data = parseMessage(e as MessageEvent);
        setLogs((prev) => [...prev.slice(-250), data.message]);
        setJob((prev) => (prev ? { ...prev, progress: data.progress ?? prev.progress } : prev));
      });
      es.addEventListener("progress", (e) => {
        const data = parseMessage(e as MessageEvent);
        setJob((prev) => (prev ? { ...prev, progress: data.progress, message: data.message } : prev));
      });
      es.addEventListener("done", (e) => {
        const data = parseMessage(e as MessageEvent);
        setResult(data.result);
        if (data.job) setJob(data.job);
        close();
      });
      es.addEventListener("error", (e) => {
        const data = parseMessage(e as MessageEvent);
        if (data && data.error) {
          setError(data.error);
          if (data.job) setJob(data.job);
        } else {
          setJob((prev) => (prev ? { ...prev, status: "failed", error: "SSE 连接中断" } : prev));
        }
        close();
      });
      es.addEventListener("cancelled", (e) => {
        const data = parseMessage(e as MessageEvent);
        if (data?.job) setJob(data.job);
        close();
      });
      es.addEventListener("interrupted", (e) => {
        const data = parseMessage(e as MessageEvent);
        if (data?.job) setJob(data.job);
        close();
      });
    },
    [close],
  );

  const cancel = useCallback(async () => {
    if (!job) return;
    try {
      const snap = await api.cancelJob(job.id);
      setJob(snap);
    } catch (e) {
      setError(String(e));
    }
  }, [job]);

  useEffect(() => close, [close]);

  const reset = useCallback(() => {
    close();
    setJob(null);
    setLogs([]);
    setResult(null);
    setError(null);
  }, [close]);

  const busy = job?.status === "queued" || job?.status === "running";
  return { job, logs, result, error, busy, start, cancel, reset };
}
