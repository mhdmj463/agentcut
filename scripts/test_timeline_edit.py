"""P3-3 多轨时间线编辑回归。

    python scripts/test_timeline_edit.py

覆盖：
  1. 编辑纯函数与 UI 接入的静态检查；
  2. Node 单测（裁剪/拆分/删除/波纹/移动/吸附/改入出点）；
  3. `npm run build` 的 TypeScript 与打包检查。

无 Node/npm 或设置 `AGENTCUT_SKIP_WEB_BUILD=1` 时跳过对应步骤。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_files() -> None:
    print("\n[1] 编辑模块与 UI 接入")
    edit = WEB / "src" / "timeline" / "edit.ts"
    tests = WEB / "tests" / "edit.test.mjs"
    component = WEB / "src" / "components" / "Timeline.tsx"
    view = WEB / "src" / "views" / "TimelineView.tsx"
    css = WEB / "src" / "styles.css"

    for path in (edit, tests, component, view, css):
        check(f"{path.name} 存在", path.is_file())

    source = edit.read_text(encoding="utf-8")
    for name in ("trimClip", "splitClip", "deleteClip", "moveClip",
                 "setClipRange", "snapTime", "snapMove", "ensureClipIds"):
        check(f"edit.ts 导出 {name}", f"export function {name}" in source)

    view_src = view.read_text(encoding="utf-8")
    check("视图接入拆分", "splitClip(" in view_src)
    check("视图接入删除", "deleteClip(" in view_src)
    check("视图接入改入出点", "setClipRange(" in view_src)
    check("快捷键 S/Delete", '"s"' in view_src and '"Delete"' in view_src)

    comp = component.read_text(encoding="utf-8")
    check("时间线渲染播放头", "tl-playhead" in comp)
    check("时间线渲染吸附辅助线", "tl-guide" in comp)
    check("时间线拖拽裁剪", 'beginDrag(e, "start"' in comp and 'beginDrag(e, "end"' in comp)
    check("时间线拖动片段", 'beginDrag(e, "move"' in comp)

    styles = css.read_text(encoding="utf-8")
    for name in (".tl-clip", ".tl-lane", ".tl-playhead", ".tl-guide",
                 ".tl-toolbar", ".tl-handle"):
        check(f"样式包含 {name}", name in styles)


def test_node() -> None:
    print("\n[2] Node 编辑单测")
    node = shutil.which("node")
    if not node:
        print("  - 未安装 Node，跳过")
        return
    result = subprocess.run(
        [node, "--test", "tests/edit.test.mjs"],
        cwd=str(WEB), capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    check("node --test 通过", result.returncode == 0, output[-1200:])
    check("13 项全部通过", "pass 13" in output, output[-400:])


def test_build() -> None:
    print("\n[3] TypeScript 与 Vite 构建")
    if os.environ.get("AGENTCUT_SKIP_WEB_BUILD") == "1":
        print("  - 已按 AGENTCUT_SKIP_WEB_BUILD=1 跳过")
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
    check("dist/index.html 生成",
          (WEB / "dist" / "index.html").is_file(), output[-500:])


def main() -> None:
    test_files()
    test_node()
    test_build()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
