"""CLI 输出编码回归：任何 locale 下都不能因为打印中文而崩。

    python scripts/test_cli_stdio.py

背景：PyInstaller 冻结出来的 sidecar 不认 PYTHONIOENCODING / PYTHONUTF8，
在 cp1252 的 Windows runner 上 stdout 仍是 cp1252，`print("AgentCut 服务…")`
直接抛 UnicodeEncodeError，打包态启动即崩（release 冒烟挂 180s）。

cli.main 现在主动把 stdout/stderr 切到 UTF-8 + backslashreplace，本脚本用
ASCII 环境复现当时的条件并验证不再崩溃。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def run_help(extra_env: dict[str, str]) -> subprocess.CompletedProcess:
    """在指定编码环境下跑 `agentcut --help`，返回原始字节结果。"""
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env.update(extra_env)
    return subprocess.run([sys.executable, "-m", "agentcut", "--help"],
                          capture_output=True, env=env, cwd=str(ROOT))


def main() -> int:
    print("CLI 输出编码回归")

    hostile = run_help({"PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0"})
    stderr = hostile.stderr.decode("utf-8", "replace")
    check("ASCII 环境下退出码为 0", hostile.returncode == 0,
          f"exit={hostile.returncode} stderr={stderr[-300:]}")
    check("没有 UnicodeEncodeError", "UnicodeEncodeError" not in stderr,
          stderr[-300:])
    try:
        text = hostile.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        check("输出可按 UTF-8 解码", False, str(exc))
        return 1
    check("输出可按 UTF-8 解码", True)
    check("中文说明完整", "驱动的剪辑工具" in text,
          text[-200:])

    default = run_help({})
    check("默认环境退出码为 0", default.returncode == 0,
          default.stderr.decode("utf-8", "replace")[-300:])
    try:
        default.stdout.decode("utf-8")
        ok = True
    except UnicodeDecodeError:
        ok = False
    check("默认环境输出也是 UTF-8", ok)

    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
