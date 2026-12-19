"""构建公开评测集并跑分。

    python scripts/build_public_eval.py                # 复用已有素材
    python scripts/build_public_eval.py --refresh      # 重新生成片段与评测集
    python scripts/build_public_eval.py --strict       # 未达标时退出码 3
    python scripts/build_public_eval.py --json         # 打印机器可读报告

产物落在 `eval/public/`：素材登记、评测集、双人标注模板、report.json、
scorecard.md。素材默认由脚本生成（CC0），任何人无需下载即可复现。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.eval import public  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "eval" / "public"),
                        help="输出目录（默认 eval/public）")
    parser.add_argument("--refresh", action="store_true",
                        help="重新生成片段、评测集与标注模板")
    parser.add_argument("--strict", action="store_true",
                        help="未达标时以退出码 3 结束")
    parser.add_argument("--json", action="store_true",
                        help="只打印 report.json")
    args = parser.parse_args()

    try:
        report = public.run(args.out, refresh=args.refresh,
                            strict=args.strict)
    except SystemExit as exc:
        if args.json:
            path = Path(args.out) / public.REPORT_NAME
            if path.is_file():
                print(path.read_text(encoding="utf-8"))
        return int(exc.code or 3)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"构建失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"\n报告 {Path(args.out) / public.REPORT_NAME}")
        print(f"分数卡 {Path(args.out) / public.SCORECARD_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
