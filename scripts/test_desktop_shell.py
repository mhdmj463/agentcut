"""P3-1 Electron 壳回归。

    python scripts/test_desktop_shell.py

覆盖：
  1. desktop 文件与安全基线（contextIsolation/sandbox/无 nodeIntegration）；
  2. sidecar token：无 token 401、有 token 200、静态首页 200；
  3. Node 单测：端口/参数/健康检查；
  4. Electron `--smoke`：启动 sidecar → 健康 → 退出无残留进程。

环境变量 `AGENTCUT_SKIP_ELECTRON=1` 可跳过第 4 步（无 GUI/未下载 Electron 时）。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
TOKEN = "p3-1-test-token"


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


def test_files() -> None:
    print("\n[1] 桌面文件与安全基线")
    for name in ("package.json", "electron/main.mjs",
                 "electron/preload.cjs", "electron/sidecar.mjs",
                 "electron/splash.html"):
        check(f"{name} 存在", (DESKTOP / name).is_file())
    pkg = json.loads((DESKTOP / "package.json").read_text(encoding="utf-8"))
    check("package main 指向 main.mjs",
          pkg.get("main") == "electron/main.mjs", str(pkg.get("main")))
    main = (DESKTOP / "electron/main.mjs").read_text(encoding="utf-8")
    check("contextIsolation", "contextIsolation: true" in main)
    check("nodeIntegration 关闭", "nodeIntegration: false" in main)
    check("sandbox", "sandbox: true" in main)
    check("窗口打开被拒绝", "setWindowOpenHandler" in main)
    check("外部链接白名单", "agentcut:openExternal" in main)
    preload = (DESKTOP / "electron/preload.cjs").read_text(encoding="utf-8")
    check("preload 不直接暴露 ipcRenderer",
          "ipcRenderer," not in preload and "exposeInMainWorld" in preload)
    check("preload 提供 token", "token: boot.token" in preload)
    sidecar = (DESKTOP / "electron/sidecar.mjs").read_text(encoding="utf-8")
    check("Windows 进程树清理", "taskkill" in sidecar)
    check("健康检查", "waitForHealth" in sidecar)
    check("web/dist 已构建",
          (ROOT / "web" / "dist" / "index.html").is_file())


def test_sidecar_token() -> None:
    print("\n[2] sidecar token 与静态首页")
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        base = f"http://127.0.0.1:{port}"
        status = _wait_http(base + "/api/health", expect=401, timeout=20)
        check("无 token 返回 401", status == 401, str(status))
        req = urllib.request.Request(
            base + "/api/health", headers={"X-AgentCut-Token": TOKEN})
        with urllib.request.urlopen(req, timeout=5) as res:
            check("带 token 返回 200", res.status == 200, str(res.status))
            health = json.loads(res.read().decode("utf-8"))
            check("health 含 name", health.get("name") == "AgentCut",
                  str(health))
        with urllib.request.urlopen(base + "/", timeout=5) as res:
            html = res.read().decode("utf-8", "ignore")
            check("静态首页 200 且含 root",
                  res.status == 200 and 'id="root"' in html)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("sidecar 已退出", proc.poll() is not None)


def test_node() -> None:
    print("\n[3] Node 单测")
    node = shutil.which("node")
    if not node:
        check("node 可用（跳过）", True)
        return
    result = subprocess.run(
        [node, "--test", "tests/sidecar.test.mjs"],
        cwd=str(DESKTOP), capture_output=True, text=True, timeout=120)
    check("node --test 通过", result.returncode == 0,
          (result.stdout + result.stderr)[-800:])


def test_electron() -> None:
    print("\n[4] Electron smoke")
    if os.environ.get("AGENTCUT_SKIP_ELECTRON") == "1":
        print("  - 已按 AGENTCUT_SKIP_ELECTRON=1 跳过")
        return
    exe = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
    if not exe.is_file():
        print("  - Electron 未安装，跳过")
        return
    env = dict(os.environ, ELECTRON_DISABLE_SECURITY_WARNINGS="1")
    result = subprocess.run(
        [str(exe), ".", "--smoke"], cwd=str(DESKTOP),
        capture_output=True, text=True, timeout=120, env=env)
    output = result.stdout + result.stderr
    check("Electron 退出码 0", result.returncode == 0, output[-800:])
    check("输出 P3-1 SMOKE OK", "P3-1 SMOKE OK" in output, output[-800:])
    port = None
    for line in output.splitlines():
        if "P3-1 SMOKE OK" in line and "{" in line:
            try:
                port = json.loads(line[line.index("{"):]).get("port")
            except json.JSONDecodeError:
                pass
    check("smoke 返回端口", isinstance(port, int) and port > 0, str(port))
    if port:
        time.sleep(0.5)
        try:
            sock = socket.socket()
            sock.bind(("127.0.0.1", port))
            sock.close()
            free = True
        except OSError:
            free = False
        check("退出后端口已释放（无残留 sidecar）", free, str(port))


def test_electron_window() -> None:
    print("\n[5] Electron 渲染进程 smoke")
    if os.environ.get("AGENTCUT_SKIP_ELECTRON") == "1":
        print("  - 已按 AGENTCUT_SKIP_ELECTRON=1 跳过")
        return
    exe = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
    if not exe.is_file():
        print("  - Electron 未安装，跳过")
        return
    env = dict(os.environ, ELECTRON_DISABLE_SECURITY_WARNINGS="1")
    result = subprocess.run(
        [str(exe), ".", "--smoke-window"], cwd=str(DESKTOP),
        capture_output=True, text=True, timeout=180, env=env)
    output = result.stdout + result.stderr
    check("窗口 smoke 退出码 0", result.returncode == 0, output[-800:])
    check("输出 P3-1 WINDOW OK", "P3-1 WINDOW OK" in output, output[-800:])
    info = {}
    for line in output.splitlines():
        if "P3-1 WINDOW OK" in line and "{" in line:
            try:
                info = json.loads(line[line.index("{"):])
            except json.JSONDecodeError:
                pass
    check("页面标题正确", info.get("title") == "AgentCut · AI 自动剪辑",
          str(info.get("title")))
    check("React 根节点已渲染",
          info.get("hasRoot") is True and int(info.get("rootChildren", 0)) > 0,
          str(info))
    check("preload 注入 token", info.get("hasBridge") is True, str(info))
    check("渲染进程 API 200", info.get("api") == 200, str(info))
    port = info.get("port")
    check("窗口 smoke 返回端口", isinstance(port, int) and port > 0, str(port))
    if port:
        time.sleep(0.5)
        try:
            sock = socket.socket()
            sock.bind(("127.0.0.1", port))
            sock.close()
            free = True
        except OSError:
            free = False
        check("窗口 smoke 后无残留 sidecar", free, str(port))


def _wait_http(url: str, *, expect: int, timeout: float) -> int:
    started = time.time()
    last = None
    while time.time() - started < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as res:
                if res.status == expect:
                    return res.status
                last = res.status
        except urllib.error.HTTPError as exc:
            if exc.code == expect:
                return exc.code
            last = exc.code
        except Exception:
            pass
        time.sleep(0.25)
    raise AssertionError(f"等待 {url} 返回 {expect} 超时，最后 {last}")


def main() -> None:
    test_files()
    test_sidecar_token()
    test_node()
    test_electron()
    test_electron_window()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
