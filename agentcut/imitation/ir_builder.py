"""把模仿计划的节拍落成 IR v2 骨架。

E13-3 还没有素材映射，因此骨架里没有视频片段：每个节拍是一条
文字卡（title），markers 记录节拍角色。这样生成的 IR 可以直接过
`V2Plan.validate()`，也能交给 Concat 预览结构与时长。

E13-4 会把检索到的片段插进 `v1` 轨，并把文字卡保留为缺口降级。
"""

from __future__ import annotations

from typing import Any

from ..ir_v2 import IR_VERSION, V2Plan
from .model import BeatPlan, Target

CARD_STYLE = {
    "fontSize": 0.065,
    "fontWeight": 700,
    "color": "#FFFFFF",
    "align": "center",
    "strokeWidth": 0.015,
    "strokeColor": "#000000",
}


def build_ir(beats: list[BeatPlan], target: Target,
             variant_id: str) -> dict[str, Any]:
    """生成只含文字卡的 IR v2 骨架，并做一次自校验。"""
    titles = [{
        "id": f"ttl_{b.id}",
        "text": b.script.text,
        "tlIn": b.start,
        "tlOut": b.end,
        "offsetY": 0.5,
        "style": dict(CARD_STYLE),
    } for b in beats]
    markers = [{
        "at": b.start,
        "label": b.role,
        "beatId": b.id,
        "intent": b.intent,
    } for b in beats]

    doc: dict[str, Any] = {
        "irVersion": IR_VERSION,
        "project": {
            "name": f"imitation-{variant_id}",
            "fps": target.fps,
            "width": target.width,
            "height": target.height,
            "colorSpace": "sdr",
            "audioSampleRate": 48000,
        },
        "media": [],
        "tracks": [{"id": "v1", "kind": "video", "name": "主画面",
                    "order": 0}],
        "clips": [],
        "titles": titles,
        "captions": [],
        "markers": markers,
        "render": {"codec": "h264"},
        "overrides": [],
    }
    V2Plan.from_dict(doc).validate()
    return doc


__all__ = ["CARD_STYLE", "build_ir"]
