"""长任务、进度事件与跨重启持久化。

索引、转写、装配、导出都可能跑几十秒到几分钟。服务层用后台线程执行，
每个任务维护一份可回放事件流，HTTP 通过 SSE 消费；CLI 可直接 await 结果。

P4-2 持久化：
  · 任务状态写入 `<素材库 home>/jobs.json`（原子替换）；
  · 进程被杀后，下次启动把 queued/running 标为 interrupted；
  · 通过 `register(kind, builder)` 注册可重试的任务类型，`retry()` 用
    持久化的参数创建新任务；
  · 只保留最近 100 条；参数超过 256 KB 时不落盘（仍可运行，但不可重试）。

约束：
  · 任务结果必须可 JSON 序列化；
  · 取消通过 JobCancelled 中断，服务层在每次 log 时检查；
  · 事件只留最近 1000 条，避免长任务吃内存。
"""

from __future__ import annotations

import copy
import json
import os
import queue
import threading
import time
import traceback
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable

TERMINAL = ("done", "failed", "cancelled", "interrupted")
JOB_PERSIST_VERSION = 1
JOB_PERSIST_KEEP = 100
JOB_PARAMS_MAX = 256 * 1024
_RESULT_HINT_KEYS = (
    "output", "folder", "project", "path", "out", "report", "name", "package",
)


class JobCancelled(BaseException):
    """用户取消。故意继承 BaseException，避免被业务层 `except Exception` 吞掉。"""


def _result_hint(result: Any) -> dict | None:
    """只保留成片/工程路径等少量标量，供重启后任务卡片回放。"""
    if not isinstance(result, dict):
        return None
    hint = {
        key: result[key] for key in _RESULT_HINT_KEYS
        if isinstance(result.get(key), (str, int, float))
    }
    return hint or None


class Job:
    def __init__(self, kind: str, params: dict | None = None,
                 attempt: int = 1, retry_of: str | None = None,
                 job_id: str | None = None,
                 on_change: Callable[["Job"], None] | None = None):
        self.id = job_id or uuid.uuid4().hex[:12]
        self.kind = kind
        self.status = "queued"
        self.created_at = time.time()
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.progress = 0.0
        self.message = ""
        self.result: Any = None
        self.error: str | None = None
        self.params = params
        self.attempt = attempt
        self.retry_of = retry_of
        self.cancel_event = threading.Event()
        self._events: deque[dict] = deque(maxlen=1000)
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._on_change = on_change

    # ------------------------------------------------------------ 状态

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message": self.message,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "error": self.error,
            "attempt": self.attempt,
            "retryOf": self.retry_of,
        }

    def _publish(self, event: dict) -> None:
        with self._lock:
            self._events.append(event)
            subs = list(self._subs)
        for q in subs:
            q.put(event)

    def emit(self, name: str, data: Any) -> None:
        self._publish({"event": name, "data": data, "time": time.time()})

    def log(self, message: str, progress: float | None = None) -> None:
        if self.cancel_event.is_set():
            raise JobCancelled()
        self.message = message
        if progress is not None:
            self.progress = max(0.0, min(1.0, float(progress)))
        self.emit("log", {"message": message, "progress": self.progress})

    def set_progress(self, progress: float, message: str | None = None) -> None:
        self.progress = max(0.0, min(1.0, float(progress)))
        if message:
            self.message = message
        self.emit("progress", {"progress": self.progress,
                               "message": self.message})

    def cancel(self) -> None:
        if self.status in TERMINAL:
            return
        self.cancel_event.set()
        self.message = "取消中…"

    def _changed(self) -> None:
        if self._on_change is not None:
            try:
                self._on_change(self)
            except OSError:
                pass  # 状态已更新；落盘失败不应让任务失败

    def _start(self) -> None:
        self.status = "running"
        self.started_at = time.time()
        self.emit("snapshot", self.snapshot())
        self._changed()

    def finish(self, result: Any) -> None:
        self.result = result
        self.status = "done"
        self.progress = 1.0
        self.finished_at = time.time()
        self.emit("done", {"result": result, "job": self.snapshot()})
        self._changed()

    def fail(self, error: str) -> None:
        self.error = error
        self.status = "failed"
        self.finished_at = time.time()
        self.emit("error", {"error": error, "job": self.snapshot()})
        self._changed()

    def cancelled(self) -> None:
        self.status = "cancelled"
        self.finished_at = time.time()
        self.emit("cancelled", {"job": self.snapshot()})
        self._changed()

    # ------------------------------------------------------------ 订阅

    def subscribe(self) -> tuple[queue.Queue, list[dict]]:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self._lock:
            backlog = list(self._events)
            self._subs.append(q)
        return q, backlog

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    # ------------------------------------------------------------ 恢复

    @classmethod
    def from_record(cls, record: dict) -> "Job":
        """从 jobs.json 恢复；中断状态会补一条可回放的终止事件。"""
        job = cls(
            str(record.get("kind") or "unknown"),
            params=record.get("params"),
            attempt=int(record.get("attempt") or 1),
            retry_of=record.get("retryOf"),
            job_id=record.get("id"),
        )
        job.created_at = float(record.get("createdAt") or time.time())
        job.started_at = record.get("startedAt")
        job.finished_at = record.get("finishedAt")
        job.progress = float(record.get("progress") or 0.0)
        job.message = str(record.get("message") or "")
        job.status = str(record.get("status") or "queued")
        job.error = record.get("error")

        if job.status in ("queued", "running"):
            job.status = "interrupted"
            job.message = "上次运行被中断，可重试"
            job.finished_at = time.time()
            job.error = None
            job._seed("interrupted", {"job": job.snapshot()})
        elif job.status == "done":
            job.result = record.get("resultHint")
            job.progress = 1.0
            job._seed("done", {"result": job.result, "job": job.snapshot()})
        elif job.status == "failed":
            job._seed("error", {"error": job.error or "任务失败",
                                "job": job.snapshot()})
        elif job.status == "cancelled":
            job._seed("cancelled", {"job": job.snapshot()})
        else:
            job.status = "interrupted"
            job.message = "未知任务状态，已标记中断"
            job._seed("interrupted", {"job": job.snapshot()})
        return job

    def _seed(self, event: str, data: Any) -> None:
        self._events.append({"event": event, "data": data, "time": time.time()})

    def to_record(self) -> dict:
        params = self.params
        if params is not None:
            try:
                blob = json.dumps(params, ensure_ascii=False)
            except (TypeError, ValueError):
                params = None
            else:
                if len(blob) > JOB_PARAMS_MAX:
                    params = None
        hint = _result_hint(self.result) if self.status == "done" else None
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message": self.message,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "error": self.error,
            "params": params,
            "attempt": self.attempt,
            "retryOf": self.retry_of,
            "resultHint": hint,
        }


