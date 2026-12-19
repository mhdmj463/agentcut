"""E4-6 区间锁定。

人工改过的片段写入 `locked: true`。之后的自动调整只允许：
  · 提示「这里有个更好的候选，但已锁定」；
  · 绝不覆盖内容。
"""

from __future__ import annotations

import json
from pathlib import Path


def set_locked(doc: dict, units: set[int], locked: bool = True) -> list[int]:
    """按单元号锁定/解锁片段，返回实际改到的单元号。"""
    changed = []
    for clip in doc.get("clips", []):
        unit = (clip.get("origin") or {}).get("unit")
        if unit in units:
            clip["locked"] = locked
            changed.append(unit)
    return changed


def find_clip(doc: dict, unit: int) -> int | None:
    for i, clip in enumerate(doc.get("clips", [])):
        if (clip.get("origin") or {}).get("unit") == unit:
            return i
    return None


def locked_units(doc: dict) -> list[int]:
    out = []
    for clip in doc.get("clips", []):
        if clip.get("locked"):
            unit = (clip.get("origin") or {}).get("unit")
            if unit is not None:
                out.append(unit)
    return out


def save(doc: dict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return out
