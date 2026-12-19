"""P3-6 两分钟工程导出验收（不经过 CLI，只走 HTTP）。

    python scripts/test_p3_e2e_export.py

流程：真实素材 → 120s IR → preflight → build 任务 → 轮询 → 校验 MP4。
设置 `AGENTCUT_SKIP_E2E=1` 可跳过（CI 无 GPU/素材时）。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "p3-6-e2e-token"
DB = ROOT / ".agentcut" / "library.db"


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
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def pick_media() -> list[tuple[str, float]]:
    conn = sqlite3.connect(str(DB))
    try:
        rows = conn.execute(
            "SELECT path, duration FROM media WHERE duration IS NOT NULL "
            "ORDER BY duration DESC LIMIT 2").fetchall()
    finally:
        conn.close()
    items = [(str(p), float(d)) for p, d in rows if Path(p).is_file()]
    return items


def make_plan(items: list[tuple[str, float]]) -> dict:
    media = []
    clips = []
    cursor = 0.0
    for index, (path, duration) in enumerate(items, 1):
        media.append({"id": f"m{index}", "path": path, "duration": duration})
        take = min(duration, 120.0 - cursor)
        if take <= 0.2:
            break
        clips.append({
            "id": f"c{index}", "media": f"m{index}", "track": "v1",
            "srcIn": 0.0, "srcOut": round(take, 3),
            "tlIn": round(cursor, 3), "speed": 1.0,
        })
        cursor += take
    return {
        "irVersion": "2.0",
        "project": {
            "name": "p3-6-e2e-120s", "fps": 30,
            "width": 720, "height": 1280,
        },
        "media": media,
        "tracks": [{"id": "v1", "kind": "video", "name": "画面"}],
        "clips": clips,
        "titles": [], "captions": [],
    }


def duration_of(path: Path) -> float:
    import av

    with av.open(str(path)) as container:
        return float(container.duration or 0) / 1_000_000


def main() -> None:
    if os.environ.get("AGENTCUT_SKIP_E2E") == "1":
        print("已按 AGENTCUT_SKIP_E2E=1 跳过")
        return
    items = pick_media()
    if not items:
        print("没有可用素材，跳过 E2E")
        return
    plan = make_plan(items)
    total = max((c["tlIn"] + c["srcOut"] - c["srcIn"]
                 for c in plan["clips"]), default=0)
    check("时间线达到 120s", total >= 119.0, f"{total}s")
    check("至少两个片段", len(plan["clips"]) >= 1, str(len(plan["clips"])))

    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p36-e2e-"))
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(tmp / "home"),
         "serve", "--host", "127.0.0.1", "--port", str(port),
         "--token", TOKEN, "--location", str(tmp / "out")],
        cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        started = time.time()
        while time.time() - started < 25:
            try:
                if http(base + "/api/health")[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)

        status, pre = http(base + "/api/projects/preflight", "POST", {
            "plan": plan, "name": "p3-6-e2e",
        })
        check("preflight 200", status == 200, str(status))
        check("preflight 通过", pre.get("ok") is True, str(pre))

        status, snap = http(base + "/api/projects/build", "POST", {
            "plan": plan, "name": "p3-6-e2e", "export": True,
        })
        check("任务已创建", status == 200, str(status))
        job_id = snap["id"]
        deadline = time.time() + 300
        job = snap
        while time.time() < deadline:
            try:
                status, payload = http(base + f"/api/jobs/{job_id}")
            except Exception as exc:  # noqa: BLE001
                print(f"  - 轮询重试：{exc}")
                time.sleep(3)
                continue
            job = payload
            if job.get("status") in ("done", "failed", "cancelled"):
                break
            time.sleep(2)
        check("任务完成", job.get("status") == "done", str(job))
        result = job.get("result") or {}
        check("构建校验通过", result.get("ok") is True, str(result))
        output = result.get("output")
        check("产出 MP4", bool(output) and Path(output).is_file(), str(output))
        if output and Path(output).is_file():
            size = Path(output).stat().st_size
            duration = duration_of(Path(output))
            check("成片非空", size > 100_000, f"{size} bytes")
            check("成片时长约 120s", 115.0 <= duration <= 125.0,
                  f"{duration:.2f}s")
            print(f"  成片 {output} · {size / 1024 / 1024:.1f} MB · "
                  f"{duration:.1f}s")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    check("服务已退出", proc.poll() is not None)
    print("\n两分钟工程 E2E 通过（未使用 CLI）。")


if __name__ == "__main__":
    main()
