"""Timeline IR v2（增量实现，不改变 v1 语义）。

v1 定义仍在 `agentcut/ir.py`，本模块只做「只增不改」的扩展：
  · `irVersion`、project.colorSpace / audioSampleRate；
  · track 的 name/order/静音/隐藏/锁定/音量/透明度；
  · clip 的稳定 id、transform、关键帧、速度曲线、转场、特效、蒙版、
    防抖、透明度/音量/淡入淡出、manual；
  · title / caption 的 id、track、style、逐词时间戳；
  · markers / render / overrides（人工改动层）。

迁移器见 `agentcut/migrate.py`，字段规范见 `docs/p2-03-ir-v2.md`，
golden 工程见 `eval/golden/`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import ir
from .ir import EPS, PlanError

IR_VERSION = "2.0"
SUPPORTED_MAJOR = (1, 2)
TRACK_KINDS = {"video", "audio", "text", "effect"}

# overrides 可指向的字段（JSON 命名），用于解析 target:field
OVERRIDE_FIELDS: dict[str, set[str]] = {
    "project": {"name", "fps", "width", "height", "colorSpace",
                "audioSampleRate"},
    "media": {"id", "path", "duration", "width", "height", "fps",
              "hasAudio", "hash", "proxy", "colorRange"},
    "track": {"id", "kind", "name", "order", "muted", "hidden", "locked",
              "volume", "opacity"},
    "clip": {"id", "media", "track", "srcIn", "srcOut", "tlIn", "speed",
             "transform", "opacity", "volume", "fadeIn", "fadeOut",
             "keyframes", "speedCurve", "transitionIn", "transitionOut",
             "effects", "masks", "stabilize", "freezeFrames", "origin",
             "locked", "manual"},
    "title": {"id", "text", "track", "tlIn", "tlOut", "offsetY", "style"},
    "caption": {"id", "text", "track", "tlIn", "tlOut", "style", "words"},
    "render": {"codec", "crf", "preset", "hardware", "hdr"},
}


def version_major(value: Any) -> int | None:
    """把 "2.0" / "1.0" / 2 解析成主版本号，无法识别返回 None。"""
    try:
        return int(str(value).strip().split(".", 1)[0])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# 数据结构：继承 v1，追加字段，保持旧构造方式可用
# ---------------------------------------------------------------------------

@dataclass
class Media(ir.Media):
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool | None = None
    hash: str | None = None
    proxy: str | None = None
    color_range: str | None = None


@dataclass
class Track(ir.Track):
    name: str | None = None
    order: int | None = None
    muted: bool = False
    hidden: bool = False
    locked: bool = False
    volume: float = 1.0
    opacity: float = 1.0


@dataclass
class Clip(ir.Clip):
    id: str | None = None
    transform: dict[str, Any] = field(default_factory=dict)
    opacity: float = 1.0
    volume: float = 1.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    keyframes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    speed_curve: list[dict[str, Any]] = field(default_factory=list)
    transition_in: dict[str, Any] | None = None
    transition_out: dict[str, Any] | None = None
    effects: list[dict[str, Any]] = field(default_factory=list)
    masks: list[dict[str, Any]] = field(default_factory=list)
    stabilize: dict[str, Any] | None = None
    freeze_frames: list[dict[str, Any]] = field(default_factory=list)
    manual: bool = False


@dataclass
class Title(ir.Title):
    id: str | None = None
    track: str | None = None
    style: dict[str, Any] | None = None


@dataclass
class Caption(ir.Caption):
    id: str | None = None
    track: str | None = None
    style: dict[str, Any] | None = None
    words: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class V2Plan(ir.Plan):
    ir_version: str = IR_VERSION
    color_space: str = "sdr"
    audio_sample_rate: int = 48000
    markers: list[dict[str, Any]] = field(default_factory=list)
    render: dict[str, Any] = field(default_factory=dict)
    overrides: list[dict[str, Any]] = field(default_factory=list)

    @property
    def major(self) -> int | None:
        return version_major(self.ir_version)

    @property
    def duration(self) -> float:
        """冻结帧会插入时间，片段真实结束点要把 freezeFrames 算进去。"""
        ends = [c.tl_in + c.duration + _freeze_sum(c) for c in self.clips]
        ends += [t.tl_out for t in self.titles]
        return max(ends) if ends else 0.0

    def needs_migration(self) -> bool:
        return self.major != 2

    # ------------------------------------------------------------ 加载

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "V2Plan":
        p = raw.get("project") or {}
        cs = raw.get("captionStyle") or {}
        plan = cls(
            name=p.get("name") or "",
            fps=int(p.get("fps") or 30),
            width=int(p.get("width") or 1920),
            height=int(p.get("height") or 1080),
            media=[Media(
                m["id"], m["path"], m.get("duration"),
                width=m.get("width"), height=m.get("height"),
                fps=m.get("fps"), has_audio=m.get("hasAudio"),
                hash=m.get("hash"), proxy=m.get("proxy"),
                color_range=m.get("colorRange"),
            ) for m in raw.get("media", [])],
            tracks=[Track(
                t["id"], t.get("kind", "video"),
                name=t.get("name"),
                order=t.get("order", i),
                muted=bool(t.get("muted", False)),
                hidden=bool(t.get("hidden", False)),
                locked=bool(t.get("locked", False)),
                volume=float(t.get("volume", 1.0)),
                opacity=float(t.get("opacity", 1.0)),
            ) for i, t in enumerate(raw.get("tracks", []))],
            clips=[Clip(
                media=c["media"], track=c["track"],
                src_in=float(c["srcIn"]), src_out=float(c["srcOut"]),
                tl_in=float(c.get("tlIn", 0.0)),
                speed=float(c.get("speed", 1.0)),
                origin=c.get("origin"),
                locked=bool(c.get("locked", False)),
                id=c.get("id"),
                transform=dict(c.get("transform") or {}),
                opacity=float(c.get("opacity", 1.0)),
                volume=float(c.get("volume", 1.0)),
                fade_in=float(c.get("fadeIn", 0.0)),
                fade_out=float(c.get("fadeOut", 0.0)),
                keyframes=dict(c.get("keyframes") or {}),
                speed_curve=list(c.get("speedCurve") or []),
                transition_in=c.get("transitionIn"),
                transition_out=c.get("transitionOut"),
                effects=list(c.get("effects") or []),
                masks=list(c.get("masks") or []),
                stabilize=c.get("stabilize"),
                freeze_frames=list(c.get("freezeFrames") or []),
                manual=bool(c.get("manual", False)),
            ) for c in raw.get("clips", [])],
            titles=[Title(
                text=t["text"], tl_in=float(t.get("tlIn", 0)),
                tl_out=float(t["tlOut"]), offset_y=float(t.get("offsetY", 0.35)),
                id=t.get("id"), track=t.get("track"), style=t.get("style"),
            ) for t in raw.get("titles", [])],
            captions=[Caption(
                text=c["text"], tl_in=float(c["tlIn"]), tl_out=float(c["tlOut"]),
                id=c.get("id"), track=c.get("track"), style=c.get("style"),
                words=list(c.get("words") or []),
            ) for c in raw.get("captions", [])],
            caption_style=cs.get("style") or None,
            caption_offset_y=float(cs.get("offsetY", 0.35)),
            ir_version=str(raw.get("irVersion") or "1.0"),
            color_space=str(p.get("colorSpace") or "sdr"),
            audio_sample_rate=int(p.get("audioSampleRate") or 48000),
            markers=list(raw.get("markers") or []),
            render=dict(raw.get("render") or {}),
            overrides=list(raw.get("overrides") or []),
        )
        _assign_missing_ids(plan.clips, "c")
        _assign_missing_ids(plan.titles, "ttl")
        _assign_missing_ids(plan.captions, "cap")
        return plan

    # ------------------------------------------------------------ 序列化

    def to_dict(self) -> dict[str, Any]:
        """规范化的 v2 文档，用于迁移对比、golden 与调试。"""
        doc: dict[str, Any] = {
            "irVersion": self.ir_version,
            "project": {
                "name": self.name, "fps": self.fps,
                "width": self.width, "height": self.height,
                "colorSpace": self.color_space,
                "audioSampleRate": self.audio_sample_rate,
            },
            "media": [_media_dict(m) for m in self.media],
            "tracks": [],
            "clips": [_clip_dict(c) for c in self.clips],
            "titles": [_title_dict(t) for t in self.titles],
            "captions": [_caption_dict(c) for c in self.captions],
            "markers": list(self.markers),
            "render": dict(self.render),
            "overrides": list(self.overrides),
        }
        for i, t in enumerate(self.tracks):
            order = t.order if t.order is not None else i
            doc["tracks"].append({
                "id": t.id, "kind": t.kind,
                "name": t.name, "order": order,
                "muted": t.muted, "hidden": t.hidden, "locked": t.locked,
                "volume": t.volume, "opacity": t.opacity,
            })
        if self.caption_style is not None or self.caption_offset_y != 0.35:
            doc["captionStyle"] = {
                "style": self.caption_style,
                "offsetY": self.caption_offset_y,
            }
        return doc

    # ------------------------------------------------------------ 校验

    def validate(self) -> None:
        major = self.major
        if major not in SUPPORTED_MAJOR:
            raise PlanError(
                f"irVersion={self.ir_version!r} 不可识别（支持 1.x / 2.x）")
        v2 = major >= 2

        if not self.name:
            raise PlanError("project.name 不能为空")
        if self.fps <= 0:
            raise PlanError("project.fps 必须为正")
        if self.width <= 0 or self.height <= 0:
            raise PlanError("project.width/height 必须为正")
        if self.audio_sample_rate <= 0:
            raise PlanError("project.audioSampleRate 必须为正")
        if self.color_space not in ("sdr", "hlg", "pq"):
            raise PlanError(
                f"project.colorSpace={self.color_space!r} 必须是 sdr/hlg/pq")

        # v1 要求非空；v2 允许空工程（golden #10）
        if not v2:
            if not self.media:
                raise PlanError("media 不能为空")
            if not self.tracks:
                raise PlanError("tracks 不能为空")
            if not self.clips:
                raise PlanError("clips 不能为空")
        elif not self.media and self.clips:
            raise PlanError("media 为空时不能有片段")

        media_ids = {m.id for m in self.media}
        if len(media_ids) != len(self.media):
            raise PlanError("media id 有重复")
        track_ids = {t.id for t in self.tracks}
        if len(track_ids) != len(self.tracks):
            raise PlanError("tracks id 有重复")
        _check_unique_ids(self.clips, "clips")
        _check_unique_ids(self.titles, "titles")
        _check_unique_ids(self.captions, "captions")

        if v2:
            for i, t in enumerate(self.tracks):
                if t.kind not in TRACK_KINDS:
                    raise PlanError(
                        f"tracks[{i}].kind={t.kind!r} 必须是 {sorted(TRACK_KINDS)}")
                if not (0.0 <= t.opacity <= 1.0):
                    raise PlanError(f"tracks[{i}].opacity 必须在 0–1 之间")
                if t.volume < 0:
                    raise PlanError(f"tracks[{i}].volume 不能为负")

        media_dur = {m.id: m.duration for m in self.media}
        for i, c in enumerate(self.clips):
            tag = f"clips[{i}]"
            if c.media not in media_ids:
                raise PlanError(f"{tag}.media={c.media!r} 不在 media 列表中")
            if c.track not in track_ids:
                raise PlanError(f"{tag}.track={c.track!r} 不在 tracks 列表中")
            if c.src_out <= c.src_in + EPS:
                raise PlanError(f"{tag}: srcOut({c.src_out}) 必须大于 srcIn({c.src_in})")
            if c.src_in < -EPS:
                raise PlanError(f"{tag}: srcIn 不能为负")
            if c.tl_in < -EPS:
                raise PlanError(f"{tag}: tlIn 不能为负")
            if not (0.0625 <= c.speed <= 16):
                raise PlanError(f"{tag}: speed 必须在 0.0625–16 之间")
            known = media_dur.get(c.media)
            if known and c.src_out > known + 0.05:
                raise PlanError(
                    f"{tag}: srcOut({c.src_out}) 超出素材时长({known})")
            _validate_clip_extras(c, tag)

        # 同轨不重叠（冻结帧插入的时长计入片段真实结束点）
        for tid in track_ids:
            items = sorted((c for c in self.clips if c.track == tid),
                           key=lambda c: c.tl_in)
            for a, b in zip(items, items[1:]):
                a_end = a.tl_out + _freeze_sum(a)
                if b.tl_in < a_end - 0.01:
                    raise PlanError(
                        f"轨道 {tid} 上片段重叠：[{a.tl_in}..{a_end}] 与 "
                        f"tlIn={b.tl_in}")

        # 转场需要知道邻居，放在不重叠校验之后
        for i, c in enumerate(self.clips):
            _validate_transitions(c, self.clips, f"clips[{i}]")

        for i, t in enumerate(self.titles):
            tag = f"titles[{i}]"
            if t.tl_out <= t.tl_in + EPS:
                raise PlanError(f"{tag}: tlOut 必须大于 tlIn")
            if t.track is not None and t.track not in track_ids:
                raise PlanError(f"{tag}.track={t.track!r} 不在 tracks 列表中")

        for i, c in enumerate(self.captions):
            tag = f"captions[{i}]"
            if c.tl_out <= c.tl_in + EPS:
                raise PlanError(f"{tag}: tlOut 必须大于 tlIn")
            if c.track is not None and c.track not in track_ids:
                raise PlanError(f"{tag}.track={c.track!r} 不在 tracks 列表中")
            _validate_words(c, tag)

        _validate_overrides(self)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _freeze_sum(clip: Clip) -> float:
    return sum(float(f.get("duration", 0))
               for f in (getattr(clip, "freeze_frames", None) or []))


def _assign_missing_ids(items: list[Any], prefix: str) -> None:
    used = {obj.id for obj in items if getattr(obj, "id", None)}
    for i, obj in enumerate(items):
        if getattr(obj, "id", None):
            continue
        candidate = f"{prefix}_{i + 1}"
        k = 2
        while candidate in used:
            candidate = f"{prefix}_{i + 1}_{k}"
            k += 1
        obj.id = candidate
        used.add(candidate)


def _check_unique_ids(items: list[Any], tag: str) -> None:
    ids = [obj.id for obj in items if getattr(obj, "id", None)]
    if len(ids) != len(set(ids)):
        raise PlanError(f"{tag} id 有重复")


def _num(value: Any, tag: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanError(f"{tag} 必须是数字")
    return float(value)


def _validate_clip_extras(clip: Clip, tag: str) -> None:
    tf = clip.transform or {}
    scale = _num(tf.get("scale", 1.0), f"{tag}.transform.scale")
    if not (0.05 <= scale <= 8):
        raise PlanError(f"{tag}: transform.scale 必须在 0.05–8 之间")
    for key in ("stretchX", "stretchY"):
        value = _num(tf.get(key, 1.0), f"{tag}.transform.{key}")
        if value <= 0:
            raise PlanError(f"{tag}: transform.{key} 必须为正")
    for key in ("offsetX", "offsetY", "rotation"):
        _num(tf.get(key, 0.0), f"{tag}.transform.{key}")

    if not (0.0 <= clip.opacity <= 1.0):
        raise PlanError(f"{tag}: opacity 必须在 0–1 之间")
    if clip.volume < 0:
        raise PlanError(f"{tag}: volume 不能为负")
    if clip.fade_in < 0 or clip.fade_out < 0:
        raise PlanError(f"{tag}: fadeIn/fadeOut 不能为负")

    last_freeze = float("-inf")
    for j, freeze in enumerate(clip.freeze_frames):
        ftag = f"{tag}.freezeFrames[{j}]"
        at = _num(freeze.get("at"), f"{ftag}.at")
        duration = _num(freeze.get("duration"), f"{ftag}.duration")
        if duration <= 0:
            raise PlanError(f"{ftag}.duration 必须为正")
        if at <= clip.tl_in + EPS or at >= clip.tl_out - EPS:
            raise PlanError(
                f"{ftag}.at={at} 必须严格落在片段区间"
                f"({clip.tl_in}, {clip.tl_out}) 内")
        if at <= last_freeze + EPS:
            raise PlanError(f"{ftag}.at 必须严格递增")
        last_freeze = at

    for name, frames in clip.keyframes.items():
        if not isinstance(frames, list):
            raise PlanError(f"{tag}.keyframes.{name} 必须是数组")
        last = -1.0
        for j, kf in enumerate(frames):
            ktag = f"{tag}.keyframes.{name}[{j}]"
            at = _num(kf.get("at"), f"{ktag}.at")
            if not (0.0 <= at <= 1.0):
                raise PlanError(f"{ktag}.at 必须在 0–1 之间")
            if at < last - EPS:
                raise PlanError(f"{ktag}.at 必须单调递增")
            last = at
            _num(kf.get("value"), f"{ktag}.value")
            ease = kf.get("ease")
            if ease is not None:
                if not isinstance(ease, list) or len(ease) != 4:
                    raise PlanError(f"{ktag}.ease 必须是 4 个数字")
                for n in ease:
                    _num(n, f"{ktag}.ease")

    last = -1.0
    for j, seg in enumerate(clip.speed_curve):
        stag = f"{tag}.speedCurve[{j}]"
        at = _num(seg.get("at"), f"{stag}.at")
        if not (0.0 <= at <= 1.0):
            raise PlanError(f"{stag}.at 必须在 0–1 之间")
        if at < last - EPS:
            raise PlanError(f"{stag}.at 必须单调递增")
        last = at
        speed = _num(seg.get("speed"), f"{stag}.speed")
        if not (0.0625 <= speed <= 16):
            raise PlanError(f"{stag}.speed 必须在 0.0625–16 之间")


def _validate_transitions(clip: Clip, clips: list[Clip], tag: str) -> None:
    same = sorted((c for c in clips if c.track == clip.track),
                  key=lambda c: c.tl_in)
    index = same.index(clip)
    prev = same[index - 1] if index > 0 else None
    nxt = same[index + 1] if index + 1 < len(same) else None

    for direction, trans, neighbor in (
        ("transitionIn", clip.transition_in, prev),
        ("transitionOut", clip.transition_out, nxt),
    ):
        if trans is None:
            continue
        if not isinstance(trans, dict) or not trans.get("type"):
            raise PlanError(f"{tag}.{direction} 必须包含 type")
        duration = _num(trans.get("duration"), f"{tag}.{direction}.duration")
        if duration <= 0:
            raise PlanError(f"{tag}.{direction}.duration 必须为正")
        limit = clip.duration if neighbor is None else min(
            clip.duration, neighbor.duration)
        if duration > limit + 0.01:
            raise PlanError(
                f"{tag}.{direction}.duration={duration} 超过相邻片段时长({limit:.3f})")


def _validate_words(caption: Caption, tag: str) -> None:
    for j, word in enumerate(caption.words):
        wtag = f"{tag}.words[{j}]"
        start = _num(word.get("tlIn"), f"{wtag}.tlIn")
        end = _num(word.get("tlOut"), f"{wtag}.tlOut")
        if end <= start + EPS:
            raise PlanError(f"{wtag}: tlOut 必须大于 tlIn")
        if start < caption.tl_in - 0.01 or end > caption.tl_out + 0.01:
            raise PlanError(f"{wtag} 时间必须落在字幕区间内")


def _validate_overrides(plan: V2Plan) -> None:
    objects: dict[str, dict[str, Any]] = {
        "project": {"": plan},
        "render": {"": plan.render},
        "media": {m.id: m for m in plan.media},
        "track": {t.id: t for t in plan.tracks},
        "clip": {c.id: c for c in plan.clips if c.id},
        "title": {t.id: t for t in plan.titles if t.id},
        "caption": {c.id: c for c in plan.captions if c.id},
    }
    for i, override in enumerate(plan.overrides):
        tag = f"overrides[{i}]"
        source = override.get("source", "human")
        if source not in ("human", "agent", "import"):
            raise PlanError(f"{tag}.source={source!r} 必须是 human/agent/import")
        target = str(override.get("target") or "")
        if target in ("project", "render"):
            kind, oid = target, ""
        elif ":" in target:
            kind, oid = target.split(":", 1)
        else:
            raise PlanError(f"{tag}.target={target!r} 必须形如 clip:c_001")
        if kind not in objects:
            raise PlanError(f"{tag}.target 类型 {kind!r} 不受支持")
        if oid not in objects[kind]:
            raise PlanError(f"{tag}.target={target!r} 指向不存在的对象")
        field_name = str(override.get("field") or "")
        if not field_name:
            raise PlanError(f"{tag}.field 不能为空")
        if kind == "render":
            continue
        if field_name not in OVERRIDE_FIELDS[kind]:
            raise PlanError(f"{tag}.field={field_name!r} 不是 {kind} 的字段")


def _media_dict(m: Media) -> dict[str, Any]:
    out: dict[str, Any] = {"id": m.id, "path": m.path}
    if m.duration is not None:
        out["duration"] = m.duration
    if m.width is not None:
        out["width"] = m.width
    if m.height is not None:
        out["height"] = m.height
    if m.fps is not None:
        out["fps"] = m.fps
    if m.has_audio is not None:
        out["hasAudio"] = m.has_audio
    if m.hash is not None:
        out["hash"] = m.hash
    if m.proxy is not None:
        out["proxy"] = m.proxy
    if m.color_range is not None:
        out["colorRange"] = m.color_range
    return out


def _clip_dict(c: Clip) -> dict[str, Any]:
    tf = c.transform or {}
    transform = {
        "scale": float(tf.get("scale", 1.0)),
        "offsetX": float(tf.get("offsetX", 0.0)),
        "offsetY": float(tf.get("offsetY", 0.0)),
        "rotation": float(tf.get("rotation", 0.0)),
        "stretchX": float(tf.get("stretchX", 1.0)),
        "stretchY": float(tf.get("stretchY", 1.0)),
    }
    return {
        "id": c.id,
        "media": c.media, "track": c.track,
        "srcIn": c.src_in, "srcOut": c.src_out, "tlIn": c.tl_in,
        "speed": c.speed,
        "transform": transform,
        "opacity": c.opacity, "volume": c.volume,
        "fadeIn": c.fade_in, "fadeOut": c.fade_out,
        "keyframes": dict(c.keyframes),
        "speedCurve": list(c.speed_curve),
        "transitionIn": c.transition_in,
        "transitionOut": c.transition_out,
        "effects": list(c.effects),
        "masks": list(c.masks),
        "stabilize": c.stabilize,
        "freezeFrames": list(c.freeze_frames),
        "origin": c.origin,
        "locked": c.locked, "manual": c.manual,
    }


def _title_dict(t: Title) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id, "text": t.text, "tlIn": t.tl_in, "tlOut": t.tl_out,
        "offsetY": t.offset_y,
    }
    if t.track is not None:
        out["track"] = t.track
    if t.style is not None:
        out["style"] = t.style
    return out


def _caption_dict(c: Caption) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": c.id, "text": c.text, "tlIn": c.tl_in, "tlOut": c.tl_out,
    }
    if c.track is not None:
        out["track"] = c.track
    if c.style is not None:
        out["style"] = c.style
    if c.words:
        out["words"] = list(c.words)
    return out


__all__ = [
    "IR_VERSION", "SUPPORTED_MAJOR", "TRACK_KINDS", "OVERRIDE_FIELDS",
    "version_major", "Media", "Track", "Clip", "Title", "Caption", "V2Plan",
    "PlanError",
]
