"""三个模仿方案：忠实 / 平衡 / 快速。

方案只改变策略参数，不改变「只迁移结构、不复制内容」的约束：
  · 忠实：节拍与节奏最接近参考，检索更细，不做素材复用；
  · 平衡：保留 hook / cta 与总时长，镜头拉长、视觉重新组织；
  · 快速：合并中段节拍、减少镜头、优先复用现有素材。

每个方案都产出 IR v2 骨架与成本/缺口预估，供用户选择后再进 E13-4。
"""

from __future__ import annotations

import copy
from collections import Counter
from typing import Any

from ..reference.model import ReferenceProfile
from .ir_builder import build_ir
from .model import (
    BeatPlan, KeepChange, MediaNeed, ScriptBrief, Skeleton, Target, Variant,
    VariantEstimate,
)

VARIANT_SPECS: list[dict[str, Any]] = [
    {
        "id": "faithful",
        "name": "忠实",
        "description": "结构、节奏与字幕风格最接近参考；素材全部重新检索。",
        "policies": {
            "structureFidelity": "high",
            "shotLengthFactor": 1.0,
            "retrievalTop": 5,
            "reuseMedia": False,
            "captionStyle": "follow-reference",
            "transitions": "follow-reference",
            "beatPolicy": "keep",
        },
        "keep": [
            ("结构角色序列", "按参考的节拍角色与顺序复制，只迁移结构"),
            ("节拍时长比例", "各节拍按原比例缩放，保留参考的叙事权重"),
            ("镜头节奏", "镜头长度以参考中位镜头为基准，不主动拉长"),
            ("字幕与转场偏好", "字幕样式跟参考，转场以参考的硬切为主"),
        ],
        "change": [
            ("台词/文案", "不复制参考台词，按用户主题重新生成"),
            ("画面素材", "只使用用户本地素材，不复制参考画面"),
            ("音频", "不复制参考音频，骨架阶段静音"),
        ],
    },
    {
        "id": "balanced",
        "name": "平衡",
        "description": "保留钩子与整体节奏，镜头略拉长，视觉重新组织。",
        "policies": {
            "structureFidelity": "medium",
            "shotLengthFactor": 1.25,
            "retrievalTop": 3,
            "reuseMedia": True,
            "captionStyle": "follow-reference",
            "transitions": "cut",
            "beatPolicy": "keep",
        },
        "keep": [
            ("首尾节拍", "保留 hook 与 cta，保证开场和收尾仍像参考"),
            ("总时长与画幅", "目标时长/画幅与用户设定一致"),
            ("字幕开启", "保留字幕，样式可跟参考"),
        ],
        "change": [
            ("镜头长度", "镜头平均拉长 25%，减少素材压力"),
            ("景别组合", "按检索结果重新组织，不再逐拍复刻参考景别"),
            ("转场", "统一为硬切，降低渲染与匹配成本"),
        ],
    },
    {
        "id": "fast",
        "name": "快速",
        "description": "优先现有素材：合并中段节拍、减少镜头、弱化风格匹配。",
        "policies": {
            "structureFidelity": "low",
            "shotLengthFactor": 1.8,
            "retrievalTop": 1,
            "reuseMedia": True,
            "captionStyle": "lecture",
            "transitions": "cut",
            "beatPolicy": "merge-middle",
        },
        "keep": [
            ("hook 与 cta", "只保留开场钩子和结尾行动号召"),
            ("总时长", "总时长不变，避免重新配乐/配音"),
            ("用户主题", "文案仍围绕用户主题"),
        ],
        "change": [
            ("中段节拍", "中段多个节拍合并为一个论点，结构更粗"),
            ("镜头数量", "镜头平均拉长 80%，镜头数明显减少"),
            ("素材策略", "优先复用现有素材，检索深度降到 1"),
            ("风格匹配", "不做参考风格匹配，字幕用默认 lecture 样式"),
        ],
    },
]


