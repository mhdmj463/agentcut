"""E13-5 零基础一键全自动的纯函数部分。

服务层编排在 `agentcut/services/auto.py`，这里只放可单测的决策与
IR 补全逻辑：

  · `default_duration`：默认跟参考时长，上限 90 秒（§5.2）；
  · `attach_captions`：按最终方案的节拍把模板脚本切成字幕，样式跟
    参考字幕位置，识别不到时用 lecture 默认样式；
  · `caption_style`：把 ReferenceProfile 的保守字幕信息映射成
    Concat 预设名与纵向位置。

约束：不复制参考台词；字幕文本来自模仿计划生成的模板脚本。
"""

from __future__ import annotations

import copy
from typing import Any

from .model import BeatPlan, Target

MAX_AUTO_DURATION = 90.0   # 默认目标时长上限（秒）
CAPTION_MAX_CHARS = 16     # 单条字幕的最大全角字数（按 0.055 字号估算）
BOTTOM_OFFSET = 0.82
TOP_OFFSET = 0.14
CENTER_OFFSET = 0.5
_PUNCT = "，。！？；、,.!?; "
_PRESETS = ("lecture", "vlog")


def default_duration(profile) -> float:
    """默认目标时长：跟参考，但不超过 90 秒。"""
    return round(min(float(profile.source.duration), MAX_AUTO_DURATION), 3)


def caption_style(target: Target,
                  caption_info: dict[str, Any] | None = None
                  ) -> tuple[str, float]:
    """返回 (Concat 字幕预设, offsetY)。

    参考拆解 v1 只能给出保守的 present/position/style；位置可读时跟随，
    样式名不在已知预设内时回落到 lecture。
    """
    info = caption_info or {}
    preset = str(info.get("style") or "lecture").strip().lower()
    if preset not in _PRESETS:
        preset = "lecture"
    position = str(info.get("position") or "bottom").strip().lower()
    if "top" in position:
        offset = TOP_OFFSET
    elif "center" in position or "middle" in position:
        offset = CENTER_OFFSET
    else:
        offset = BOTTOM_OFFSET
    return preset, offset


def attach_captions(ir: dict[str, Any], beats: list[BeatPlan],
                    target: Target, *,
                    caption_info: dict[str, Any] | None = None) -> dict:
    """把模板脚本按节拍写成字幕，返回新的 IR 文档。"""
    doc = copy.deepcopy(ir)
    if not target.captions:
        doc["captions"] = []
        return doc

    captions: list[dict[str, Any]] = []
    for beat in beats:
        chunks = _chunk_text(beat.script.text, CAPTION_MAX_CHARS)
        if not chunks:
            continue
        total_chars = sum(len(c) for c in chunks) or 1
        cursor = float(beat.start)
        for i, chunk in enumerate(chunks):
            if i == len(chunks) - 1:
                end = float(beat.end)
            else:
                end = round(cursor + beat.duration * len(chunk) / total_chars, 3)
                if end <= cursor:
                    end = round(cursor + 0.3, 3)
            captions.append({
                "id": f"cap_{beat.id}_{i + 1}",
                "text": chunk,
                "tlIn": round(cursor, 3),
                "tlOut": round(max(end, cursor + 0.2), 3),
            })
            cursor = end

    preset, offset = caption_style(target, caption_info)
    doc["captions"] = captions
    doc["captionStyle"] = {"style": preset, "offsetY": offset}
    return doc


def _chunk_text(text: str, max_chars: int) -> list[str]:
    """按标点优先切字幕；没有标点时按最大字数硬切。"""
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return []
    chunks: list[str] = []
    while len(cleaned) > max_chars:
        window = cleaned[:max_chars + 1]
        cut = max_chars
        for i in range(len(window) - 1, max(3, max_chars // 2), -1):
            if window[i - 1] in _PUNCT:
                cut = i
                break
        head = cleaned[:cut].rstrip(_PUNCT)
        if head:
            chunks.append(head)
        cleaned = cleaned[cut:].lstrip(_PUNCT)
    if cleaned:
        chunks.append(cleaned)
    return chunks


__all__ = [
    "MAX_AUTO_DURATION", "CAPTION_MAX_CHARS",
    "default_duration", "caption_style", "attach_captions",
]
