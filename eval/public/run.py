"""公开评测集一键跑分（P5-3）。

    python eval/public/run.py            # 复用已有素材，打印分数卡
    python eval/public/run.py --refresh  # 重新生成片段与评测集
    python eval/public/run.py --json     # 机器可读报告
    python eval/public/run.py --strict   # 未达标退出码 3（用于 CI）

任何人都能在干净环境复现：默认素材由脚本生成（CC0），不依赖外部下载。
人工标注仍需真人完成，未达标时分数卡会明确写出原因。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agentcut.eval import public  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentCut 公开评测集跑分")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent),
                        help="评测集目录（默认本目录）")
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
        print(f"跑分失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"\n分数卡 {Path(args.out) / public.SCORECARD_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
