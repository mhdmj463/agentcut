"""E1 回归测试：结构性一致 + IR 校验。

    python scripts/test_e1.py

不比对视频字节（NVENC 输出本身不保证逐字节相同），只比对
「同一份 IR 两次构建出的时间线结构是否完全一致」——这才是我们要的确定性。
"""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agentcut.adapter import ConcatError, StdioAdapter  # noqa: E402
from agentcut.executor import build  # noqa: E402
from agentcut.ir import Plan, PlanError  # noqa: E402

CONCAT_BIN = r"D:\Programs\Concat\concat.exe"
LOCATION = r"C:\Users\moyu\agentcut-test"
PLAN = ROOT / "examples" / "demo.json"

failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'✓' if cond else '✗'} {name}" + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def normalize(summary: dict) -> list[tuple]:
    clips = [c for c in summary.get("timeline", {}).get("clips", [])
             if c.get("kind") == "video"]
    return sorted(
        (round(float(c["start"]), 3), round(float(c["end"]), 3),
         round(float(c["duration"]), 3), round(float(c.get("speed", 1)), 3))
        for c in clips
    )


def test_validation() -> None:
    print("\n[1] IR 校验")
    raw = {
        "project": {"name": "bad", "fps": 30},
        "media": [{"id": "m", "path": "x.mp4"}],
        "tracks": [{"id": "t"}],
        "clips": [
            {"media": "m", "track": "t", "srcIn": 0, "srcOut": 10, "tlIn": 0},
            {"media": "m", "track": "t", "srcIn": 0, "srcOut": 10, "tlIn": 5},
        ],
    }
    try:
        Plan.from_dict(raw).validate()
        check("同轨重叠应被拒绝", False, "没有抛错")
    except PlanError as e:
        check("同轨重叠应被拒绝", "重叠" in str(e), str(e))

    raw["clips"] = [{"media": "m", "track": "t", "srcIn": 10, "srcOut": 5, "tlIn": 0}]
    try:
        Plan.from_dict(raw).validate()
        check("srcOut<=srcIn 应被拒绝", False, "没有抛错")
    except PlanError as e:
        check("srcOut<=srcIn 应被拒绝", "srcOut" in str(e), str(e))

    raw["clips"] = [{"media": "nope", "track": "t", "srcIn": 0, "srcOut": 5, "tlIn": 0}]
    try:
        Plan.from_dict(raw).validate()
        check("引用不存在的素材应被拒绝", False, "没有抛错")
    except PlanError as e:
        check("引用不存在的素材应被拒绝", "media" in str(e), str(e))


def test_determinism() -> None:
    print("\n[2] 同一 IR 两次构建")
    plan = Plan.load(PLAN)
    stamp = datetime.datetime.now().strftime("%H%M%S")
    with StdioAdapter(CONCAT_BIN) as a:
        r1 = build(a, plan, LOCATION, name=f"det-a-{stamp}", export=False)
        r2 = build(a, plan, LOCATION, name=f"det-b-{stamp}", export=False)
        s1, s2 = a.read(r1.folder), a.read(r2.folder)

    check("第一次构建校验通过", r1.ok, str(r1.issues))
    check("第二次构建校验通过", r2.ok, str(r2.issues))
    check("两次时间线结构完全一致", normalize(s1) == normalize(s2),
          f"\n    A={normalize(s1)}\n    B={normalize(s2)}")
    check("总时长一致",
          abs(float(s1["timeline"]["duration"]) - float(s2["timeline"]["duration"])) < 1e-3)

    print(f"    工程 A: {r1.folder}")
    print(f"    工程 B: {r2.folder}")


def main() -> int:
    test_validation()
    try:
        test_determinism()
    except ConcatError as e:
        print(f"\n!! ConcatError: {e}")
        return 1
    print(f"\n{'全部通过' if not failures else f'{len(failures)} 项失败'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
