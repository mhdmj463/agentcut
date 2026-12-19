"""模仿计划 v1：ReferenceProfile → 节拍骨架 / 脚本 / 3 方案 / 报告。

设计见 `docs/p2-07-reference-imitation.md` §4，实施记录见
`docs/p2-12-imitation-plan.md`。本模块只描述「模仿计划长什么样、
如何序列化与校验」，生成逻辑在 `skeleton.py` / `variants.py` / `plan.py`。

边界：
  · E13-3 只迁移结构、节奏与风格参数，不复制参考片的画面、音频或台词；
  · 素材检索与缺口降级在 E13-4 接入，本阶段的每个节拍用文字卡占位；
  · 所有字段可 JSON 序列化，IR v2 以独立文档挂在 variant.ir 下。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"
KIND = "imitation_plan"
IMITATION_ROLES = ("hook", "context", "point", "proof", "cta")
VARIANT_IDS = ("faithful", "balanced", "fast")
CONSTRAINT_DEFAULTS = {
    "copyright": "reference-only",
    "reuse": "structure/style only, not content",
}


class ImitationError(ValueError):
    """模仿计划不合法。消息指出字段。"""


@dataclass
class Target:
    topic: str
    duration: float
    width: int
    height: int
    aspect: str
    fps: float = 30.0
    language: str | None = None
    captions: bool = True
    music: bool = False


@dataclass
class ScriptBrief:
    text: str = ""
    keywords: list[str] = field(default_factory=list)
    target_chars: int = 0
    pattern: str = "statement"
    estimated_seconds: float = 0.0
    source: str = "template"
    semantic_query: str = ""


@dataclass
class MediaNeed:
    query: str
    keywords: list[str] = field(default_factory=list)
    shot_size: str = "中景"
    duration: float = 0.0
    broll: bool = False
    role: str = "context"


@dataclass
class BeatPlan:
    id: str
    role: str
    start: float
    end: float
    intent: str = ""
    source_beat_ids: list[str] = field(default_factory=list)
    script: ScriptBrief = field(default_factory=ScriptBrief)
    media: MediaNeed = field(default_factory=lambda: MediaNeed(query=""))

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Skeleton:
    beats: list[BeatPlan]
    target_duration: float
    source_duration: float
    speed_scale: float = 1.0
    notes: list[str] = field(default_factory=list)


@dataclass
class VariantEstimate:
    beat_count: int = 0
    duration: float = 0.0
    shots_needed: int = 0
    text_cards: int = 0
    gaps: int = 0
    render_seconds: float = 0.0
    external_material: bool = False
    available_shots: int | None = None


@dataclass
class KeepChange:
    kind: str
    item: str
    reason: str
    value: Any = None


@dataclass
class Variant:
    id: str
    name: str
    description: str
    policies: dict[str, Any] = field(default_factory=dict)
    beats: list[BeatPlan] = field(default_factory=list)
    estimate: VariantEstimate = field(default_factory=VariantEstimate)
    keep: list[KeepChange] = field(default_factory=list)
    change: list[KeepChange] = field(default_factory=list)
    fallbacks: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[dict[str, Any]] = field(default_factory=list)
    ir: dict[str, Any] | None = None


@dataclass
class ImitationReport:
    retained: list[KeepChange] = field(default_factory=list)
    changed: list[KeepChange] = field(default_factory=list)
    risks: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class ImitationPlan:
    source: dict[str, Any]
    target: Target
    skeleton: Skeleton
    variants: list[Variant] = field(default_factory=list)
    report: ImitationReport = field(default_factory=ImitationReport)
    constraints: dict[str, str] = field(
        default_factory=lambda: dict(CONSTRAINT_DEFAULTS))
    version: str = SCHEMA_VERSION
    kind: str = KIND

    # ------------------------------------------------------------ 序列化

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "kind": self.kind,
            "source": dict(self.source),
            "target": _target_dict(self.target),
            "skeleton": _skeleton_dict(self.skeleton),
            "variants": [_variant_dict(v) for v in self.variants],
            "report": _report_dict(self.report),
            "constraints": dict(self.constraints),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ImitationPlan":
        return cls(
            version=str(raw.get("version") or SCHEMA_VERSION),
            kind=str(raw.get("kind") or KIND),
            source=dict(raw.get("source") or {}),
            target=_target_from_dict(raw.get("target") or {}),
            skeleton=_skeleton_from_dict(raw.get("skeleton") or {}),
            variants=[_variant_from_dict(v)
                      for v in (raw.get("variants") or [])],
            report=_report_from_dict(raw.get("report") or {}),
            constraints={str(k): str(v) for k, v in
                         (raw.get("constraints") or {}).items()}
            or dict(CONSTRAINT_DEFAULTS),
        )

    # ------------------------------------------------------------ 校验

    def validate(self) -> None:
        if not str(self.version).startswith("1."):
            raise ImitationError(
                f"version={self.version!r} 不可识别（v1 支持 1.x）")
        if self.kind != KIND:
            raise ImitationError(f"kind 必须是 {KIND!r}")

        if not self.source.get("path"):
            raise ImitationError("source.path 不能为空")
        for key in ("copyright", "reuse"):
            if not self.constraints.get(key):
                raise ImitationError(f"constraints.{key} 不能为空")

        t = self.target
        if t.duration <= 0:
            raise ImitationError("target.duration 必须为正")
        if t.width <= 0 or t.height <= 0:
            raise ImitationError("target.width/height 必须为正")
        if t.fps <= 0:
            raise ImitationError("target.fps 必须为正")
        if not t.aspect:
            raise ImitationError("target.aspect 不能为空")

        if not self.skeleton.beats:
            raise ImitationError("skeleton.beats 不能为空")
        _validate_beats(self.skeleton.beats, t.duration, "skeleton.beats")
        sk = self.skeleton
        if sk.target_duration <= 0 or sk.source_duration <= 0:
            raise ImitationError("skeleton 的目标/参考时长必须为正")
        if abs(sk.target_duration - t.duration) > 0.05:
            raise ImitationError("skeleton.targetDuration 必须与 target.duration 一致")
        if sk.speed_scale <= 0:
            raise ImitationError("skeleton.speedScale 必须为正")

        if not self.variants:
            raise ImitationError("variants 不能为空")
        ids = [v.id for v in self.variants]
        if len(ids) != len(set(ids)):
            raise ImitationError("variants.id 有重复")
        for i, v in enumerate(self.variants):
            tag = f"variants[{i}]"
            if not v.id:
                raise ImitationError(f"{tag}.id 不能为空")
            if not v.name:
                raise ImitationError(f"{tag}.name 不能为空")
            if not v.beats:
                raise ImitationError(f"{tag}.beats 不能为空")
            _validate_beats(v.beats, t.duration, f"{tag}.beats")
            e = v.estimate
            for key in ("beat_count", "shots_needed", "text_cards", "gaps"):
                if getattr(e, key) < 0:
                    raise ImitationError(f"{tag}.estimate.{key} 不能为负")
            if e.duration <= 0 or e.render_seconds < 0:
                raise ImitationError(f"{tag}.estimate 时长/渲染预估不合法")
            _validate_changes(v.keep, "keep", f"{tag}.keep")
            _validate_changes(v.change, "change", f"{tag}.change")
            if v.ir is not None:
                _validate_ir(v.ir, f"{tag}.ir")

        _validate_changes(self.report.retained, "keep", "report.retained")
        _validate_changes(self.report.changed, "change", "report.changed")


# ---------------------------------------------------------------------------
# 序列化工具
# ---------------------------------------------------------------------------

def _target_dict(t: Target) -> dict[str, Any]:
    return {
        "topic": t.topic,
        "duration": t.duration,
        "width": t.width,
        "height": t.height,
        "aspect": t.aspect,
        "fps": t.fps,
        "language": t.language,
        "captions": t.captions,
        "music": t.music,
    }


def _target_from_dict(raw: dict[str, Any]) -> Target:
    return Target(
        topic=str(raw.get("topic") or ""),
        duration=float(raw.get("duration") or 0.0),
        width=int(raw.get("width") or 0),
        height=int(raw.get("height") or 0),
        aspect=str(raw.get("aspect") or ""),
        fps=float(raw.get("fps") or 30.0),
        language=raw.get("language"),
        captions=bool(raw.get("captions", True)),
        music=bool(raw.get("music", False)),
    )


def _script_dict(s: ScriptBrief) -> dict[str, Any]:
    return {
        "text": s.text,
        "keywords": list(s.keywords),
        "targetChars": s.target_chars,
        "pattern": s.pattern,
        "estimatedSeconds": s.estimated_seconds,
        "source": s.source,
        "semanticQuery": s.semantic_query,
    }


def _script_from_dict(raw: dict[str, Any]) -> ScriptBrief:
    return ScriptBrief(
        text=str(raw.get("text") or ""),
        keywords=[str(x) for x in (raw.get("keywords") or [])],
        target_chars=int(raw.get("targetChars") or 0),
        pattern=str(raw.get("pattern") or "statement"),
        estimated_seconds=float(raw.get("estimatedSeconds") or 0.0),
        source=str(raw.get("source") or "template"),
        semantic_query=str(raw.get("semanticQuery") or ""),
    )


def _media_dict(m: MediaNeed) -> dict[str, Any]:
    return {
        "query": m.query,
        "keywords": list(m.keywords),
        "shotSize": m.shot_size,
        "duration": m.duration,
        "broll": m.broll,
        "role": m.role,
    }


def _media_from_dict(raw: dict[str, Any], role: str) -> MediaNeed:
    return MediaNeed(
        query=str(raw.get("query") or ""),
        keywords=[str(x) for x in (raw.get("keywords") or [])],
        shot_size=str(raw.get("shotSize") or "中景"),
        duration=float(raw.get("duration") or 0.0),
        broll=bool(raw.get("broll", False)),
        role=str(raw.get("role") or role),
    )


def _beat_dict(b: BeatPlan) -> dict[str, Any]:
    return {
        "id": b.id,
        "role": b.role,
        "start": b.start,
        "end": b.end,
        "duration": round(b.duration, 3),
        "intent": b.intent,
        "sourceBeatIds": list(b.source_beat_ids),
        "script": _script_dict(b.script),
        "media": _media_dict(b.media),
    }


def _beat_from_dict(raw: dict[str, Any]) -> BeatPlan:
    role = str(raw.get("role") or "context")
    return BeatPlan(
        id=str(raw.get("id") or "b1"),
        role=role,
        start=float(raw.get("start") or 0.0),
        end=float(raw.get("end") or 0.0),
        intent=str(raw.get("intent") or ""),
        source_beat_ids=[str(x) for x in (raw.get("sourceBeatIds") or [])],
        script=_script_from_dict(raw.get("script") or {}),
        media=_media_from_dict(raw.get("media") or {}, role),
    )


def _skeleton_dict(s: Skeleton) -> dict[str, Any]:
    return {
        "beats": [_beat_dict(b) for b in s.beats],
        "targetDuration": s.target_duration,
        "sourceDuration": s.source_duration,
        "speedScale": s.speed_scale,
        "notes": list(s.notes),
    }


def _skeleton_from_dict(raw: dict[str, Any]) -> Skeleton:
    return Skeleton(
        beats=[_beat_from_dict(b) for b in (raw.get("beats") or [])],
        target_duration=float(raw.get("targetDuration") or 0.0),
        source_duration=float(raw.get("sourceDuration") or 0.0),
        speed_scale=float(raw.get("speedScale") or 1.0),
        notes=[str(x) for x in (raw.get("notes") or [])],
    )


def _estimate_dict(e: VariantEstimate) -> dict[str, Any]:
    return {
        "beatCount": e.beat_count,
        "duration": e.duration,
        "shotsNeeded": e.shots_needed,
        "textCards": e.text_cards,
        "gaps": e.gaps,
        "renderSeconds": e.render_seconds,
        "externalMaterial": e.external_material,
        "availableShots": e.available_shots,
    }


def _estimate_from_dict(raw: dict[str, Any]) -> VariantEstimate:
    return VariantEstimate(
        beat_count=int(raw.get("beatCount") or 0),
        duration=float(raw.get("duration") or 0.0),
        shots_needed=int(raw.get("shotsNeeded") or 0),
        text_cards=int(raw.get("textCards") or 0),
        gaps=int(raw.get("gaps") or 0),
        render_seconds=float(raw.get("renderSeconds") or 0.0),
        external_material=bool(raw.get("externalMaterial", False)),
        available_shots=(int(raw["availableShots"])
                         if raw.get("availableShots") is not None else None),
    )


def _change_dict(c: KeepChange) -> dict[str, Any]:
    return {"kind": c.kind, "item": c.item,
            "reason": c.reason, "value": c.value}


def _change_from_dict(raw: dict[str, Any]) -> KeepChange:
    return KeepChange(
        kind=str(raw.get("kind") or "change"),
        item=str(raw.get("item") or ""),
        reason=str(raw.get("reason") or ""),
        value=raw.get("value"),
    )


def _variant_dict(v: Variant) -> dict[str, Any]:
    out = {
        "id": v.id,
        "name": v.name,
        "description": v.description,
        "policies": dict(v.policies),
        "beats": [_beat_dict(b) for b in v.beats],
        "estimate": _estimate_dict(v.estimate),
        "keep": [_change_dict(c) for c in v.keep],
        "change": [_change_dict(c) for c in v.change],
        "fallbacks": list(v.fallbacks),
        "gaps": list(v.gaps),
    }
    if v.ir is not None:
        out["ir"] = v.ir
    return out


def _variant_from_dict(raw: dict[str, Any]) -> Variant:
    return Variant(
        id=str(raw.get("id") or ""),
        name=str(raw.get("name") or ""),
        description=str(raw.get("description") or ""),
        policies=dict(raw.get("policies") or {}),
        beats=[_beat_from_dict(b) for b in (raw.get("beats") or [])],
        estimate=_estimate_from_dict(raw.get("estimate") or {}),
        keep=[_change_from_dict(c) for c in (raw.get("keep") or [])],
        change=[_change_from_dict(c) for c in (raw.get("change") or [])],
        fallbacks=list(raw.get("fallbacks") or []),
        gaps=list(raw.get("gaps") or []),
        ir=raw.get("ir"),
    )


def _report_dict(r: ImitationReport) -> dict[str, Any]:
    return {
        "retained": [_change_dict(c) for c in r.retained],
        "changed": [_change_dict(c) for c in r.changed],
        "risks": list(r.risks),
        "decisions": list(r.decisions),
        "notes": list(r.notes),
    }


def _report_from_dict(raw: dict[str, Any]) -> ImitationReport:
    return ImitationReport(
        retained=[_change_from_dict(c) for c in (raw.get("retained") or [])],
        changed=[_change_from_dict(c) for c in (raw.get("changed") or [])],
        risks=list(raw.get("risks") or []),
        decisions=list(raw.get("decisions") or []),
        notes=[str(x) for x in (raw.get("notes") or [])],
    )


# ---------------------------------------------------------------------------
# 校验工具
# ---------------------------------------------------------------------------

def _validate_beats(beats: list[BeatPlan], total: float, tag: str) -> None:
    prev_end = 0.0
    for i, beat in enumerate(beats):
        where = f"{tag}[{i}]"
        if beat.role not in IMITATION_ROLES:
            raise ImitationError(
                f"{where}.role={beat.role!r} 必须是 {list(IMITATION_ROLES)}")
        if beat.start < -1e-6:
            raise ImitationError(f"{where}.start 不能为负")
        if beat.end <= beat.start + 1e-6:
            raise ImitationError(f"{where}.end 必须大于 start")
        if i == 0 and abs(beat.start) > 0.01:
            raise ImitationError(f"{where}.start 必须从 0 开始")
        if i > 0 and abs(beat.start - prev_end) > 0.02:
            raise ImitationError(f"{where} 与上一节拍之间有空隙或重叠")
        prev_end = beat.end
    if abs(prev_end - total) > 0.05:
        raise ImitationError(
            f"{tag} 总时长 {prev_end:.3f}s 与目标 {total:.3f}s 不一致")


def _validate_changes(items: list[KeepChange], kind: str, tag: str) -> None:
    for i, item in enumerate(items):
        where = f"{tag}[{i}]"
        if item.kind != kind:
            raise ImitationError(f"{where}.kind 必须是 {kind!r}")
        if not item.item:
            raise ImitationError(f"{where}.item 不能为空")
        if not item.reason:
            raise ImitationError(f"{where}.reason 不能为空")


def _validate_ir(doc: dict[str, Any], tag: str) -> None:
    from ..ir_v2 import PlanError, V2Plan
    try:
        V2Plan.from_dict(doc).validate()
    except PlanError as exc:
        raise ImitationError(f"{tag} 不合法：{exc}") from exc


__all__ = [
    "SCHEMA_VERSION", "KIND", "IMITATION_ROLES", "VARIANT_IDS",
    "CONSTRAINT_DEFAULTS", "ImitationError", "Target", "ScriptBrief",
    "MediaNeed", "BeatPlan", "Skeleton", "VariantEstimate", "KeepChange",
    "Variant", "ImitationReport", "ImitationPlan",
]
