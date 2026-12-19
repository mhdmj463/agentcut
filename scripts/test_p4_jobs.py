"""P4-2 任务持久化与重试回归。

    python scripts/test_p4_jobs.py

覆盖：
  1. 前端任务中心重试/中断/清理的静态检查；
  2. JobManager 单元：运行中被杀 → 新实例恢复为 interrupted → 重试成功；
  3. HTTP：预置 running 任务 → 重启显示已中断 → 重试成功 → 清理；
  4. SSE：中断任务事件可立即回放并结束；
  5. `npm run build`（可用 AGENTCUT_SKIP_WEB_BUILD=1 跳过）。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TOKEN = "p4-2-test-token"

sys.path.insert(0, str(ROOT))

from agentcut.services.jobs import JobManager  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http(url: str, method: str = "GET", payload: dict | None = None,
         token: str | None = TOKEN) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json",
        **({"X-AgentCut-Token": token} if token else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8") or "{}")
        except json.JSONDecodeError:
            body = {}
        return exc.code, body


def http_text(url: str, token: str | None = TOKEN) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=(
        {"X-AgentCut-Token": token} if token else {}))
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.status, res.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "ignore")


def wait_job(base: str, job_id: str, timeout: float = 40.0) -> dict:
    started = time.time()
    last: dict = {}
    while time.time() - started < timeout:
        status, last = http(f"{base}/api/jobs/{job_id}")
        if status == 200 and last.get("status") in (
                "done", "failed", "cancelled", "interrupted"):
            return last
        time.sleep(0.25)
    return last


def test_frontend_static() -> None:
    print("\n[1] 任务中心与持久化接入")
    jobs = (ROOT / "agentcut" / "services" / "jobs.py").read_text(encoding="utf-8")
    app = (ROOT / "agentcut" / "server" / "app.py").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")
    tasks = (WEB / "src" / "views" / "TasksView.tsx").read_text(encoding="utf-8")
    use_job = (WEB / "src" / "hooks" / "useJob.ts").read_text(encoding="utf-8")
    types = (WEB / "src" / "types.ts").read_text(encoding="utf-8")
    css = (WEB / "src" / "styles.css").read_text(encoding="utf-8")

    check("持久化上限与参数上限",
          "JOB_PERSIST_KEEP" in jobs and "JOB_PARAMS_MAX" in jobs)
    check("中断状态", "interrupted" in jobs and "上次运行被中断" in jobs)
    check("可重试注册", "def register(" in jobs and "def retry(" in jobs)
    check("清理策略", "def cleanup(" in jobs)
    check("服务端 jobs.json",
          'library_home() / "jobs.json"' in app)
    check("服务端重试/清理接口",
          '/api/jobs/{job_id}/retry' in app and '/api/jobs/cleanup' in app)
    check("任务工厂注册", "register_builders" in app and "builders.update" in app)
    check("前端 api 重试", "retryJob:" in api and "cleanupJobs:" in api)
    check("任务中心重试按钮", "重试" in tasks and "已中断" in tasks)
    check("任务中心清理按钮", "清理已完成" in tasks)
    check("任务状态含 interrupted", '| "interrupted"' in types)
    check("SSE 处理中断事件", '"interrupted"' in use_job)
    check("中断样式", ".pill.interrupted" in css)


def test_manager(tmp: Path) -> None:
    print("\n[2] JobManager 崩溃恢复与重试")
    first = tmp / "manager-a.json"
    second = tmp / "manager-b.json"
    gate = threading.Event()
    started = threading.Event()

    def wait_builder(p: dict):
        def target(job):
            started.set()
            gate.wait(10)
            return {"ok": True, "input": p.get("x")}
        return target

    mgr = JobManager(state_path=first)
    mgr.register("test.wait", wait_builder)
    job = mgr.create("test.wait", wait_builder({"x": 1}), params={"x": 1})
    try:
        check("任务开始执行", started.wait(5))
        check("运行中状态", job.status == "running", job.status)
        check("首个实例已落盘", first.is_file())

        # 用文件快照模拟进程被杀：旧实例后续写入不会影响快照。
        shutil.copy(first, second)
        restarted = JobManager(state_path=second)
        restored = restarted.get(job.id)
        check("重启后找到任务", restored is not None)
        check("运行中标记为中断", restored.status == "interrupted",
              restored.status)
        check("中断提示可重试", "中断" in restored.message, restored.message)

        restarted.register(
            "test.wait",
            lambda p: (lambda j: {"ok": True, "x": p.get("x"),
                                  "output": "C:/tmp/out.mp4"}))
        check("中断任务可重试", restarted.can_retry(restored))
        new_job = restarted.retry(job.id)
        result = wait_manager_job(restarted, new_job.id)
        check("重试成功", result.status == "done", result.status)
        check("重试结果正确",
              result.result.get("output") == "C:/tmp/out.mp4",
              str(result.result))
        check("尝试次数递增", result.attempt == 2, str(result.attempt))
        check("完成的任务不显示可重试",
              restarted.snapshot(result)["retryable"] is False)

        third = JobManager(state_path=second)
        reloaded = third.get(new_job.id)
        check("完成状态跨重启保留", reloaded is not None
              and reloaded.status == "done", str(reloaded and reloaded.status))
        check("成片提示跨重启保留",
              reloaded is not None
              and (reloaded.result or {}).get("output") == "C:/tmp/out.mp4",
              str(reloaded and reloaded.result))
    finally:
        gate.set()


def wait_manager_job(mgr: JobManager, job_id: str,
                     timeout: float = 20.0):
    started = time.time()
    while time.time() - started < timeout:
        job = mgr.get(job_id)
        if job is not None and job.status in (
                "done", "failed", "cancelled", "interrupted"):
            return job
        time.sleep(0.05)
    return mgr.get(job_id)


def seed_crashed_job(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    now = time.time()
    doc = {
        "version": 1,
        "savedAt": now,
        "jobs": [{
            "id": "crashed1",
            "kind": "library.cards",
            "status": "running",
            "progress": 0.4,
            "message": "刷新镜头卡",
            "createdAt": now - 5,
            "startedAt": now - 4,
            "finishedAt": None,
            "error": None,
            "params": {},
            "attempt": 1,
            "retryOf": None,
            "resultHint": None,
        }],
    }
    (home / "jobs.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def start_server(home: Path, port: int) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(home), "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN],
        cwd=str(ROOT), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, text=True)


def wait_health(base: str, timeout: float = 25.0) -> None:
    started = time.time()
    while time.time() - started < timeout:
        try:
            if http(base + "/api/health")[0] == 200:
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_http(tmp: Path) -> None:
    print("\n[3] HTTP 重启恢复、重试、清理与 SSE")
    home = tmp / "http-home"
    seed_crashed_job(home)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = start_server(home, port)
    try:
        wait_health(base)

        status, listed = http(base + "/api/jobs")
        crashed = next((j for j in listed["jobs"]
                        if j["id"] == "crashed1"), None)
        check("重启后列出中断任务", crashed is not None, str(listed))
        check("状态为已中断", crashed["status"] == "interrupted",
              str(crashed and crashed["status"]))
        check("中断任务可重试", crashed["retryable"] is True)

        status, body = http_text(base + "/api/jobs/crashed1/events")
        check("SSE 立即回放中断事件",
              status == 200 and "event: interrupted" in body, body[:200])

        status, retried = http(base + "/api/jobs/crashed1/retry", "POST")
        check("重试返回新任务", status == 200 and retried["id"] != "crashed1",
              str(retried))
        check("重试任务记录来源", retried["retryOf"] == "crashed1")
        done = wait_job(base, retried["id"])
        check("重试任务完成", done.get("status") == "done", str(done))
        check("重试次数递增", done.get("attempt") == 2, str(done.get("attempt")))

        status, old = http(base + "/api/jobs/crashed1")
        check("原中断任务保留", old["status"] == "interrupted"
              and old["retryable"] is True, str(old))

        status, _ = http(base + "/api/jobs/nope/retry", "POST")
        check("重试不存在任务返回 404", status == 404, str(status))

        status, cleaned = http(base + "/api/jobs/cleanup", "POST")
        check("清理已完成任务", status == 200 and cleaned["removed"] >= 1,
              str(cleaned))
        ids = {j["id"] for j in cleaned["jobs"]}
        check("清理后保留中断任务", "crashed1" in ids, str(ids))
        check("清理后移除完成任务", retried["id"] not in ids, str(ids))

        raw = (home / "jobs.json").read_text(encoding="utf-8")
        check("清理结果已落盘",
              "crashed1" in raw and retried["id"] not in raw)
    finally:
        stop_server(proc)
    check("服务已退出", proc.poll() is not None)

    # 再次重启，确认中断状态仍在。
    port2 = free_port()
    base2 = f"http://127.0.0.1:{port2}"
    proc2 = start_server(home, port2)
    try:
        wait_health(base2)
        status, listed = http(base2 + "/api/jobs")
        ids = {j["id"]: j for j in listed["jobs"]}
        check("二次重启仍显示中断", ids.get("crashed1", {}).get("status")
              == "interrupted", str(ids.keys()))
    finally:
        stop_server(proc2)


def test_build() -> None:
    print("\n[4] TypeScript 与 Vite 构建")
    if os.environ.get("AGENTCUT_SKIP_WEB_BUILD") == "1":
        print("  - AGENTCUT_SKIP_WEB_BUILD=1，跳过")
        return
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        print("  - 未安装 npm，跳过")
        return
    result = subprocess.run(
        f'"{npm}" run build', cwd=str(WEB), shell=True,
        capture_output=True, text=True, timeout=300)
    output = result.stdout + result.stderr
    check("npm run build 退出码 0", result.returncode == 0, output[-1500:])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p42-"))
    try:
        test_frontend_static()
        test_manager(tmp)
        test_http(tmp)
        test_build()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
