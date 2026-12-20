"""常规 CI 的「其余回归」批量执行器。

    python scripts/run_ci_tests.py                 # 跑全部
    python scripts/run_ci_tests.py test_e2.py      # 只跑指定脚本

为什么不用在 ci.yml 里写一长串步骤：几十个脚本逐个跑，失败时要把「哪个
脚本、哪一行断言」带回日志与注解里，写在 PowerShell 里既难读也不好维护。

排除的脚本与原因见 `docs/p5-05-ci-release.md` 3.1.1：需要 Concat 引擎、
需要安装包/管理员权限、需要模型缓存。这里显式列出来，避免以后误以为漏跑。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TESTS = [
    "test_corrections.py",
    "test_desktop_project.py",
    "test_desktop_shell.py",
    "test_e2.py",
    "test_e3.py",
    "test_imitation.py",
    "test_imitation_auto.py",
    "test_imitation_eval.py",
    "test_imitation_map.py",
    "test_p2.py",
    "test_p3_e2e_export.py",
    "test_p3_export.py",
    "test_p3_recovery.py",
    "test_p4_home.py",
    "test_p4_jobs.py",
    "test_p4_packaging.py",
    "test_p5_ci.py",
    "test_p5_community.py",
    "test_reference.py",
    "test_timeline_edit.py",
    "test_timeline_history.py",
    "test_v2_executor.py",
]

# 不在常规 CI 跑的脚本与原因（本地/发布前手跑）
EXCLUDED = {
    "test_e1.py": "真实调用 Concat 引擎",
    "test_e4.py": "需要已索引的本地素材库（素材不入库）",
    "test_p0.py": "真实调用 Concat 导出",
    "test_p1_api.py": "真实调用 Concat 生成代理片",
    "test_p4_quality.py": "需要 .agentcut/eval/release 报告（本地评测产物）",
    "test_p4_release.py": "需要安装包与管理员权限（静默安装/卸载）",
    "test_p4_models.py": "需要模型缓存，否则联网下载",
}

TAIL = 15


def run(name: str) -> tuple[int, list[str]]:
    path = ROOT / "scripts" / name
    if not path.is_file():
        return 127, [f"脚本不存在：{name}"]
    env = dict(os.environ)
    # runner 没有桌面会话；Electron 冒烟交给发布工作流的打包态验证。
    env.setdefault("AGENTCUT_SKIP_ELECTRON", "1")
    proc = subprocess.run([sys.executable, str(path)], cwd=str(ROOT),
                          capture_output=True, env=env)
    text = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    lines = [x for x in text.splitlines()]
    print(text, end="" if text.endswith("\n") else "\n")
    return proc.returncode, lines


def main(argv: list[str]) -> int:
    names = argv or TESTS
    print(f"共 {len(names)} 个脚本；排除 {len(EXCLUDED)} 个（见 "
          "docs/p5-05-ci-release.md 3.1.1）")
    failed: list[tuple[str, list[str]]] = []
    for name in names:
        print(f"\n---- {name} ----", flush=True)
        code, lines = run(name)
        if code != 0:
            failed.append((name, lines[-TAIL:]))

    if not failed:
        print(f"\n全部通过：{len(names)} 个脚本")
        return 0

    print(f"\n失败 {len(failed)}/{len(names)}：")
    detail: list[str] = []
    for name, tail in failed:
        print(f"\n---- {name} 尾 {len(tail)} 行 ----")
        print("\n".join(tail))
        head = " / ".join(x.strip() for x in tail[-2:])
        detail.append(f"{name}: {head}")
    message = "\n".join(detail)[:3500]
    message = (message.replace("%", "%25")
               .replace("\r", "%0D").replace("\n", "%0A"))
    print(f"::error title=regression failed::{message}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
