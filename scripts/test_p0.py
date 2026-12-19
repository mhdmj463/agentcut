"""P0 服务化回归测试：服务层 API、后台任务、SSE、加载已有工程并导出。

    python scripts/test_p0.py

与其它 test_e*.py 一样是脚本式断言，不依赖 pytest。
会真实调用 Concat：建一条无导出工程，并导出一条已存在工程。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from agentcut.server.app import create_app  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402

OUT_ROOT = Path(r"C:\Users\moyu\agentcut-test")
TERMINAL = {"done", "failed", "cancelled"}


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def wait_job(client: TestClient, job_id: str, timeout: float = 240.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/jobs/{job_id}")
        check(f"任务 {job_id} 可查询", r.status_code == 200, str(r.status_code))
        data = r.json()
        if data["status"] in TERMINAL:
            return data
        time.sleep(0.5)
    raise SystemExit(f"任务超时：{job_id}")


def main() -> int:
    stamp = time.strftime("%H%M%S")
    settings = Settings(
        concat_bin=r"D:\Programs\Concat\concat.exe",
        home=ROOT / ".agentcut",
        location=str(OUT_ROOT),
    )
    client = TestClient(create_app(settings=settings))

    print("[1] 基础端点")
    health = client.get("/api/health")
    check("health 200", health.status_code == 200)
    check("health 带版本", health.json().get("version") == "0.1.0")
    stats = client.get("/api/library/stats").json()
    check("素材库有镜头", stats["shots"] > 0, str(stats))
    hits = client.get("/api/library/search",
                      params={"q": "", "n": 3, "semantic": False}).json()
    check("关键词检索返回", len(hits["hits"]) == 3)
    check("检索命中带关键帧", all(h["keyframe"] for h in hits["hits"]))

    print("[2] 读取已有工程")
    project = OUT_ROOT / "talk44-e4v7"
    info = client.get("/api/projects/inspect",
                      params={"folder": str(project)})
    check("inspect 200", info.status_code == 200, str(info.status_code))
    body = info.json()
    check("读到时间线", bool(body["timeline"].get("id")))
    check("片段数 > 0", len(body["timeline"].get("clips", [])) > 0)

    print("[3] 后台构建（不导出）")
    name = f"p0-api-{stamp}"
    r = client.post("/api/projects/build", json={
        "path": str(ROOT / "examples" / "demo.json"),
        "name": name,
        "export": False,
    })
    check("build 接受任务", r.status_code == 200, r.text)
    job = wait_job(client, r.json()["id"])
    check("构建成功", job["status"] == "done", job.get("error") or "")
    result = job["result"]
    check("校验通过", result["ok"], str(result.get("issues")))
    check("工程目录存在", Path(result["folder"]).is_dir(), result["folder"])

    print("[4] SSE 回放与终态")
    events = client.get(f"/api/jobs/{job['id']}/events").text
    check("SSE 含 done 事件", "event: done" in events)
    check("SSE 含日志", "event: log" in events)

    print("[5] 加载已有工程并通过 API 导出")
    src = OUT_ROOT / "e1-demo-105657"
    out_dir = OUT_ROOT / f"p0-export-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / "out.mp4"
    r = client.post("/api/projects/export", json={
        "folder": str(src),
        "output": str(output),
    })
    check("export 接受任务", r.status_code == 200, r.text)
    job = wait_job(client, r.json()["id"])
    check("导出成功", job["status"] == "done", job.get("error") or "")
    exported = Path(job["result"]["output"])
    check("成片存在且非空", exported.is_file() and exported.stat().st_size > 0,
          str(exported))

    print("\nP0 服务化回归测试通过")
    print(f"新工程 {name}；导出 {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
