"""P3-5 导出前检查、任务中心与模型管理回归。

    python scripts/test_p3_export.py

覆盖：
  1. 服务层 preflight 检查项、同名工程自动加后缀、缺失素材拦截；
  2. HTTP `/api/projects/preflight`（含 token）；
  3. 前端任务中心/模型管理/导出检查接入的静态检查；
  4. `npm run build`。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
sys.path.insert(0, str(ROOT))

from agentcut.executor import unique_project_name  # noqa: E402
from agentcut.services import timeline as timeline_service  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402

TOKEN = "p3-5-test-token"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def plan_doc(media: Path) -> dict:
    return {
        "irVersion": "2.0",
        "project": {"name": "p3-5", "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m1", "path": str(media), "duration": 4.0}],
        "tracks": [{"id": "v1", "kind": "video", "name": "画面"}],
        "clips": [{
            "id": "c1", "media": "m1", "track": "v1", "srcIn": 0.0,
            "srcOut": 2.0, "tlIn": 0.0, "speed": 1.0,
        }],
        "titles": [], "captions": [],
    }


def test_service(tmp: Path) -> None:
    print("\n[1] preflight 服务层")
    loc = tmp / "location"
    loc.mkdir()
    media = tmp / "media" / "a.mp4"
    media.parent.mkdir()
    media.write_bytes(b"fake")
    settings = Settings(home=tmp / "home", location=str(loc))

    result = timeline_service.preflight(
        settings, plan_doc(media), location=str(loc), name="demo")
    ids = [c["id"] for c in result["checks"]]
    check("返回全部检查项",
          ids == ["ir", "clips", "media", "name", "quality"], str(ids))
    check("检查通过", result["ok"] is True, str(result["checks"]))
    check("工程名未冲突", result["renamed"] is False)
    check("输出路径正确",
          result["output"] == str(loc / "demo" / "out.mp4"),
          result["output"])

    (loc / "demo").mkdir()
    again = timeline_service.preflight(
        settings, plan_doc(media), location=str(loc), name="demo")
    check("同名自动加后缀", again["projectName"] == "demo-2",
          again["projectName"])
    check("同名检查为警告",
          next(c for c in again["checks"] if c["id"] == "name")["status"] == "warn")

    bad = plan_doc(tmp / "media" / "gone.mp4")
    missing = timeline_service.preflight(
        settings, bad, location=str(loc), name="bad")
    check("缺失素材拦截", missing["ok"] is False)
    media_check = next(c for c in missing["checks"] if c["id"] == "media")
    check("缺失素材为 error", media_check["status"] == "error")
    check("缺失数量正确", len(missing["missingMedia"]) == 1)

    empty = timeline_service.preflight(
        settings,
        {**plan_doc(media), "clips": [], "media": []},
        location=str(loc), name="empty")
    clip_check = next(c for c in empty["checks"] if c["id"] == "clips")
    check("空时间线为 error", clip_check["status"] == "error")

    check("唯一名函数可独立使用",
          unique_project_name(str(loc), "demo") == "demo-2")
    check("非法字符被清理",
          unique_project_name(str(loc), "a/b:c") == "a-b-c")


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
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def test_api(tmp: Path) -> None:
    print("\n[2] HTTP /api/projects/preflight")
    loc = tmp / "api-loc"
    loc.mkdir()
    media = tmp / "api-media" / "a.mp4"
    media.parent.mkdir()
    media.write_bytes(b"fake")
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(tmp / "api-home"),
         "serve", "--host", "127.0.0.1", "--port", str(port),
         "--token", TOKEN, "--location", str(loc)],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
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
        status, _ = http(base + "/api/projects/preflight", "POST",
                         {"plan": plan_doc(media), "name": "api"}, token=None)
        check("无 token 返回 401", status == 401, str(status))

        status, result = http(base + "/api/projects/preflight", "POST", {
            "plan": plan_doc(media), "name": "api",
        })
        check("preflight 200", status == 200, str(status))
        check("preflight 通过", result.get("ok") is True, str(result))
        check("返回检查项", len(result.get("checks") or []) == 5)

        status, bad = http(base + "/api/projects/preflight", "POST", {
            "plan": plan_doc(tmp / "api-media" / "gone.mp4"), "name": "bad",
        })
        check("缺失素材 200 且 ok=false",
              status == 200 and bad.get("ok") is False, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_frontend() -> None:
    print("\n[3] 前端接入")
    tasks = (WEB / "src" / "views" / "TasksView.tsx")
    models = (WEB / "src" / "views" / "ModelsView.tsx")
    export = (WEB / "src" / "views" / "ExportView.tsx").read_text(encoding="utf-8")
    layout = (WEB / "src" / "components" / "Layout.tsx").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")

    check("任务中心存在", tasks.is_file())
    check("模型管理存在", models.is_file())
    check("导航含任务中心", "任务中心" in layout)
    check("导航含模型管理", "模型管理" in layout)
    check("api 提供 preflight", "preflight:" in api)
    check("导出页调用 preflight", "api.preflight(" in export)
    check("导出页展示检查项",
          "导出前检查" in export and "check-row" in export)
    check("导出前拦截 error", "导出前检查未通过" in export)

    build_result = subprocess.run(
        f'"{shutil.which("npm") or "npm"}" run build', cwd=str(WEB),
        shell=True, capture_output=True, text=True, timeout=300)
    output = build_result.stdout + build_result.stderr
    check("npm run build 通过", build_result.returncode == 0, output[-1200:])
    check("dist 生成", (WEB / "dist" / "index.html").is_file())


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p35-"))
    try:
        test_service(tmp)
        test_api(tmp)
        test_frontend()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
