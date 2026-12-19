"""模仿计划编排：ReferenceProfile → ImitationPlan。

这里只做组合与解释，不重复骨架/方案/IR 的具体逻辑：
  1. `make_target` 合并用户输入与参考默认值；
  2. `normalize` 生成归一化节拍骨架与脚本/检索占位；
  3. `build_variants` 产出忠实/平衡/快速三个方案及 IR v2 骨架；
  4. `build_report` 汇总保留/改变清单、风险与决策理由。
"""

from __future__ import annotations

from typing import Any

from ..reference.model import ReferenceProfile
from .model import (
    ImitationPlan, ImitationReport, KeepChange, Skeleton, Target, Variant,
)
from .skeleton import make_target, normalize
from .variants import build_variants


def build_imitation(profile: ReferenceProfile, *, topic: str = "",
                    duration: float | None = None,
                    aspect: str | None = None, fps: float | None = None,
                    captions: bool | None = None,
                    music: bool | None = None,
                    available_shots: int | None = None) -> ImitationPlan:
    """生成完整模仿计划；`available_shots` 仅用于缺口估算，不触发检索。"""
    target = make_target(
        profile, topic=topic, duration=duration, aspect=aspect, fps=fps,
        captions=captions, music=music,
    )
    skeleton = normalize(profile, target)
    variants = build_variants(
        skeleton, profile, target, available_shots=available_shots)
    report = build_report(profile, target, skeleton, variants, available_shots)
    plan = ImitationPlan(
        source={
            "kind": profile.source.kind,
            "path": profile.source.path,
            "duration": profile.source.duration,
            "fps": profile.source.fps,
            "width": profile.source.width,
            "height": profile.source.height,
            "language": profile.source.language,
            "confidence": dict(profile.confidence),
            "pacing": {
                "cutsPerMinute": profile.pacing.cuts_per_minute,
                "medianShot": profile.pacing.median_shot,
                "shotLengths": list(profile.pacing.shot_lengths),
            },
        },
        target=target,
        skeleton=skeleton,
        variants=variants,
        report=report,
        constraints=dict(profile.constraints),
    )
    plan.validate()
    return plan


