"""E4-5 两份 IR 的差异与改动说明。

只报**内容改动**（换素材、调入出点、变速、增删单元），
纯时间码顺延单独计数，避免一次局部改动刷出十几条噪音。

每条改动都带：
  · 改了什么（before / after）
  · 为什么（新片段的 origin.reason，或字段变化本身）
  · 依据哪句台词（origin.text）
  · decision：默认 accept，可通过 --reject 标记为 reject

拒绝改动后应回到 E4-6 把该单元锁定再局部重生成，而不是手动改 IR。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

TOL = 0.011


def _media_path(doc: dict, mid: str) -> str:
    for m in doc.get("media", []):
        if m.get("id") == mid:
            return m.get("path", "")
    return mid


def _basename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _key(clip: dict, idx: int) -> str:
    origin = clip.get("origin") or {}
    unit = origin.get("unit")
    return f"unit:{unit}" if unit is not None else f"idx:{idx}"


def _snap(doc: dict, clip: dict) -> dict:
    path = _media_path(doc, clip.get("media", ""))
    src_in = float(clip.get("srcIn", 0.0))
    src_out = float(clip.get("srcOut", 0.0))
    speed = float(clip.get("speed", 1.0))
    return {
        "media": clip.get("media"),
        "path": path,
        "basename": _basename(path),
        "srcIn": round(src_in, 3),
        "srcOut": round(src_out, 3),
        "tlIn": round(float(clip.get("tlIn", 0.0)), 3),
        "speed": speed,
        "duration": round((src_out - src_in) / speed, 3),
    }


def _reason(kind: str, a: dict | None, b: dict | None, origin: dict) -> str:
    parts = []
    if kind == "replace":
        parts.append(f"素材从「{a['basename']}」换成「{b['basename']}」")
    elif kind == "trim":
        parts.append(f"入出点从 [{a['srcIn']}..{a['srcOut']}] 调到 "
                     f"[{b['srcIn']}..{b['srcOut']}]")
    elif kind == "speed":
        parts.append(f"速度从 {a['speed']} 调到 {b['speed']}")
    elif kind == "add":
        parts.append("新增片段")
    elif kind == "remove":
        parts.append("移除片段")
    if origin.get("reason"):
        parts.append(f"依据：{origin['reason']}")
    if origin.get("degraded"):
        parts.append(f"降级说明：{origin['degraded']}")
    return "；".join(parts) or "字段变化"


def compute(a_doc: dict, b_doc: dict) -> dict:
    a_clips = {_key(c, i): c for i, c in enumerate(a_doc.get("clips", []))}
    b_clips = {_key(c, i): c for i, c in enumerate(b_doc.get("clips", []))}

    changes = []
    shifted = 0
    for key, b_clip in b_clips.items():
        b = _snap(b_doc, b_clip)
        a_clip = a_clips.get(key)
        if a_clip is None:
            changes.append(_change("add", key, None, b, b_clip, None))
            continue
        a = _snap(a_doc, a_clip)
        if a["media"] != b["media"]:
            changes.append(_change("replace", key, a, b, b_clip, a_clip))
        elif abs(a["srcIn"] - b["srcIn"]) > TOL \
                or abs(a["srcOut"] - b["srcOut"]) > TOL:
            changes.append(_change("trim", key, a, b, b_clip, a_clip))
        elif abs(a["speed"] - b["speed"]) > 1e-6:
            changes.append(_change("speed", key, a, b, b_clip, a_clip))
        elif abs(a["tlIn"] - b["tlIn"]) > TOL:
            shifted += 1
    for key, a_clip in a_clips.items():
        if key not in b_clips:
            changes.append(_change("remove", key, _snap(a_doc, a_clip), None,
                                   None, a_clip))

    for i, c in enumerate(changes, 1):
        c["id"] = i
        c["decision"] = "accept"
    return {
        "version": "0.1",
        "kind": "diff",
        "changes": changes,
        "shifted": shifted,
        "summary": {
            "changes": len(changes),
            "byKind": _count_kinds(changes),
            "shiftedOnly": shifted,
        },
    }


def _change(kind: str, key: str, a: dict | None, b: dict | None,
            b_clip: dict | None, a_clip: dict | None) -> dict:
    unit = key.split(":", 1)[1] if key.startswith("unit:") else None
    origin = (b_clip or a_clip or {}).get("origin") or {}
    return {
        "kind": kind,
        "key": key,
        "unitId": int(unit) if unit and unit.isdigit() else None,
        "text": origin.get("text") or "（未记录台词来源）",
        "before": a,
        "after": b,
        "reason": _reason(kind, a, b, origin),
    }


def _count_kinds(changes: list[dict]) -> dict:
    out: dict[str, int] = {}
    for c in changes:
        out[c["kind"]] = out.get(c["kind"], 0) + 1
    return out


def apply_decisions(report: dict, reject_ids: set[int]) -> dict:
    known = {c["id"] for c in report["changes"]}
    missing = reject_ids - known
    if missing:
        raise ValueError(f"不存在的改动 id：{sorted(missing)}")
    for c in report["changes"]:
        if c["id"] in reject_ids:
            c["decision"] = "reject"
    return report


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 逐条接受/拒绝

def _duration(clip: dict) -> float:
    return (float(clip["srcOut"]) - float(clip["srcIn"])) / float(
        clip.get("speed", 1.0))


def _ensure_media(merged: dict, base_doc: dict, clip: dict) -> None:
    """恢复旧片段时，素材可能不在新 IR 的 media 列表里。"""
    path = _media_path(base_doc, clip.get("media", ""))
    for m in merged.get("media", []):
        if m.get("path") == path:
            clip["media"] = m["id"]
            return
    new_id = f"mb{len(merged.setdefault('media', [])) + 1}"
    merged["media"].append({"id": new_id, "path": path})
    clip["media"] = new_id


def _remap_time(t: float, old: list[tuple[float, float, float]],
                new: dict[str, tuple[float, float]]) -> float:
    """把旧时间线时间点映射到重排后的时间线。"""
    for key, start, end in old:
        if key not in new:
            continue
        if start - 1e-6 <= t <= end + 1e-6:
            n_start, n_end = new[key]
            mapped = n_start + (t - start)
            return max(n_start, min(n_end, mapped))
    # 落在间隙：按前一个单元的位移量平移
    shift = 0.0
    for key, start, end in old:
        if end <= t and key in new:
            shift = new[key][0] - start
    return t + shift


def merge_choices(base_doc: dict, next_doc: dict,
                  reject_ids: set[int]) -> tuple[dict, dict]:
    """按 diff 的逐条决策合并两份 IR。

    默认全部接受（直接采用 next）；被拒绝的条目回退到 base：
      · add 被拒 → 不加入该片段；
      · remove 被拒 → 恢复旧片段；
      · replace / trim / speed 被拒 → 用旧片段内容填回新槽位。

    合并后重新顺序排布单轨时间码，并按单元区间平移字幕与标题。
    """
    report = compute(base_doc, next_doc)
    known = {c["id"] for c in report["changes"]}
    missing = set(reject_ids) - known
    if missing:
        raise ValueError(f"不存在的改动 id：{sorted(missing)}")

    base_clips = {_key(c, i): c for i, c in enumerate(base_doc.get("clips", []))}
    next_clips = {_key(c, i): c for i, c in enumerate(next_doc.get("clips", []))}

    tracks = {c.get("track") for c in next_doc.get("clips", [])}
    if len(tracks) > 1:
        raise ValueError("逐条合并目前只支持单视频轨 IR")

    change_by_key = {c["key"]: c for c in report["changes"]}
    chosen: dict[str, dict | None] = dict(next_clips)
    rejected_keys: set[str] = set()
    for cid in reject_ids:
        change = next(c for c in report["changes"] if c["id"] == cid)
        key = change["key"]
        rejected_keys.add(key)
        if change["kind"] == "add":
            chosen[key] = None
        elif key in base_clips:
            chosen[key] = copy.deepcopy(base_clips[key])

    order = list(next_clips.keys())
    for i, key in enumerate(base_clips.keys()):
        if key in next_clips:
            continue
        change = change_by_key.get(key)
        if change is None or change["id"] not in reject_ids:
            continue
        insert_at = 0
        for prev in reversed(list(base_clips.keys())[:i]):
            if prev in order:
                insert_at = order.index(prev) + 1
                break
        order.insert(insert_at, key)

    merged = copy.deepcopy(next_doc)
    old_span: list[tuple[str, float, float]] = []
    for key, clip in next_clips.items():
        start = float(clip.get("tlIn", 0.0))
        old_span.append((key, start, start + _duration(clip)))
    old_span.sort(key=lambda x: x[1])

    new_span: dict[str, tuple[float, float]] = {}
    cursor = 0.0
    new_clips = []
    for key in order:
        clip = chosen.get(key)
        if clip is None:
            continue
        clip = copy.deepcopy(clip)
        if key in rejected_keys and key in base_clips:
            _ensure_media(merged, base_doc, clip)
        dur = _duration(clip)
        clip["tlIn"] = round(cursor, 3)
        new_span[key] = (cursor, cursor + dur)
        cursor += dur
        new_clips.append(clip)
    merged["clips"] = new_clips

    def mapped(t: float) -> float:
        return round(_remap_time(t, old_span, new_span), 3)

    for cap in merged.get("captions", []):
        start, end = mapped(float(cap["tlIn"])), mapped(float(cap["tlOut"]))
        cap["tlIn"], cap["tlOut"] = start, max(start + 0.2, end)
    for title in merged.get("titles", []):
        start, end = mapped(float(title["tlIn"])), mapped(float(title["tlOut"]))
        title["tlIn"], title["tlOut"] = start, max(start + 0.2, end)

    for c in report["changes"]:
        if c["id"] in reject_ids:
            c["decision"] = "reject"
    merged["diff"] = report
    return merged, report
