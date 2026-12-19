"""IR v1 → v2 迁移器（纯函数）。

规则见 `docs/p2-03-ir-v2.md` 第 5 节：
  · 缺 `irVersion` 视为 1.0，迁移后写 `"2.0"`；
  · tracks 按数组顺序补 `order`，补静音/隐藏/锁定/音量/透明度默认值；
  · clips / titles / captions 缺 id 时按位置生成稳定 id；
  · clips 补单位 transform、空关键帧、空速度曲线、空特效/蒙版等；
  · origin / captionStyle 原样保留。

同一输入必然同一输出，不修改入参；迁移后立即用 V2Plan 校验。
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from .ir_v2 import V2Plan, version_major
from .ir import PlanError

_TRANSFORM_DEFAULTS = {
    "scale": 1.0, "offsetX": 0.0, "offsetY": 0.0,
    "rotation": 0.0, "stretchX": 1.0, "stretchY": 1.0,
}


def needs_migration(doc: dict[str, Any]) -> bool:
    return version_major(doc.get("irVersion") or "1.0") != 2


def migrate_doc(doc: dict[str, Any], validate: bool = True) -> dict[str, Any]:
    """返回新的 v2 文档；入参保持不变。"""
    major = version_major(doc.get("irVersion") or "1.0")
    if major not in (1, 2):
        raise PlanError(
            f"irVersion={doc.get('irVersion')!r} 不可识别（支持 1.x / 2.x）")

    out = copy.deepcopy(doc)
    out["irVersion"] = "2.0"

    project = out.setdefault("project", {})
    project.setdefault("colorSpace", "sdr")
    project.setdefault("audioSampleRate", 48000)

    for i, track in enumerate(out.setdefault("tracks", [])):
        track.setdefault("kind", "video")
        track.setdefault("order", i)
        track.setdefault("muted", False)
        track.setdefault("hidden", False)
        track.setdefault("locked", False)
        track.setdefault("volume", 1.0)
        track.setdefault("opacity", 1.0)

    used = {c.get("id") for c in out.get("clips", []) if c.get("id")}
    for i, clip in enumerate(out.setdefault("clips", [])):
        if not clip.get("id"):
            clip["id"] = _next_id(used, "c", i)
        used.add(clip["id"])
        transform = clip.setdefault("transform", {})
        for key, value in _TRANSFORM_DEFAULTS.items():
            transform.setdefault(key, value)
        clip.setdefault("opacity", 1.0)
        clip.setdefault("volume", 1.0)
        clip.setdefault("fadeIn", 0.0)
        clip.setdefault("fadeOut", 0.0)
        clip.setdefault("keyframes", {})
        clip.setdefault("speedCurve", [])
        clip.setdefault("transitionIn", None)
        clip.setdefault("transitionOut", None)
        clip.setdefault("effects", [])
        clip.setdefault("masks", [])
        clip.setdefault("stabilize", None)
        clip.setdefault("locked", False)
        clip.setdefault("manual", False)

    used = {t.get("id") for t in out.get("titles", []) if t.get("id")}
    for i, title in enumerate(out.setdefault("titles", [])):
        if not title.get("id"):
            title["id"] = _next_id(used, "ttl", i)
        used.add(title["id"])

    used = {c.get("id") for c in out.get("captions", []) if c.get("id")}
    for i, caption in enumerate(out.setdefault("captions", [])):
        if not caption.get("id"):
            caption["id"] = _next_id(used, "cap", i)
        used.add(caption["id"])
        caption.setdefault("words", [])

    out.setdefault("markers", [])
    out.setdefault("render", {})
    out.setdefault("overrides", [])

    if validate:
        V2Plan.from_dict(out).validate()
    return out


def _next_id(used: set[str], prefix: str, index: int) -> str:
    candidate = f"{prefix}_{index + 1}"
    k = 2
    while candidate in used:
        candidate = f"{prefix}_{index + 1}_{k}"
        k += 1
    return candidate


def migrate_file(src: str | Path, dst: str | Path | None = None,
                 validate: bool = True) -> dict[str, Any]:
    doc = json.loads(Path(src).read_text(encoding="utf-8"))
    out = migrate_doc(doc, validate=validate)
    if dst is not None:
        path = Path(dst)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    """`python -m agentcut.migrate plan.json [--out plan.v2.json] [--check]`。"""
    parser = argparse.ArgumentParser(prog="agentcut.migrate",
                                     description="Timeline IR v1 → v2 迁移")
    parser.add_argument("plan", help="输入 IR JSON")
    parser.add_argument("--out", help="输出路径；省略则打印到标准输出")
    parser.add_argument("--check", action="store_true",
                        help="只检查版本，不写文件")
    parser.add_argument("--no-validate", action="store_true",
                        help="跳过迁移后的 v2 校验")
    args = parser.parse_args(argv)

    doc = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    major = version_major(doc.get("irVersion") or "1.0")
    if args.check:
        if major not in (1, 2):
            print(f"不可识别的 irVersion：{doc.get('irVersion')!r}")
            return 1
        state = "需要迁移" if major != 2 else "已是 v2"
        print(f"irVersion={doc.get('irVersion') or '1.0'}（{state}）")
        return 0

    out = migrate_doc(doc, validate=not args.no_validate)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        print(f"已写入 {path}")
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["needs_migration", "migrate_doc", "migrate_file", "main"]
