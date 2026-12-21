"""P3-2 项目文件与自动保存回归。

    python scripts/test_desktop_project.py

覆盖：
  1. 项目包结构、唯一命名、旧 IR 迁移；
  2. 保存校验、原子写、快照环形保留；
  3. 打开/正常退出/崩溃标记；
  4. 快照恢复与路径穿越拒绝；
  5. 缺失素材检测与重链；
  6. 最近项目去重、移除、失效标记；
  7. HTTP `/api/project/*`（含 token）；
  8. CLI `project new/recent`；
  9. Electron 项目对话框静态检查。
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
DESKTOP = ROOT / "desktop"
sys.path.insert(0, str(ROOT))

from agentcut import migrate  # noqa: E402
from agentcut.services import project as pj  # noqa: E402

TOKEN = "p3-2-test-token"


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


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_demo_media(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not-a-real-video")
    return path


def v1_timeline(media: Path) -> dict:
    return {
        "project": {"name": "legacy", "fps": 30, "width": 1280, "height": 720},
        "media": [{"id": "m1", "path": str(media), "duration": 8.0}],
        "tracks": [{"id": "v1"}],
        "clips": [{
            "media": "m1", "track": "v1", "srcIn": 0.0, "srcOut": 2.0,
            "tlIn": 0.0, "speed": 1.0,
        }],
        "titles": [], "captions": [],
    }


def test_structure(tmp: Path) -> None:
    print("\n[1] 项目包结构、唯一命名、旧 IR 迁移")
    work = tmp / "work"
    home = tmp / "home"
    media = write_demo_media(tmp / "media" / "a.mp4")

    first = pj.new_project(work, "demo", home=home)
    pkg = Path(first["package"])
    check("包名以 .agentcut 结尾", pkg.name == "demo.agentcut", pkg.name)
    for name in ("project.json", "timeline.ir.json", "ui.json",
                 "snapshots", "renders"):
        check(f"{name} 存在", (pkg / name).exists())
    project = read(pkg / "project.json")
    check("schemaVersion=1", project.get("schemaVersion") == 1, str(project))
    check("记录会话开始", bool(project.get("sessionStartedAt")))
    check("未标记正常退出", project.get("lastCleanExitAt") is None)

    second = pj.new_project(work, "demo", home=home)
    check("同名自动加 -2", Path(second["package"]).name == "demo-2.agentcut",
          Path(second["package"]).name)

    odd = pj.new_project(work, 'a/b:c*', home=home)
    check("非法字符被清理", Path(odd["package"]).name == "a-b-c-.agentcut",
          Path(odd["package"]).name)

    migrated = pj.new_project(tmp / "legacy", "from-v1",
                              timeline=v1_timeline(media), home=home)
    doc = read(Path(migrated["package"]) / "timeline.ir.json")
    check("旧 IR 迁移到 2.0", doc.get("irVersion") == "2.0",
          str(doc.get("irVersion")))
    check("迁移后片段保留", len(doc.get("clips") or []) == 1)
    check("v1 片段补 id", bool(doc["clips"][0].get("id")))
    check("migrate.needs_migration(v1)=True",
          migrate.needs_migration(v1_timeline(media)))


def test_save(tmp: Path) -> None:
    print("\n[2] 保存校验、原子写、快照环形保留")
    home = tmp / "home"
    pkg = Path(pj.new_project(tmp / "save", "saver", home=home)["package"])
    info = pj.open_project(pkg, home=home)

    doc = info["timeline"]
    doc["markers"] = [{"id": "m", "t": 1.0, "label": "P3-2"}]
    ui = {"playhead": 3.5, "zoom": 2.0, "selected": []}

    bad = json.loads(json.dumps(doc))
    bad["project"]["name"] = ""
    before = (pkg / "timeline.ir.json").read_text(encoding="utf-8")
    try:
        pj.save_project(pkg, bad)
        check("非法 IR 被拒绝", False)
    except pj.ProjectError as exc:
        check("非法 IR 被拒绝", "IR 不合法" in str(exc), str(exc))
    after = (pkg / "timeline.ir.json").read_text(encoding="utf-8")
    check("非法保存不覆盖磁盘", before == after)

    saved = pj.save_project(pkg, doc, ui=ui, snapshot=True)
    check("保存返回 savedAt", bool(saved["savedAt"]))
    disk = read(pkg / "timeline.ir.json")
    check("时间线已落盘", disk.get("markers") == doc["markers"])
    check("UI 已落盘", read(pkg / "ui.json").get("playhead") == 3.5)
    check("首份快照", len(pj.list_snapshots(pkg)) == 1)

    for i in range(7):
        snap_doc = json.loads(json.dumps(doc))
        snap_doc["markers"] = [{"id": f"m{i}", "t": i, "label": str(i)}]
        pj.save_snapshot(pkg, snap_doc, ui=ui)
    snaps = pj.list_snapshots(pkg)
    check("快照环形保留 5 份", len(snaps) == 5, str(len(snaps)))
    check("保留最新快照", snaps[0]["name"] >= snaps[-1]["name"])
    leftovers = list(pkg.glob("*.tmp")) + list(pkg.glob("snapshots/*.tmp"))
    check("无 .tmp 残留", not leftovers, str(leftovers))


def test_open_status(tmp: Path) -> None:
    print("\n[3] 打开/正常退出/崩溃标记")
    home = tmp / "home"
    pkg = Path(pj.new_project(tmp / "status", "state", home=home)["package"])
    opened = pj.open_project(pkg, home=home)
    doc = opened["timeline"]
    doc["markers"] = [{"id": "x", "t": 2.0, "label": "keep"}]
    pj.save_project(pkg, doc, snapshot=True)

    reopened = pj.open_project(pkg, home=home)
    check("重启后读到同一时间线",
          reopened["timeline"].get("markers") == doc["markers"])
    check("重启后恢复摘要一致",
          reopened["summary"]["width"] == 1920, str(reopened["summary"]))
    check("打开时未标记正常退出",
          reopened["project"].get("lastCleanExitAt") is None)

    pj.close_project(pkg)
    check("正常退出后 lastCleanExitAt 有值",
          bool(read(pkg / "project.json").get("lastCleanExitAt")))
    check("正常退出后无需恢复", pj.status(pkg)["needsRecovery"] is False)

    pj.open_project(pkg, home=home)
    check("再次打开视为会话中",
          pj.status(pkg)["needsRecovery"] is True)


def test_recovery(tmp: Path) -> None:
    print("\n[4] 快照恢复与路径穿越拒绝")
    home = tmp / "home"
    pkg = Path(pj.new_project(tmp / "recover", "crash", home=home)["package"])
    doc = pj.open_project(pkg, home=home)["timeline"]
    doc["markers"] = [{"id": "snap", "t": 5.0, "label": "snapshot"}]
    pj.save_project(pkg, doc, snapshot=True)

    info = pj.recover_project(pkg, home=home)
    dest = Path(info["package"])
    check("恢复包另存为新目录", dest.name == "crash-recovered.agentcut",
          dest.name)
    check("恢复内容来自快照",
          read(dest / "timeline.ir.json").get("markers") == doc["markers"])
    check("记录 recoveredFrom",
          info["project"]["recoveredFrom"]["snapshot"] ==
          pj.list_snapshots(pkg)[0]["name"])
    check("原项目未被覆盖",
          read(pkg / "project.json").get("name") == "crash")

    again = pj.recover_project(pkg, home=home)
    check("再次恢复自动加序号",
          Path(again["package"]).name == "crash-recovered-2.agentcut",
          Path(again["package"]).name)

    try:
        pj.read_snapshot(pkg, "../project.json")
        check("快照路径穿越被拒绝", False)
    except pj.ProjectError as exc:
        check("快照路径穿越被拒绝", "路径" in str(exc), str(exc))


def test_relink(tmp: Path) -> None:
    print("\n[5] 缺失素材检测与重链")
    home = tmp / "home"
    media = write_demo_media(tmp / "media" / "clip.mp4")
    missing = tmp / "media" / "gone.mp4"
    timeline = {
        "irVersion": "2.0",
        "project": {"name": "link", "fps": 30, "width": 640, "height": 360},
        "media": [
            {"id": "m1", "path": str(media), "duration": 4.0},
            {"id": "m2", "path": str(missing), "duration": 3.0},
        ],
        "tracks": [{"id": "v1", "kind": "video", "name": "画面"}],
        "clips": [{
            "id": "c1", "media": "m1", "track": "v1", "srcIn": 0.0,
            "srcOut": 2.0, "tlIn": 0.0, "speed": 1.0,
        }],
        "titles": [], "captions": [],
    }
    pkg = Path(pj.new_project(tmp / "link", "linker", timeline=timeline,
                              home=home)["package"])
    opened = pj.open_project(pkg, home=home)
    check("列出缺失素材",
          [m["id"] for m in opened["missingMedia"]] == ["m2"],
          str(opened["missingMedia"]))

    fixed = pj.relink_media(pkg, {"m2": str(media)})
    check("重链成功", len(fixed["changed"]) == 1)
    check("重链后无缺失", fixed["missingMedia"] == [])
    check("磁盘已更新",
          read(pkg / "timeline.ir.json")["media"][1]["path"] == str(media))

    try:
        pj.relink_media(pkg, {"m1": str(tmp / "media" / "nope.mp4")})
        check("重链目标不存在被拒绝", False)
    except pj.ProjectError as exc:
        check("重链目标不存在被拒绝", "不存在" in str(exc), str(exc))


def test_recent(tmp: Path) -> None:
    print("\n[6] 最近项目去重、移除、失效标记")
    home = tmp / "recent-home"
    work = tmp / "recent-work"
    first = pj.new_project(work, "one", home=home)
    second = pj.new_project(work, "two", home=home)
    pj.open_project(first["package"], home=home)

    items = pj.load_recent(home)["items"]
    check("最近项目去重", len(items) == 2, str(len(items)))
    check("最近打开置顶", items[0]["package"] == first["package"],
          items[0]["package"])

    pj.remove_recent(second["package"], home=home)
    check("移除记录", len(pj.load_recent(home)["items"]) == 1)

    shutil.rmtree(first["package"])
    items = pj.load_recent(home)["items"]
    check("路径失效被标记", items and items[0]["missing"] is True, str(items))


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


def wait_http(url: str, timeout: float = 25.0) -> None:
    started = time.time()
    last = None
    while time.time() - started < timeout:
        try:
            status, _ = http(url, token=TOKEN)
            if status == 200:
                return
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(0.25)
    raise AssertionError(f"等待 {url} 超时：{last}")


def test_api(tmp: Path) -> None:
    print("\n[7] HTTP /api/project/*")
    port = free_port()
    home = tmp / "api-home"
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(home), "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN,
         "--location", str(tmp / "api-work")],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        wait_http(base + "/api/health")
        status, _ = http(base + "/api/project/recent", token=None)
        check("无 token 返回 401", status == 401, str(status))

        status, created = http(base + "/api/project/new", "POST", {
            "parent": str(tmp / "api-work"), "name": "api-demo",
        })
        check("创建项目 200", status == 200, str(status))
        pkg = created["package"]

        timeline = created["timeline"]
        timeline["markers"] = [{"id": "api", "t": 1.0, "label": "api"}]
        status, saved = http(base + "/api/project/save", "POST", {
            "package": pkg, "timeline": timeline, "snapshot": True,
        })
        check("保存项目 200", status == 200 and bool(saved.get("savedAt")),
              str(status))

        status, snaps = http(
            base + "/api/project/snapshots?package=" +
            urllib.parse.quote(pkg))
        check("快照列表 1 份", status == 200 and len(snaps["snapshots"]) == 1,
              str(snaps))

        status, opened = http(base + "/api/project/open", "POST",
                              {"package": pkg})
        check("打开项目 200", status == 200, str(status))
        check("打开后无缺失素材", opened["missingMedia"] == [])

        status, recent = http(base + "/api/project/recent")
        check("最近项目含新项目",
              status == 200 and any(Path(i["package"]).resolve()
                                    == Path(pkg).resolve()
                                    for i in recent["items"]))

        status, recovered = http(base + "/api/project/recover", "POST",
                                 {"package": pkg})
        check("恢复接口 200", status == 200, str(status))
        check("恢复包名正确",
              Path(recovered["package"]).name == "api-demo-recovered.agentcut",
              Path(recovered["package"]).name)

        status, bad = http(base + "/api/project/open", "POST",
                           {"package": str(tmp / "nope.agentcut")})
        check("无效包返回 400", status == 400, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_cli(tmp: Path) -> None:
    print("\n[8] CLI project new/recent")
    home = tmp / "cli-home"
    work = tmp / "cli-work"
    result = subprocess.run(
        [sys.executable, "-m", "agentcut", "--home", str(home),
         "project", "new", str(work), "--name", "cli-demo"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    check("project new 退出码 0", result.returncode == 0,
          (result.stdout + result.stderr)[-500:])
    check("输出项目路径", "cli-demo.agentcut" in result.stdout, result.stdout)

    result = subprocess.run(
        [sys.executable, "-m", "agentcut", "--home", str(home),
         "project", "recent"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    check("recent 列出项目", "cli-demo" in result.stdout, result.stdout)


def test_electron_static() -> None:
    print("\n[9] Electron 项目对话框静态检查")
    main = (DESKTOP / "electron/main.mjs").read_text(encoding="utf-8")
    preload = (DESKTOP / "electron/preload.cjs").read_text(encoding="utf-8")
    check("主进程提供 projectDialog",
          "agentcut:projectDialog" in main and "showOpenDialog" in main)
    check("主进程提供 showInFolder",
          "agentcut:showInFolder" in main and "showItemInFolder" in main)
    check("菜单发送项目动作",
          "project:new" in main and "project:open" in main)
    check("preload 暴露 projectDialog", "projectDialog" in preload)
    check("preload 暴露 onMenu", "onMenu" in preload)


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p32-"))
    try:
        test_structure(tmp)
        test_save(tmp)
        test_open_status(tmp)
        test_recovery(tmp)
        test_relink(tmp)
        test_recent(tmp)
        test_api(tmp)
        test_cli(tmp)
        test_electron_static()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
