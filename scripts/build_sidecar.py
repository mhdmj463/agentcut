"""构建 Electron sidecar（PyInstaller onedir）。

    python scripts/build_sidecar.py --check   # 只检查配置与工具链
    python scripts/build_sidecar.py           # 真正构建

产物：desktop/dist/sidecar/agentcut-server.exe
electron-builder 会把该目录放进安装包 resources/sidecar。
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SPEC = ROOT / "desktop" / "packaging" / "agentcut-sidecar.spec"
ENTRY = ROOT / "desktop" / "packaging" / "sidecar_main.py"
DIST = ROOT / "desktop" / "dist"
EXE = DIST / "sidecar" / "agentcut-server.exe"


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def check() -> int:
    print("sidecar 打包检查")
    ok = True
    for label, path in (("spec", SPEC), ("入口", ENTRY),
                        ("前端构建", ROOT / "web" / "dist" / "index.html")):
        exists = path.is_file()
        print(f"  {'✓' if exists else '✗'} {label}: {path}")
        ok = ok and exists
    print(f"  {'✓' if has_module('PyInstaller') else '—'} PyInstaller"
          + ("" if has_module('PyInstaller')
             else "（未安装：python -m pip install pyinstaller）"))
    print(f"  {'✓' if has_module('av') else '—'} PyAV / ffmpeg 运行库")
    try:
        import agentcut  # noqa: F401
        print("  ✓ agentcut 可导入")
    except Exception as exc:  # noqa: BLE001
        print(f"  ✗ agentcut 导入失败：{exc}")
        ok = False
    return 0 if ok else 1


def build() -> int:
    if not has_module("PyInstaller"):
        print("缺少 PyInstaller：python -m pip install pyinstaller",
              file=sys.stderr)
        return 2
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        print("前端未构建：cd web && npm run build", file=sys.stderr)
        return 2
    DIST.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "PyInstaller", str(SPEC),
           "--noconfirm", "--clean", "--distpath", str(DIST)]
    print("运行：" + " ".join(cmd))
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        return result.returncode
    if not EXE.is_file():
        print(f"未生成 {EXE}", file=sys.stderr)
        return 1
    size = sum(f.stat().st_size for f in EXE.parent.rglob("*")
               if f.is_file())
    print(f"sidecar 就绪：{EXE}（{size / 1024 / 1024:.1f} MB）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 AgentCut sidecar")
    parser.add_argument("--check", action="store_true",
                        help="只检查配置与工具链")
    parser.add_argument("--clean", action="store_true",
                        help="构建前清理 desktop/dist")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if args.clean and DIST.exists():
        shutil.rmtree(DIST, ignore_errors=True)
    return build()


if __name__ == "__main__":
    raise SystemExit(main())