def build_report(profile: ReferenceProfile, target: Target,
                 skeleton: Skeleton, variants: list[Variant],
                 available_shots: int | None) -> ImitationReport:
    conf = profile.confidence or {}
    caption = profile.visual.captions or {}
    retained: list[KeepChange] = [
        KeepChange(
            "keep", "结构角色序列",
            "按参考的节拍角色与顺序复制；目标过短时合并中段节拍",
            [b.role for b in skeleton.beats],
        ),
        KeepChange(
            "keep", "节拍时长比例",
            "按目标总长等比归一化，保留各节拍的相对权重",
            [round(b.duration, 3) for b in skeleton.beats],
        ),
    ]
    if profile.pacing.cuts_per_minute:
        retained.append(KeepChange(
            "keep", "镜头节奏",
            f"参考节奏可直接测量（置信度 {conf.get('pacing', 0.0):.2f}）",
            {
                "cutsPerMinute": profile.pacing.cuts_per_minute,
                "medianShot": profile.pacing.median_shot,
            },
        ))
    if target.captions and caption:
        retained.append(KeepChange(
            "keep", "字幕样式",
            f"参考字幕：{caption.get('position', '底部')} / "
            f"{caption.get('style', '默认')}",
            dict(caption),
        ))
    if profile.audio.loudness_lufs is not None:
        retained.append(KeepChange(
            "keep", "音频响度目标",
            "按参考响度做混音目标，不复制参考音频",
            profile.audio.loudness_lufs,
        ))

    changed: list[KeepChange] = [
        KeepChange(
            "change", "台词/文案",
            "只模仿结构，不复制参考台词；全部按用户主题重写",
        ),
        KeepChange(
            "change", "画面素材",
            "只使用本地素材或文字卡，不复制参考画面",
        ),
        KeepChange(
            "change", "原声/音乐",
            "不复制参考音频；骨架阶段静音，后续匹配本地曲库",
        ),
    ]
    ratio = target.duration / float(profile.source.duration)
    if abs(target.duration - profile.source.duration) > 0.05:
        changed.append(KeepChange(
            "change", "总时长",
            f"参考 {profile.source.duration:.2f}s → 目标 "
            f"{target.duration:.2f}s（{ratio:.2f}x）",
            target.duration,
        ))
    if (profile.source.width and profile.source.height
            and (profile.source.width != target.width
                 or profile.source.height != target.height)):
        changed.append(KeepChange(
            "change", "画幅",
            f"参考 {profile.source.width}x{profile.source.height} → 目标 "
            f"{target.width}x{target.height}",
            target.aspect,
        ))

    risks: list[dict[str, Any]] = []
    if conf.get("structure", 1.0) < 0.5:
        risks.append({
            "kind": "low_confidence", "field": "structure",
            "value": conf.get("structure"),
            "reason": "参考结构置信度低，节拍角色可能不准，建议人工核对",
        })
    if conf.get("pacing", 1.0) < 0.5:
        risks.append({
            "kind": "low_confidence", "field": "pacing",
            "value": conf.get("pacing"),
            "reason": "节奏置信度低，镜头长度可能偏离参考",
        })
    if ratio > 1.2:
        risks.append({
            "kind": "duration_extension", "value": round(ratio, 3),
            "reason": f"目标比参考长 {ratio:.2f}x，需要更多素材才撑得住",
        })
    elif ratio > 0 and ratio < 0.5:
        risks.append({
            "kind": "duration_compression", "value": round(ratio, 3),
            "reason": f"目标只有参考的 {ratio:.2f}x，部分节拍会被压得很短",
        })
    if target.duration > 180:
        risks.append({
            "kind": "long_target", "value": target.duration,
            "reason": "目标超过 3 分钟，参考节奏的参考价值下降",
        })
    base = variants[0] if variants else None
    if base is not None:
        for b in base.beats:
            if b.script.estimated_seconds > b.duration * 1.3:
                risks.append({
                    "kind": "script_overflow", "beatId": b.id,
                    "value": b.script.estimated_seconds,
                    "reason": f"文案约 {b.script.estimated_seconds:.1f}s，"
                              f"节拍只有 {b.duration:.1f}s，需要压缩或加快语速",
                })
    if profile.audio.music is None:
        risks.append({
            "kind": "audio_unknown", "field": "music",
            "reason": "参考是否有音乐未知，混音策略需人工确认",
        })
    if not profile.visual.shot_size_distribution:
        risks.append({
            "kind": "shot_size_unknown", "field": "visual.shotSizeDistribution",
            "reason": "参考景别分布缺失，素材检索只能按角色默认景别",
        })

    recommended = ("faithful" if conf.get("structure", 0.0) >= 0.7
                   else "balanced")
    decisions = [
        {
            "decision": "targetDuration", "value": target.duration,
            "reason": _duration_reason(profile, target),
        },
        {
            "decision": "canvas", "value": f"{target.width}x{target.height}",
            "reason": _canvas_reason(profile, target),
        },
        {
            "decision": "recommendedVariant", "value": recommended,
            "reason": ("参考结构置信度较高，忠实方案最能体现参考节奏"
                       if recommended == "faithful"
                       else "参考结构置信度一般，平衡方案更稳"),
        },
        {
            "decision": "scriptStrategy", "value": "template",
            "reason": "E13-3 用角色模板生成可编辑草稿，不调用 Agent、不复制台词",
        },
        {
            "decision": "mediaStrategy", "value": "text-card-skeleton",
            "reason": "E13-3 只输出结构骨架；E13-4 接入 text+visual+fusion "
                      "检索与缺口降级",
        },
        {
            "decision": "captionStyle",
            "value": ("follow-reference" if target.captions and caption
                      else "lecture"),
            "reason": "有参考字幕信息则跟随，否则用项目默认 lecture",
        },
    ]

    notes = [
        "E13-3 只输出结构与脚本骨架，IR 中每个节拍是文字卡占位，不含真实素材。",
        "素材映射、缺口降级与免费素材选项在 E13-4 接入；骨架阶段 gaps 只做估算。",
        "不复制参考片的画面、音频、台词；仅迁移结构、节奏与风格参数。",
    ]
    if not target.topic:
        notes.append("未提供主题，脚本模板以「这个主题」占位，建议补一个短句。")
    if available_shots is None:
        notes.append("未接入素材库，缺口暂计为 0；传入 available_shots "
                     "可估算镜头缺口。")
    else:
        notes.append(f"按当前素材库 {available_shots} 个镜头估算缺口。")

    return ImitationReport(
        retained=retained, changed=changed, risks=risks,
        decisions=decisions, notes=notes,
    )


def _duration_reason(profile: ReferenceProfile, target: Target) -> str:
    if abs(target.duration - profile.source.duration) <= 0.05:
        return f"默认跟参考时长 {profile.source.duration:.2f}s"
    return (f"用户指定 {target.duration:.2f}s；参考 "
            f"{profile.source.duration:.2f}s")


def _canvas_reason(profile: ReferenceProfile, target: Target) -> str:
    if not (profile.source.width and profile.source.height):
        return "参考未提供画幅，默认 9:16"
    if (profile.source.width == target.width
            and profile.source.height == target.height):
        return "默认跟参考画幅"
    return (f"用户指定/换算画幅；参考 {profile.source.width}x"
            f"{profile.source.height} → 目标 {target.width}x{target.height}")


__all__ = ["build_imitation", "build_report"]
