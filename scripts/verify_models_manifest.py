"""校验并回写 models.json。

    python scripts/verify_models_manifest.py            # 只校验，打印状态
    python scripts/verify_models_manifest.py --write    # 回写本机已安装模型的 SHA256
    python scripts/verify_models_manifest.py --json     # 机器可读

行为：
  · 结构/许可校验不过 → 退出码 1；
  · 已安装模型：计算文件 SHA256 与清单比对（未登记则回写）；
  · 未安装模型：保持 unverified，不伪造哈希。

退出码：0 通过；1 结构或许可问题；2 已登记文件与本地不一致。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.services import model_manifest, models  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true",
                        help="把本机已安装模型的文件与 SHA256 写回清单")
    parser.add_argument("--json", action="store_true", help="打印 JSON 结果")
    parser.add_argument("--manifest", help="清单路径（默认工程根 models.json）")
    args = parser.parse_args()

    path = Path(args.manifest) if args.manifest else None
    try:
        doc = model_manifest.load(path)
    except (OSError, ValueError) as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 1

    issues = model_manifest.validate(doc)
    if issues:
        print(f"清单校验失败（{len(issues)} 项）：")
        for item in issues:
            print(f"  - {item}")
        return 1

    if args.write:
        model_manifest.refresh(doc, models._detect, write=True, path=path)
    else:
        model_manifest.refresh(doc, models._detect, write=False,
                               log=lambda _: None)

    results = [model_manifest.verify_entry(item, models._detect)
               for item in doc.get("models") or []]
    mismatched = [r for r in results if r["status"] == "mismatch"]

    if args.json:
        print(json.dumps({"results": results, "issues": issues},
                         ensure_ascii=False, indent=2))
    else:
        for item, r in zip(doc.get("models") or [], results):
            print(f"{item['id']:<16} {r['status']:<12} "
                  f"files={r['checked']} dir={r['dir'] or '—'}")
            for msg in r["mismatches"][:3]:
                print(f"  ! {msg}")

    return 2 if mismatched else 0


if __name__ == "__main__":
    raise SystemExit(main())
