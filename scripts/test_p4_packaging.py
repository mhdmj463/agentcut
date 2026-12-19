"""P4-4 打包与分发回归。

    python scripts/test_p4_packaging.py

覆盖：
  1. electron-builder / NSIS / 目录右键菜单配置；
  2. PyInstaller spec 与 sidecar 入口检查；
  3. Concat 清单、SHA256 校验、本地离线包安装（Node 单测）；
  4. 安装包路径（userData/home、resources/web、resources/sidecar）；
  5. 前端构建与 PyAV/ffmpeg 运行库检查。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
WEB = ROOT / "web"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_config() -> None:
    print("\n[1] 安装包与 sidecar 配置")
    pkg = json.loads((DESKTOP / "package.json").read_text(encoding="utf-8"))
    build = pkg.get("build") or {}
    main = (DESKTOP / "electron" / "main.mjs").read_text(encoding="utf-8")
    sidecar = (DESKTOP / "electron" / "sidecar.mjs").read_text(encoding="utf-8")
    preload = (DESKTOP / "electron" / "preload.cjs").read_text(encoding="utf-8")
    view = (WEB / "src" / "views" / "ModelsView.tsx").read_text(encoding="utf-8")
    manifest = json.loads(
        (DESKTOP / "packaging" / "concat-manifest.json").read_text(
            encoding="utf-8"))

    check("electron-builder 配置", build.get("appId") == "com.agentcut.desktop")
    check("NSIS 目标", any(t.get("target") == "nsis"
                          for t in build.get("win", {}).get("target", [])))
    check("非 oneClick 安装", build.get("nsis", {}).get("oneClick") is False)
    check("附带 web 构建",
          any(item.get("to") == "web" for item in build.get("extraResources", [])))
    check("附带 sidecar",
          any(item.get("to") == "sidecar"
              for item in build.get("extraResources", [])))
    check("附带 Concat 清单",
          any(item.get("to") == "concat-manifest.json"
              for item in build.get("extraResources", [])))
    check("目录右键菜单脚本",
          "Directory\\shell\\AgentCut" in
          (DESKTOP / "build" / "installer.nsh").read_text(encoding="utf-8"))
    check("打包脚本", "build:sidecar" in pkg.get("scripts", {})
          and "electron-builder" in pkg.get("scripts", {}).get("dist", ""))
    check("PyInstaller spec",
          (DESKTOP / "packaging" / "agentcut-sidecar.spec").is_file())
    check("sidecar 入口",
          (DESKTOP / "packaging" / "sidecar_main.py").is_file())
    check("安装包判定", "const PACKAGED" in main and "app.asar" in main)
    check("安装包 webDir", 'process.resourcesPath, "web"' in main)
    check("安装包 home 到 userData",
          'process.env.AGENTCUT_HOME = path.join(app.getPath("userData"), "home")'
          in main)
    check("sidecar 可执行文件解析", "resolveBackend" in sidecar)
    check("Concat 进度 IPC",
          "agentcut:ensureConcat" in main and "onConcatProgress" in preload)
    check("模型页下载 Concat", "下载 Concat" in view)
    check("Concat 清单字段",
          manifest.get("executable") == "concat.exe"
          and manifest.get("version") == "0.2.12")


def test_node() -> None:
    print("\n[2] 桌面端 Node 单测")
    node = shutil.which("node")
    if not node:
        print("  - 未安装 node，跳过")
        return
    result = subprocess.run([node, "--test"], cwd=str(DESKTOP),
                            capture_output=True, text=True, timeout=180)
    output = result.stdout + result.stderr
    check("node --test 通过", result.returncode == 0, output[-2000:])
    check("包含 Concat 校验用例", "SHA256" in output or "ensureConcat" in output)


def test_sidecar_check() -> None:
    print("\n[3] sidecar 打包检查")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_sidecar.py"), "--check"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    check("检查退出码 0", result.returncode == 0, output[-1200:])
    check("spec/入口存在", "spec" in output and "入口" in output)
    check("agentcut 可导入", "agentcut 可导入" in output)


def test_runtime() -> None:
    print("\n[4] ffmpeg 运行库与前端构建")
    try:
        import av
        print(f"  ✓ PyAV {av.__version__}（ffmpeg 运行库随 wheel）")
    except Exception as exc:  # noqa: BLE001
        check("PyAV 可导入", False, str(exc))
    if os.environ.get("AGENTCUT_SKIP_WEB_BUILD") == "1":
        print("  - AGENTCUT_SKIP_WEB_BUILD=1，跳过前端构建")
        return
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        print("  - 未安装 npm，跳过")
        return
    result = subprocess.run(f'"{npm}" run build', cwd=str(WEB), shell=True,
                            capture_output=True, text=True, timeout=300)
    output = result.stdout + result.stderr
    check("npm run build 退出码 0", result.returncode == 0, output[-1500:])


def main() -> None:
    test_config()
    test_node()
    test_sidecar_check()
    test_runtime()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