def build_variants(skeleton: Skeleton, profile: ReferenceProfile,
                   target: Target,
                   available_shots: int | None = None) -> list[Variant]:
    variants: list[Variant] = []
    for spec in VARIANT_SPECS:
        policies = dict(spec["policies"])
        beats = _make_beats(skeleton.beats, policies["beatPolicy"], profile)
        estimate = _estimate(beats, profile, available_shots, policies)
        gaps = []
        if estimate.gaps:
            gaps.append({
                "kind": "library_shortfall",
                "count": estimate.gaps,
                "reason": f"素材库 {available_shots} 个镜头，估算需要 "
                          f"{estimate.shots_needed} 个；E13-4 会依次降级",
            })
        fallbacks = [{
            "beatId": b.id,
            "kind": "text_card",
            "reason": "E13-3 骨架阶段以文字卡占位；E13-4 检索到素材后替换",
        } for b in beats]
        variants.append(Variant(
            id=spec["id"],
            name=spec["name"],
            description=spec["description"],
            policies=policies,
            beats=beats,
            estimate=estimate,
            keep=[_kc("keep", item, reason)
                  for item, reason in spec["keep"]],
            change=[_kc("change", item, reason)
                    for item, reason in spec["change"]],
            fallbacks=fallbacks,
            gaps=gaps,
            ir=build_ir(beats, target, spec["id"]),
        ))
    return variants


# ---------------------------------------------------------------------------
# 节拍变换
# ---------------------------------------------------------------------------

def _make_beats(beats: list[BeatPlan], policy: str,
                profile: ReferenceProfile) -> list[BeatPlan]:
    if policy != "merge-middle" or len(beats) < 3:
        return copy.deepcopy(beats)
    middle = beats[1:-1]
    merged = _merge_middle(middle, profile)
    return [copy.deepcopy(beats[0]), merged, copy.deepcopy(beats[-1])]


def _merge_middle(middle: list[BeatPlan],
                  profile: ReferenceProfile) -> BeatPlan:
    roles = {b.role for b in middle}
    role = middle[0].role if len(roles) == 1 else "point"
    duration = round(middle[-1].end - middle[0].start, 3)
    target_chars = sum(b.script.target_chars for b in middle)
    text = " ".join(dict.fromkeys(b.script.text for b in middle if b.script.text))
    if target_chars and len(text) > target_chars:
        text = text[:target_chars].rstrip("，。！？、,. ") + "…"
    rate = max(1.0, float(profile.audio.speech_rate or 4.5))
    keywords = _unique(x for b in middle for x in b.script.keywords)
    semantic = " ".join(_unique(
        q for b in middle for q in (b.script.semantic_query, b.media.query)
        if q))
    sizes = Counter(b.media.shot_size for b in middle)
    brief = ScriptBrief(
        text=text,
        keywords=keywords[:8],
        target_chars=target_chars,
        pattern="merged",
        estimated_seconds=round(len(text) / rate, 2),
        source="template+merge",
        semantic_query=semantic,
    )
    media = MediaNeed(
        query=semantic or text,
        keywords=keywords[:8],
        shot_size=sizes.most_common(1)[0][0] if sizes else "中景",
        duration=duration,
        broll=any(b.media.broll for b in middle),
        role=role,
    )
    intent = "；".join(_unique(
        b.intent for b in middle if b.intent)) or "合并中段节拍"
    return BeatPlan(
        id=middle[0].id,
        role=role,
        start=middle[0].start,
        end=middle[-1].end,
        intent=intent,
        source_beat_ids=[x for b in middle for x in b.source_beat_ids],
        script=brief,
        media=media,
    )


def _unique(items) -> list[str]:
    return list(dict.fromkeys(str(x) for x in items if x))


# ---------------------------------------------------------------------------
# 成本/缺口预估
# ---------------------------------------------------------------------------

def _estimate(beats: list[BeatPlan], profile: ReferenceProfile,
              available_shots: int | None,
              policies: dict[str, Any]) -> VariantEstimate:
    median = float(profile.pacing.median_shot or 0.0)
    if median <= 0:
        ref_shots = len(profile.pacing.shot_lengths)
        median = (float(profile.source.duration) / ref_shots
                  if ref_shots else 2.5)
    median = min(8.0, max(0.8, median))
    shot_length = max(0.8, median * float(
        policies.get("shotLengthFactor", 1.0)))
    shots = sum(max(1, int(round(b.duration / shot_length)))
                for b in beats)
    gaps = max(0, shots - available_shots) if available_shots is not None else 0
    total = sum(b.duration for b in beats)
    render = round(2.0 + shots * 0.35 + total * 0.08, 1)
    return VariantEstimate(
        beat_count=len(beats),
        duration=round(total, 3),
        shots_needed=shots,
        text_cards=len(beats),
        gaps=gaps,
        render_seconds=render,
        external_material=gaps > 0,
        available_shots=available_shots,
    )


def _kc(kind: str, item: str, reason: str) -> KeepChange:
    return KeepChange(kind=kind, item=item, reason=reason)


__all__ = ["VARIANT_SPECS", "build_variants"]
