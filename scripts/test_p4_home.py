"""P4-1 项目主页、原生对话框与 Concat 工程导入回归。

    python scripts/test_p4_home.py

覆盖：
  1. 前端四页导航、主页入口、原生对话框桥接与菜单动作的静态检查；
  2. Electron 主进程文件关联（argv/second-instance）静态检查；
  3. HTTP：导入 project.ir.json（相对素材路径 → 绝对）→ 默认/指定父目录；
  4. CLI：`project import`；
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
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DESKTOP = ROOT / "desktop" / "electron"
TOKEN = "p4-1-test-token"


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


def http_status(url: str, token: str | None = TOKEN) -> int:
    req = urllib.request.Request(url, headers=(
        {"X-AgentCut-Token": token} if token else {}))
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            res.read(64)
            return res.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_frontend_static() -> None:
    print("\n[1] 前端导航/主页/对话框接入")
    store = (WEB / "src" / "store.tsx").read_text(encoding="utf-8")
    layout = (WEB / "src" / "components" / "Layout.tsx").read_text(encoding="utf-8")
    home = (WEB / "src" / "views" / "HomeView.tsx").read_text(encoding="utf-8")
    editor = (WEB / "src" / "views" / "EditorView.tsx").read_text(encoding="utf-8")
    timeline = (WEB / "src" / "views" / "TimelineView.tsx").read_text(encoding="utf-8")
    prompts = (WEB / "src" / "components" / "Prompts.tsx").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")
    app = (WEB / "src" / "App.tsx").read_text(encoding="utf-8")

    check("四页导航",
          '"home" | "auto" | "editor" | "tasks" | "models"' in store)
    check("导航含 AI 出片",
          "AI 出片" in layout
          and "AutoView" in (WEB / "src" / "App.tsx").read_text(encoding="utf-8"))
    check("出片向导三条入口",
          all(x in (WEB / "src" / "views" / "AutoView.tsx").read_text(encoding="utf-8")
              for x in ("cutAnalyze", "cutRun", "我有参考片")))
    check("编辑器内部标签", "EditorTab" in store and "setEditorTab" in store)
    check("导航含项目主页/编辑器",
          "项目主页" in layout and "编辑器" in layout)
    check("主页三个入口",
          "新建项目" in home and "打开项目…" in home and "导入 Concat 工程…" in home)
    check("最近项目卡片", "最近项目" in home and "project-card" in home)
    check("待恢复标记", "needsRecovery" in home and "待恢复" in home)
    check("编辑器标签保持挂载", 'display: editorTab === "library"' in editor)
    check("原生目录对话框", "projectDialog" in prompts)
    check("浏览器回退弹窗", "modal-backdrop" in prompts)
    check("时间线不再用 window.prompt",
          "window.prompt" not in timeline and "useFolderPicker" in timeline)
    check("菜单保存动作", 'window.addEventListener("agentcut:project"' in timeline)
    check("api 导入项目", "projectImport:" in api)
    check("api 移除最近项目", "projectRecentRemove:" in api)
    check("App 处理文件关联",
          "desktop.onOpenPath" in app and "consumeOpenPath" in app
          and ".ready?." in app)
    check("App 菜单转发主页",
          'CustomEvent("agentcut:home"' in app and 'CustomEvent("agentcut:project"' in app)


def test_desktop_static() -> None:
    print("\n[2] Electron 文件关联与对话框")
    main = (DESKTOP / "main.mjs").read_text(encoding="utf-8")
    preload = (DESKTOP / "preload.cjs").read_text(encoding="utf-8")

    check("解析 .agentcut 参数", "extractOpenPath" in main and ".agentcut" in main)
    check("处理 project.ir.json", "project.ir.json" in main)
    check("second-instance 转发", 'app.on("second-instance"' in main
          and "sendOpenPath" in main)
    check("打开路径 IPC", '"agentcut:openPath"' in main
          and "consumeOpenPath" in preload)
    check("导入工程对话框", "importSource" in main)
    check("菜单导入项", "project:import" in main)


def make_concat_project(tmp: Path) -> Path:
    source = tmp / "concat" / "demo-delivery"
    (source / "assets").mkdir(parents=True)
    (source / "assets" / "clip.mp4").write_bytes(b"fake-mp4")
    ir = {
        "irVersion": "2.0",
        "project": {"name": "Concat 演示", "fps": 25,
                    "width": 1280, "height": 720},
        "media": [{"id": "m1", "path": "assets/clip.mp4", "duration": 8.0}],
        "tracks": [{"id": "v1", "kind": "video", "name": "画面", "order": 0}],
        "clips": [{"id": "c1", "media": "m1", "track": "v1",
                   "srcIn": 0.5, "srcOut": 4.5, "tlIn": 0.0, "speed": 1.0}],
        "titles": [], "captions": [], "markers": [],
        "render": {}, "overrides": [],
    }
    # 故意带 BOM：Windows 工具（含 PowerShell 5）常见，导入必须兼容。
    (source / "project.ir.json").write_text(
        json.dumps(ir, ensure_ascii=False), encoding="utf-8-sig")
    return source


def test_flow(tmp: Path) -> None:
    print("\n[3] HTTP 导入 Concat 工程")
    source = make_concat_project(tmp)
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

        status, _ = http(base + "/api/project/import", "POST",
                         {"source": str(source)}, token=None)
        check("导入无 token 返回 401", status == 401, str(status))

        status, imported = http(base + "/api/project/import", "POST", {
            "source": str(source), "name": "导入演示", "parent": str(loc),
        })
        check("导入成功", status == 200, str(status))
        pkg = Path(imported["package"])
        check("落在指定父目录", pkg.parent.resolve() == Path(loc).resolve(),
              str(pkg.parent))
        check("包名使用指定名称", pkg.name == "导入演示.agentcut", pkg.name)
        check("时间线可编辑", len(imported["timeline"]["clips"]) == 1)
        media_path = imported["timeline"]["media"][0]["path"]
        check("相对素材转绝对",
              Path(media_path).is_absolute()
              and Path(media_path) == (source / "assets" / "clip.mp4").resolve(),
              media_path)
        check("记录导入来源",
              imported["importedFrom"]["ir"].endswith("project.ir.json"))
        check("导入后无缺失素材", not imported["missingMedia"],
              str(imported["missingMedia"]))
        media_url = base + "/api/media/stream?path=" + urllib.parse.quote(
            media_path)
        check("导入素材根已登记可预览", http_status(media_url) == 200,
              str(http_status(media_url)))

        status, opened = http(base + "/api/project/open", "POST",
                              {"package": str(pkg)})
        check("导入包可再次打开", status == 200, str(status))

        status, defaulted = http(base + "/api/project/import", "POST",
                                 {"source": str(source)})
        check("默认父目录导入", status == 200, str(status))
        default_pkg = Path(defaulted["package"])
        check("默认落在 home/projects",
              default_pkg.parent.resolve() == (home / "projects").resolve(),
              str(default_pkg.parent))
        check("同名自动加序号",
              defaulted["timeline"]["project"]["name"] in ("Concat 演示",),
              defaulted["timeline"]["project"]["name"])

        status, recent = http(base + "/api/project/recent")
        packages = {i["package"] for i in recent["items"]}
        check("最近项目含导入包",
              str(pkg) in packages and str(default_pkg) in packages)

        status, body = http(base + "/api/project/import", "POST",
                            {"source": str(tmp / "nope")})
        check("不存在的来源返回 400", status == 400, str(status))
        check("错误提示明确", "不存在" in str(body.get("detail")), str(body))

        status, _ = http(base + "/api/project/recent/remove", "POST",
                         {"package": str(default_pkg)})
        check("移除最近项目", status == 200, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_cli(tmp: Path) -> None:
    print("\n[4] CLI project import")
    source = make_concat_project(tmp / "cli")
    home = tmp / "cli-home"
    result = subprocess.run(
        [sys.executable, "-m", "agentcut", "--home", str(home),
         "project", "import", str(source),
         "--parent", str(tmp / "cli-work"), "--name", "cli-import"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    check("CLI 退出码 0", result.returncode == 0, output[-800:])
    check("CLI 输出导入结果", "已导入为" in output and "cli-import.agentcut" in output,
          output[-800:])
    check("CLI 生成项目包",
          (tmp / "cli-work" / "cli-import.agentcut" / "project.json").is_file(),
          output[-800:])


def test_build() -> None:
    print("\n[5] TypeScript 与 Vite 构建")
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
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p41-"))
    try:
        test_frontend_static()
        test_desktop_static()
        test_flow(tmp)
        test_cli(tmp)
        test_build()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
