"""ReferenceProfile v1：参考视频拆解结果的数据模型。

设计见 `docs/p2-07-reference-imitation.md`。本模块只负责「拆解结果长什么样、
如何序列化与校验」，不做视频分析；分析流水线在 `agentcut.reference.analyze`。

原则：
  · 每个大分区都有 confidence，低置信度不假装确定；
  · 只描述结构与风格，不保存参考片的画面、音频或台词内容；
  · 所有字段可 JSON 序列化，可直接给模仿计划（E13-3）消费。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"
ROLES = ("hook", "context", "point", "proof", "cta")
CONSTRAINT_DEFAULTS = {
    "copyright": "reference-only",
    "reuse": "structure/style only, not content",
}


class ReferenceProfileError(ValueError):
    """ReferenceProfile 不合法。消息指出字段。"""


@dataclass
class Source:
    kind: str
    path: str
    duration: float
    fps: float | None = None
    width: int | None = None
    height: int | None = None
    language: str | None = None
    has_audio: bool = False


@dataclass
class Beat:
    id: str
    role: str
    start: float
    end: float
    text: str = ""
    shot_ids: list[int] = field(default_factory=list)
    intent: str = ""


@dataclass
class Structure:
    role_sequence: list[str] = field(default_factory=list)
    beats: list[Beat] = field(default_factory=list)


@dataclass
class Pacing:
    cuts_per_minute: float = 0.0
    median_shot: float = 0.0
    shot_lengths: list[float] = field(default_factory=list)
    fastest_window: list[float] = field(default_factory=lambda: [0.0, 0.0])
    silence_ratio: float = 0.0


@dataclass
class Visual:
    shot_size_distribution: dict[str, float] = field(default_factory=dict)
    motion: dict[str, float] = field(default_factory=dict)
    palette: list[str] = field(default_factory=list)
    brightness: float | None = None
    contrast: float | None = None
    transitions: dict[str, float] = field(default_factory=dict)
    captions: dict[str, Any] = field(default_factory=dict)
    broll_ratio: float | None = None


@dataclass
class Audio:
    speech_rate: float | None = None
    music: bool | None = None
    beats_per_minute: float | None = None
    loudness_lufs: float | None = None
    sfx_density: float | None = None


@dataclass
class Script:
    hook_pattern: str = "statement"
    median_sentence_length: float = 0.0
    cta: str = "none"
    tone: str = "calm"


@dataclass
class StyleEmbedding:
    model: str = ""
    ref: str | None = None


@dataclass
class ReferenceProfile:
    source: Source
    structure: Structure = field(default_factory=Structure)
    pacing: Pacing = field(default_factory=Pacing)
    visual: Visual = field(default_factory=Visual)
    audio: Audio = field(default_factory=Audio)
    script: Script = field(default_factory=Script)
    style_embedding: StyleEmbedding = field(default_factory=StyleEmbedding)
    confidence: dict[str, float] = field(default_factory=dict)
    constraints: dict[str, str] = field(
        default_factory=lambda: dict(CONSTRAINT_DEFAULTS))
    version: str = SCHEMA_VERSION

    # ------------------------------------------------------------ 序列化

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "source": {
                "kind": self.source.kind,
                "path": self.source.path,
                "duration": self.source.duration,
                "fps": self.source.fps,
                "width": self.source.width,
                "height": self.source.height,
                "language": self.source.language,
                "hasAudio": self.source.has_audio,
            },
            "structure": {
                "roleSequence": list(self.structure.role_sequence),
                "beats": [{
                    "id": b.id, "role": b.role,
                    "start": b.start, "end": b.end,
                    "text": b.text, "shotIds": list(b.shot_ids),
                    "intent": b.intent,
                } for b in self.structure.beats],
            },
            "pacing": {
                "cutsPerMinute": self.pacing.cuts_per_minute,
                "medianShot": self.pacing.median_shot,
                "shotLengths": list(self.pacing.shot_lengths),
                "fastestWindow": list(self.pacing.fastest_window),
                "silenceRatio": self.pacing.silence_ratio,
            },
            "visual": {
                "shotSizeDistribution": dict(self.visual.shot_size_distribution),
                "motion": dict(self.visual.motion),
                "palette": list(self.visual.palette),
                "brightness": self.visual.brightness,
                "contrast": self.visual.contrast,
                "transitions": dict(self.visual.transitions),
                "captions": dict(self.visual.captions),
                "brollRatio": self.visual.broll_ratio,
            },
            "audio": {
                "speechRate": self.audio.speech_rate,
                "music": self.audio.music,
                "beatsPerMinute": self.audio.beats_per_minute,
                "loudnessLufs": self.audio.loudness_lufs,
                "sfxDensity": self.audio.sfx_density,
            },
            "script": {
                "hookPattern": self.script.hook_pattern,
                "medianSentenceLength": self.script.median_sentence_length,
                "cta": self.script.cta,
                "tone": self.script.tone,
            },
            "styleEmbedding": {
                "model": self.style_embedding.model,
                "ref": self.style_embedding.ref,
            },
            "confidence": dict(self.confidence),
            "constraints": dict(self.constraints),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ReferenceProfile":
        src = raw.get("source") or {}
        st = raw.get("structure") or {}
        pc = raw.get("pacing") or {}
        vi = raw.get("visual") or {}
        au = raw.get("audio") or {}
        sc = raw.get("script") or {}
        se = raw.get("styleEmbedding") or {}
        beats = [Beat(
            id=str(b.get("id") or f"b{i + 1}"),
            role=str(b.get("role") or "context"),
            start=float(b.get("start") or 0.0),
            end=float(b.get("end") or 0.0),
            text=str(b.get("text") or ""),
            shot_ids=[int(x) for x in (b.get("shotIds") or [])],
            intent=str(b.get("intent") or ""),
        ) for i, b in enumerate(st.get("beats") or [])]
        roles = list(st.get("roleSequence") or [])
        return cls(
            version=str(raw.get("version") or SCHEMA_VERSION),
            source=Source(
                kind=str(src.get("kind") or "local"),
                path=str(src.get("path") or ""),
                duration=float(src.get("duration") or 0.0),
                fps=src.get("fps"),
                width=src.get("width"),
                height=src.get("height"),
                language=src.get("language"),
                has_audio=bool(src.get("hasAudio", False)),
            ),
            structure=Structure(
                role_sequence=roles or [b.role for b in beats],
                beats=beats,
            ),
            pacing=Pacing(
                cuts_per_minute=float(pc.get("cutsPerMinute") or 0.0),
                median_shot=float(pc.get("medianShot") or 0.0),
                shot_lengths=[float(x) for x in (pc.get("shotLengths") or [])],
                fastest_window=[float(x) for x in
                                (pc.get("fastestWindow") or [0.0, 0.0])],
                silence_ratio=float(pc.get("silenceRatio") or 0.0),
            ),
            visual=Visual(
                shot_size_distribution=dict(vi.get("shotSizeDistribution") or {}),
                motion=dict(vi.get("motion") or {}),
                palette=list(vi.get("palette") or []),
                brightness=vi.get("brightness"),
                contrast=vi.get("contrast"),
                transitions=dict(vi.get("transitions") or {}),
                captions=dict(vi.get("captions") or {}),
                broll_ratio=vi.get("brollRatio"),
            ),
            audio=Audio(
                speech_rate=au.get("speechRate"),
                music=au.get("music"),
                beats_per_minute=au.get("beatsPerMinute"),
                loudness_lufs=au.get("loudnessLufs"),
                sfx_density=au.get("sfxDensity"),
            ),
            script=Script(
                hook_pattern=str(sc.get("hookPattern") or "statement"),
                median_sentence_length=float(sc.get("medianSentenceLength") or 0.0),
                cta=str(sc.get("cta") or "none"),
                tone=str(sc.get("tone") or "calm"),
            ),
            style_embedding=StyleEmbedding(
                model=str(se.get("model") or ""),
                ref=se.get("ref"),
            ),
            confidence={k: float(v) for k, v in
                        (raw.get("confidence") or {}).items()},
            constraints={str(k): str(v) for k, v in
                         (raw.get("constraints") or {}).items()}
            or dict(CONSTRAINT_DEFAULTS),
        )

    # ------------------------------------------------------------ 校验

    def validate(self) -> None:
        if not str(self.version).startswith("1."):
            raise ReferenceProfileError(
                f"version={self.version!r} 不可识别（v1 支持 1.x）")
        if not self.source.path:
            raise ReferenceProfileError("source.path 不能为空")
        if self.source.duration <= 0:
            raise ReferenceProfileError("source.duration 必须为正")
        if self.source.kind not in ("local", "url"):
            raise ReferenceProfileError("source.kind 必须是 local/url")

        beats = self.structure.beats
        if not beats:
            raise ReferenceProfileError("structure.beats 不能为空")
        last_end = 0.0
        for i, beat in enumerate(beats):
            tag = f"structure.beats[{i}]"
            if beat.role not in ROLES:
                raise ReferenceProfileError(
                    f"{tag}.role={beat.role!r} 必须是 {list(ROLES)}")
            if beat.start < -1e-6:
                raise ReferenceProfileError(f"{tag}.start 不能为负")
            if beat.end <= beat.start:
                raise ReferenceProfileError(f"{tag}.end 必须大于 start")
            if beat.start < last_end - 1e-6:
                raise ReferenceProfileError(f"{tag} 与上一节拍重叠")
            if beat.end > self.source.duration + 0.05:
                raise ReferenceProfileError(
                    f"{tag}.end={beat.end} 超出参考视频时长")
            last_end = beat.end
        if list(self.structure.role_sequence) != [b.role for b in beats]:
            raise ReferenceProfileError(
                "structure.roleSequence 必须与 beats 的 role 顺序一致")

        p = self.pacing
        if p.cuts_per_minute < 0 or p.median_shot < 0:
            raise ReferenceProfileError("pacing 的节奏指标不能为负")
        if any(x <= 0 for x in p.shot_lengths):
            raise ReferenceProfileError("pacing.shotLengths 必须为正")
        if len(p.fastest_window) != 2 or p.fastest_window[1] < p.fastest_window[0]:
            raise ReferenceProfileError("pacing.fastestWindow 必须是 [start, end]")
        _check_ratio("pacing.silenceRatio", p.silence_ratio)

        v = self.visual
        _check_distribution("visual.shotSizeDistribution",
                            v.shot_size_distribution)
        _check_distribution("visual.motion", v.motion)
        if v.brightness is not None:
            _check_ratio("visual.brightness", float(v.brightness))
        if v.contrast is not None:
            _check_ratio("visual.contrast", float(v.contrast))
        if v.broll_ratio is not None:
            _check_ratio("visual.brollRatio", float(v.broll_ratio))
        for color in v.palette:
            if not (isinstance(color, str) and color.startswith("#")
                    and len(color) in (7, 9)):
                raise ReferenceProfileError(
                    f"visual.palette 颜色 {color!r} 必须是 #rrggbb")

        if self.audio.speech_rate is not None and self.audio.speech_rate < 0:
            raise ReferenceProfileError("audio.speechRate 不能为负")

        for key, value in self.confidence.items():
            if not (0.0 <= value <= 1.0):
                raise ReferenceProfileError(f"confidence.{key} 必须在 0–1 之间")
        for key in ("copyright", "reuse"):
            if not self.constraints.get(key):
                raise ReferenceProfileError(f"constraints.{key} 不能为空")


def _check_ratio(tag: str, value: float) -> None:
    if not (0.0 <= value <= 1.0):
        raise ReferenceProfileError(f"{tag} 必须在 0–1 之间")


def _check_distribution(tag: str, dist: dict[str, float]) -> None:
    if not dist:
        return
    total = 0.0
    for key, value in dist.items():
        if value < 0:
            raise ReferenceProfileError(f"{tag}.{key} 不能为负")
        total += float(value)
    if abs(total - 1.0) > 0.02:
        raise ReferenceProfileError(f"{tag} 各项之和应约等于 1（当前 {total:.3f}）")


__all__ = [
    "SCHEMA_VERSION", "ROLES", "CONSTRAINT_DEFAULTS",
    "ReferenceProfileError", "Source", "Beat", "Structure", "Pacing",
    "Visual", "Audio", "Script", "StyleEmbedding", "ReferenceProfile",
]