class JobManager:
    """内存任务表 + 可选 jobs.json 持久化。"""

    def __init__(self, state_path: str | Path | None = None,
                 keep: int = JOB_PERSIST_KEEP) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._builders: dict[str, Callable[[dict], Callable[[Job], Any]]] = {}
        self.state_path = Path(state_path) if state_path else None
        self.keep = max(1, int(keep))
        self._load()

    # ------------------------------------------------------------ 注册 / 查询

    def register(self, kind: str,
                 builder: Callable[[dict], Callable[[Job], Any]]) -> None:
        """注册任务类型 → 目标工厂，供重启后重试。"""
        self._builders[kind] = builder

    def can_retry(self, job: Job) -> bool:
        return (
            job.params is not None
            and job.kind in self._builders
            and job.status in ("failed", "interrupted")
        )

    def snapshot(self, job: Job) -> dict:
        return {**job.snapshot(), "retryable": self.can_retry(job)}

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, limit: int = 50) -> list[dict]:
        with self._lock:
            jobs = sorted(self._jobs.values(),
                          key=lambda j: j.created_at, reverse=True)
        return [self.snapshot(j) for j in jobs[:limit]]

    # ------------------------------------------------------------ 创建 / 重试

    def create(self, kind: str, target: Callable[[Job], Any],
               params: dict | None = None, retry_of: str | None = None,
               attempt: int = 1) -> Job:
        job = Job(kind, params=params, attempt=attempt, retry_of=retry_of,
                  on_change=self._on_job_change)
        with self._lock:
            self._jobs[job.id] = job
        self._persist()
        t = threading.Thread(target=self._run, args=(job, target),
                             name=f"agentcut-job-{job.id}", daemon=True)
        t.start()
        return job

    def retry(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job is None:
            raise KeyError(f"任务不存在：{job_id}")
        if job.status in ("queued", "running"):
            raise ValueError("任务仍在运行，不能重试")
        if job.params is None:
            raise ValueError("该任务缺少可重试参数（可能过大或未记录）")
        builder = self._builders.get(job.kind)
        if builder is None:
            raise ValueError(f"该任务类型不支持重试：{job.kind}")
        target = builder(copy.deepcopy(job.params))
        return self.create(job.kind, target, params=job.params,
                           retry_of=job.id, attempt=(job.attempt or 1) + 1)

    def cleanup(self) -> int:
        """清理已结束且无需重试的任务，保留 interrupted。"""
        with self._lock:
            stale = [
                job_id for job_id, job in self._jobs.items()
                if job.status in ("done", "failed", "cancelled")
            ]
            for job_id in stale:
                self._jobs.pop(job_id, None)
        self._persist()
        return len(stale)

    # ------------------------------------------------------------ 执行

    def _run(self, job: Job, target: Callable[[Job], Any]) -> None:
        job._start()
        try:
            result = target(job)
        except JobCancelled:
            job.cancelled()
        except Exception as e:  # noqa: BLE001 - 任务边界必须兜住
            job.fail(f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
        else:
            if job.cancel_event.is_set():
                job.cancelled()
            else:
                job.finish(result)

    # ------------------------------------------------------------ 持久化

    def _on_job_change(self, _job: Job) -> None:
        self._persist()

    def _load(self) -> None:
        if self.state_path is None or not self.state_path.is_file():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return
        records = raw.get("jobs") if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            return
        changed = False
        for record in records:
            if not isinstance(record, dict) or not record.get("id"):
                continue
            try:
                job = Job.from_record(record)
            except (TypeError, ValueError):
                continue
            self._jobs[job.id] = job
            if job.status == "interrupted" and record.get("status") != "interrupted":
                changed = True
        if changed:
            self._persist()

    def _persist(self) -> None:
        if self.state_path is None:
            return
        with self._lock:
            jobs = sorted(self._jobs.values(),
                          key=lambda j: j.created_at, reverse=True)
            records = [job.to_record() for job in jobs[:self.keep]]
        doc = {
            "version": JOB_PERSIST_VERSION,
            "savedAt": time.time(),
            "jobs": records,
        }
        text = json.dumps(doc, ensure_ascii=False, indent=2)
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_name(
                f".{self.state_path.name}.{os.getpid()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            return


def job_log(job: Job):
    """把 Job 适配成服务层 log 回调。"""
    def log(message: str, progress: float | None = None) -> None:
        job.log(message, progress=progress)
    return log


__all__ = ["Job", "JobManager", "JobCancelled", "TERMINAL", "job_log",
           "JOB_PERSIST_KEEP", "JOB_PARAMS_MAX"]
