"""P3-4 撤销/重做回归。

    python scripts/test_timeline_history.py

覆盖：
  1. 命令栈与 UI 接入的静态检查；
  2. Node 单测（空栈、恢复快照、清空重做、100 步上限、连续 20 步）；
  3. `npm run build` 的 TypeScript 与打包检查。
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
    print("\n[1] 命令栈与 UI 接入")
    history = WEB / "src" / "timeline" / "history.ts"
    tests = WEB / "tests" / "history.test.mjs"
    view = WEB / "src" / "views" / "TimelineView.tsx"
    component = WEB / "src" / "components" / "Timeline.tsx"

    for path in (history, tests, view, component):
        check(f"{path.name} 存在", path.is_file())

    source = history.read_text(encoding="utf-8")
    for name in ("emptyHistory", "makeCommand", "pushCommand",
                 "undoCommand", "redoCommand", "canUndo", "canRedo"):
        check(f"history.ts 导出 {name}", f"export function {name}" in source)
    check("默认栈上限 100", "limit = 100" in source)

    view_src = view.read_text(encoding="utf-8")
    check("视图接入撤销", "undoCommand(" in view_src)
    check("视图接入重做", "redoCommand(" in view_src)
    check("快捷键 Ctrl+Z", 'key === "z"' in view_src)
    check("快捷键 Ctrl+Y", 'key === "y"' in view_src)
    check("撤销/重做按钮", "↶ 撤销" in view_src and "↷ 重做" in view_src)
    check("打开项目清空历史", "applyHistory(emptyHistory())" in view_src)
    check("命令记录带选区/播放头", "selectedId" in view_src and "recordCommand(" in view_src)

    comp = component.read_text(encoding="utf-8")
    check("拖拽结束提交命令", "onCommit(" in comp)
    check("手势合并为一条命令", "state.preview !== state.base" in comp)


def test_node() -> None:
    print("\n[2] Node 命令栈单测")
    node = shutil.which("node")
    if not node:
        print("  - 未安装 Node，跳过")
        return
    result = subprocess.run(
        [node, "--test", "tests/history.test.mjs"],
        cwd=str(WEB), capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    check("node --test 通过", result.returncode == 0, output[-1200:])
    check("5 项全部通过", "pass 5" in output, output[-400:])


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
