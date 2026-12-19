"""节拍骨架：把参考结构按目标总长归一化。

输入 `ReferenceProfile.structure.beats`，输出连续的节拍序列：
  · 角色顺序默认原样保留；
  · 各节拍时长按目标总长等比缩放；
  · 目标太短放不下时，合并中段节拍（优先保留 hook / cta）；
  · 每个节拍同时生成脚本草稿与素材检索需求（E13-4 消费）。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..reference.model import ReferenceProfile
from .model import BeatPlan, ImitationError, Skeleton, Target
from .script import build_brief, build_need

MIN_BEAT = 0.75          # 单个节拍的最短时长（秒）
MIN_TARGET = 1.0         # 目标总时长下限
MAX_TARGET = 1800.0      # 目标总时长上限（30 分钟）
_EVEN_MIN = 2

_ASPECT_RE = re.compile(r"^(\d+)\s*[x:]\s*(\d+)$")


@dataclass
class _SourceBeat:
    id: str
    role: str
    start: float
    end: float
    intent: str = ""
    source_ids: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def make_target(profile: ReferenceProfile, *, topic: str = "",
                duration: float | None = None, aspect: str | None = None,
                fps: float | None = None, captions: bool | None = None,
                music: bool | None = None) -> Target:
    """合并用户输入与参考片默认值，产出目标规格。"""
    source_duration = float(profile.source.duration)
    target_duration = source_duration if duration is None else float(duration)
    if target_duration < MIN_TARGET:
        raise ImitationError(
            f"目标时长 {target_duration:.2f}s 过短（至少 {MIN_TARGET:.1f}s）")
    if target_duration > MAX_TARGET:
        raise ImitationError(
            f"目标时长 {target_duration:.2f}s 过长（上限 {MAX_TARGET:.0f}s）")

    width, height = resolve_canvas(
        aspect, profile.source.width, profile.source.height)
    target_fps = float(fps if fps is not None
                       else (profile.source.fps or 30.0))
    if target_fps <= 0:
        raise ImitationError("目标帧率必须为正")
    if music is not None:
        music_flag = bool(music)
    elif profile.audio.music is not None:
        music_flag = bool(profile.audio.music)
    else:
        music_flag = False
    return Target(
        topic=(topic or "").strip(),
        duration=round(target_duration, 3),
        width=width,
        height=height,
        aspect=aspect_label(width, height),
        fps=round(target_fps, 3),
        language=profile.source.language,
        captions=True if captions is None else bool(captions),
        music=music_flag,
    )


def resolve_canvas(aspect: str | None, fallback_w: int | None,
                   fallback_h: int | None) -> tuple[int, int]:
    """解析画幅：支持 9:16、16:9、1:1、4:5 与 1080x1920。"""
    if not aspect:
        if fallback_w and fallback_h:
            return int(fallback_w), int(fallback_h)
        return 1080, 1920

    text = str(aspect).strip().lower().replace(" ", "")
    match = _ASPECT_RE.match(text)
    if not match:
        raise ImitationError(
            f"画幅 {aspect!r} 无法识别；用 9:16、16:9、1:1 或 1080x1920")
    a, b = int(match.group(1)), int(match.group(2))
    if a <= 0 or b <= 0:
        raise ImitationError(f"画幅 {aspect!r} 的宽高必须为正")
    if "x" in text:
        return _even(a), _even(b)

    # 比例：短边固定 1080，长边按比例换算，保证偶数
    if a >= b:
        return _even(1080 * a / b), 1080
    return 1080, _even(1080 * b / a)


def aspect_label(width: int, height: int) -> str:
    g = math.gcd(width, height) or 1
    return f"{width // g}:{height // g}"


def normalize(profile: ReferenceProfile, target: Target) -> Skeleton:
    """按目标时长归一化节拍，并生成脚本/检索占位。"""
    source = _source_beats(profile)
    notes: list[str] = []
    if len(source) * MIN_BEAT > target.duration:
        before = len(source)
        source = _merge_to_fit(source, target.duration)
        notes.append(
            f"目标时长 {target.duration:.2f}s 放不下 {before} 个节拍，"
            f"合并为 {len(source)} 个（优先保留 hook / cta）")

    weights = [max(0.1, b.duration) for b in source]
    raw = _fit_durations(weights, target.duration, MIN_BEAT)
    if any(w * target.duration / sum(weights) < MIN_BEAT - 1e-6
           for w in weights):
        notes.append(f"部分节拍低于 {MIN_BEAT:.2f}s，已按最短时长保底")

    speech_rate = _speech_rate(profile)
    beats: list[BeatPlan] = []
    cursor = 0.0
    for i, (src, length) in enumerate(zip(source, raw)):
        start = round(cursor, 3)
        end = (target.duration if i == len(source) - 1
               else round(cursor + length, 3))
        if end <= start:
            end = round(start + MIN_BEAT, 3)
        duration = round(end - start, 3)
        brief = build_brief(
            src.role, target.topic, duration, speech_rate,
            hook_pattern=profile.script.hook_pattern,
            cta=profile.script.cta, tone=profile.script.tone,
        )
        media = build_need(
            src.role, duration, brief,
            distribution=profile.visual.shot_size_distribution,
            broll_ratio=profile.visual.broll_ratio,
        )
        beats.append(BeatPlan(
            id=src.id, role=src.role, start=start, end=end,
            intent=src.intent, source_beat_ids=list(src.source_ids),
            script=brief, media=media,
        ))
        cursor = end

    speed = round(target.duration / float(profile.source.duration), 4)
    return Skeleton(
        beats=beats,
        target_duration=target.duration,
        source_duration=float(profile.source.duration),
        speed_scale=speed,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------

def _source_beats(profile: ReferenceProfile) -> list[_SourceBeat]:
    beats = [
        _SourceBeat(
            id=b.id, role=b.role, start=float(b.start), end=float(b.end),
            intent=b.intent, source_ids=[b.id],
        )
        for b in profile.structure.beats
    ]
    if beats:
        return beats
    # 校验过的 ReferenceProfile 不会走到这里；保底给一个 hook，避免空骨架
    return [_SourceBeat("b1", "hook", 0.0,
                        max(MIN_TARGET, float(profile.source.duration)),
                        "开场", ["b1"])]


def _merge_to_fit(beats: list[_SourceBeat],
                  total: float) -> list[_SourceBeat]:
    items = list(beats)
    while len(items) > 1 and len(items) * MIN_BEAT > total:
        n = len(items)
        if n >= 4:
            i = n // 2 - 1
        elif n == 3:
            i = 1
        else:
            i = 0
        items[i:i + 2] = [_merge_pair(items[i], items[i + 1])]
    return items


def _merge_pair(a: _SourceBeat, b: _SourceBeat) -> _SourceBeat:
    if a.role == b.role:
        role = a.role
    elif a.role in ("hook", "cta"):
        role = a.role
    elif b.role in ("hook", "cta"):
        role = b.role
    else:
        role = "point"
    intent = "；".join(x for x in (a.intent, b.intent) if x)
    return _SourceBeat(
        id=a.id, role=role, start=a.start, end=b.end,
        intent=intent, source_ids=a.source_ids + b.source_ids,
    )


def _fit_durations(weights: list[float], total: float,
                   min_dur: float) -> list[float]:
    """按权重分配总时长，并保证每个节拍不低于 min_dur。"""
    weight_sum = sum(weights) or 1.0
    durations = [total * w / weight_sum for w in weights]
    for _ in range(12):
        short = {i for i, d in enumerate(durations) if d < min_dur - 1e-9}
        if not short:
            break
        for i in short:
            durations[i] = min_dur
        free = [i for i in range(len(weights)) if i not in short]
        if not free:
            break
        remain = total - min_dur * len(short)
        free_sum = sum(weights[i] for i in free) or 1.0
        for i in free:
            durations[i] = remain * weights[i] / free_sum
    return durations


def _speech_rate(profile: ReferenceProfile) -> float:
    rate = profile.audio.speech_rate
    return max(1.0, float(rate)) if rate else 4.5


def _even(value: float) -> int:
    return max(_EVEN_MIN, int(round(value / 2.0)) * 2)


__all__ = [
    "MIN_BEAT", "MIN_TARGET", "MAX_TARGET",
    "make_target", "resolve_canvas", "aspect_label", "normalize",
]
