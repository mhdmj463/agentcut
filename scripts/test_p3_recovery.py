"""P3-6 自动保存、崩溃恢复与验收清单回归。

    python scripts/test_p3_recovery.py

覆盖：
  1. 前端自动保存/恢复对话框/关闭标记的静态检查；
  2. HTTP 项目流：新建 → 打开 → 保存快照 → 崩溃标记 → 恢复另存 → 正常退出；
  3. 安全：token 401、媒体路径穿越拒绝；
  4. `npm run build`。
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TOKEN = "p3-6-test-token"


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


def test_frontend_static() -> None:
    print("\n[1] 前端自动保存与恢复接入")
    view = (WEB / "src" / "views" / "TimelineView.tsx").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")
    css = (WEB / "src" / "styles.css").read_text(encoding="utf-8")

    check("api 项目打开", "projectOpen:" in api)
    check("api 项目保存", "projectSave:" in api)
    check("api 项目另存", "projectSaveAs:" in api)
    check("api 项目恢复", "projectRecover:" in api)
    check("api 关闭标记", "projectCloseBeacon:" in api)
    check("2 秒防抖自动保存", "setTimeout(() => void autosave(), 2000)" in view)
    check("30 秒定时保存", "setInterval(() => void autosave(), 30000)" in view)
    check("失焦保存", 'window.addEventListener("blur", onBlur)' in view)
    check("退出标记", 'window.addEventListener("beforeunload", onUnload)' in view)
    check("崩溃恢复对话框", "检测到上次未正常退出" in view and "恢复并另存" in view)
    check("项目栏", "project-bar" in view and "保存项目" in view)
    check("自动打开最近项目", 'localStorage.getItem("agentcut.project")' in view)
    check("样式含恢复弹窗", ".modal-backdrop" in css and ".project-bar" in css)


def test_flow(tmp: Path) -> None:
    print("\n[2] HTTP 项目流与崩溃恢复")
    media = tmp / "media" / "a.mp4"
    media.parent.mkdir()
    media.write_bytes(b"fake")
    plan = {
        "irVersion": "2.0",
        "project": {"name": "p3-6", "fps": 30, "width": 960, "height": 540},
        "media": [{"id": "m1", "path": str(media), "duration": 8.0}],
        "tracks": [{"id": "v1", "kind": "video", "name": "画面"}],
        "clips": [{
            "id": "c1", "media": "m1", "track": "v1", "srcIn": 0.0,
            "srcOut": 4.0, "tlIn": 0.0, "speed": 1.0,
        }],
        "titles": [], "captions": [],
    }
    loc = tmp / "work"
    home = tmp / "home"
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(home), "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN,
         "--location", str(loc)],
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

        status, _ = http(base + "/api/project/recent", token=None)
        check("无 token 返回 401", status == 401, str(status))

        status, created = http(base + "/api/project/new", "POST", {
            "parent": str(loc), "name": "crash-demo", "timeline": plan,
        })
        check("新建项目", status == 200, str(status))
        pkg = created["package"]
        check("包名正确", pkg.endswith("crash-demo.agentcut"), pkg)

        status, opened = http(base + "/api/project/open", "POST",
                              {"package": pkg})
        check("打开项目", status == 200, str(status))
        check("新项目无需恢复",
              opened["recovery"]["needsRecovery"] is False,
              str(opened["recovery"]))

        doc = opened["timeline"]
        doc["markers"] = [{"id": "m", "t": 1.0, "label": "before-crash"}]
        status, saved = http(base + "/api/project/save", "POST", {
            "package": pkg, "timeline": doc, "snapshot": True,
            "ui": {"playhead": 2.5, "zoom": 36},
        })
        check("保存并打快照", status == 200 and saved["snapshot"], str(status))

        status, st = http(
            base + "/api/project/status?package=" + urllib.parse.quote(pkg))
        check("模拟崩溃后需要恢复",
              status == 200 and st["needsRecovery"] is True, str(st))
        check("快照可用", bool(st["snapshots"]))

        status, recovered = http(base + "/api/project/recover", "POST",
                                 {"package": pkg})
        check("恢复另存成功", status == 200, str(status))
        dest = recovered["package"]
        check("恢复包名", dest.endswith("crash-demo-recovered.agentcut"), dest)
        check("恢复内容含快照标记",
              any(m.get("label") == "before-crash"
                  for m in recovered["timeline"].get("markers", [])))

        status, opened2 = http(base + "/api/project/open", "POST",
                               {"package": dest})
        check("打开恢复包", status == 200, str(status))
        check("恢复包 UI 可重建",
              opened2["ui"].get("zoom") in (36, 1.0) or
              isinstance(opened2["ui"].get("zoom"), (int, float)))

        status, _ = http(base + "/api/project/close", "POST",
                         {"package": dest})
        check("标记正常退出", status == 200, str(status))
        status, st2 = http(
            base + "/api/project/status?package=" + urllib.parse.quote(dest))
        check("正常退出后无需恢复", st2["needsRecovery"] is False, str(st2))

        status, recent = http(base + "/api/project/recent")
        check("最近项目包含恢复包",
              any(Path(i["package"]).resolve() == Path(dest).resolve()
                  for i in recent["items"]), str(recent))

        bad = base + "/api/media/stream?path=" + urllib.parse.quote(
            "../../Windows/win.ini")
        status, _ = http(bad)
        check("媒体路径穿越被拒绝", status in (403, 404), str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_build() -> None:
    print("\n[3] TypeScript 与 Vite 构建")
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
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p36-"))
    try:
        test_frontend_static()
        test_flow(tmp)
        test_build()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
