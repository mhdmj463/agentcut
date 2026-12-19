"""示例插件：给每条字幕加前缀 "[P]"。

约定：从 argv[1] 读入 IR v2 JSON，把修改后的 IR v2 JSON 写到 stdout。
不要在这里做网络请求、读写素材或调用 Concat。
"""

import json
import sys


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：python main.py <ir.json>", file=sys.stderr)
        return 2
    with open(sys.argv[1], encoding="utf-8-sig") as fh:
        plan = json.load(fh)

    count = 0
    for caption in plan.get("captions") or []:
        text = caption.get("text")
        if isinstance(text, str) and not text.startswith("[P]"):
            caption["text"] = f"[P] {text}"
            count += 1

    json.dump(plan, sys.stdout, ensure_ascii=False)
    print(f"已处理 {count} 条字幕", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
