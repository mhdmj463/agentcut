"""Timeline IR v0.1 —— 系统的唯一真相。

设计决定（E1 校准后）：
  · 时间单位统一用**秒**（float）。理由：Concat 原生单位是秒；VFR 素材
    （如 26.168fps 的屏幕录制）没有稳定帧号，用帧反而会引入四舍五入误差。
    帧号只在展示与校验时由 fps 换算得出。
  · IR 只描述「要什么」，不描述「怎么调工具」。工具映射由 executor 负责。
  · 校验在加载时全部做完，失败直接抛错，绝不把非法时间线交给 Concat。

示例见 examples/demo.json。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EPS = 1e-6


class PlanError(ValueError):
    """IR 不合法。消息里指出具体字段。"""


@dataclass
class Media:
    id: str
    path: str
    duration: float | None = None


@dataclass
class Track:
    id: str
    kind: str = "video"


@dataclass
class Clip:
    media: str
    track: str
    src_in: float
    src_out: float
    tl_in: float
    speed: float = 1.0
    # E4：origin 记录这条片段来自哪个脚本单元 / 哪个镜头，供 diff 解释；
    # locked 表示人工改过，自动流程只建议不覆盖。
    origin: dict[str, Any] | None = None
    locked: bool = False

    @property
    def duration(self) -> float:
        """时间线上的时长（已考虑变速）。"""
        return (self.src_out - self.src_in) / self.speed

    @property
    def tl_out(self) -> float:
        return self.tl_in + self.duration


@dataclass
class Title:
    text: str
    tl_in: float
    tl_out: float
    offset_y: float = 0.35

    @property
    def duration(self) -> float:
        return self.tl_out - self.tl_in


@dataclass
class Caption:
    text: str
    tl_in: float
    tl_out: float


@dataclass
class Plan:
    name: str
    fps: int
    width: int
    height: int
    media: list[Media] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    clips: list[Clip] = field(default_factory=list)
    titles: list[Title] = field(default_factory=list)
    captions: list[Caption] = field(default_factory=list)
    caption_style: dict[str, Any] | None = None
    caption_offset_y: float = 0.35

    # ------------------------------------------------------------ 派生属性

    @property
    def duration(self) -> float:
        ends = [c.tl_out for c in self.clips] + [t.tl_out for t in self.titles]
        return max(ends) if ends else 0.0

    def frame(self, seconds: float) -> int:
        return int(round(seconds * self.fps))

    # ------------------------------------------------------------ 加载

    @classmethod
    def load(cls, path: str | Path) -> "Plan":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        plan = cls.from_dict(raw)
        plan.validate()
        return plan

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Plan":
        p = raw.get("project") or {}
        cs = raw.get("captionStyle") or {}
        plan = cls(
            name=p.get("name") or "",
            fps=int(p.get("fps") or 30),
            width=int(p.get("width") or 1920),
            height=int(p.get("height") or 1080),
            media=[Media(m["id"], m["path"], m.get("duration"))
                   for m in raw.get("media", [])],
            tracks=[Track(t["id"], t.get("kind", "video"))
                    for t in raw.get("tracks", [])],
            clips=[Clip(
                media=c["media"], track=c["track"],
                src_in=float(c["srcIn"]), src_out=float(c["srcOut"]),
                tl_in=float(c.get("tlIn", 0.0)),
                speed=float(c.get("speed", 1.0)),
                origin=c.get("origin"),
                locked=bool(c.get("locked", False)),
            ) for c in raw.get("clips", [])],
            titles=[Title(
                text=t["text"], tl_in=float(t.get("tlIn", 0)),
                tl_out=float(t["tlOut"]), offset_y=float(t.get("offsetY", 0.35)),
            ) for t in raw.get("titles", [])],
            captions=[Caption(
                text=c["text"], tl_in=float(c["tlIn"]), tl_out=float(c["tlOut"]),
            ) for c in raw.get("captions", [])],
            caption_style=cs.get("style") or None,
            caption_offset_y=float(cs.get("offsetY", 0.35)),
        )
        return plan

    # ------------------------------------------------------------ 校验

    def validate(self) -> None:
        if not self.name:
            raise PlanError("project.name 不能为空")
        if self.fps <= 0:
            raise PlanError("project.fps 必须为正")
        if not self.media:
            raise PlanError("media 不能为空")

        media_ids = {m.id for m in self.media}
        if len(media_ids) != len(self.media):
            raise PlanError("media id 有重复")
        track_ids = {t.id for t in self.tracks}
        if len(track_ids) != len(self.tracks):
            raise PlanError("tracks id 有重复")
        if not self.tracks:
            raise PlanError("tracks 不能为空")

        if not self.clips:
            raise PlanError("clips 不能为空")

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

        # 同轨不重叠
        for tid in track_ids:
            items = sorted((c for c in self.clips if c.track == tid),
                           key=lambda c: c.tl_in)
            for a, b in zip(items, items[1:]):
                if b.tl_in < a.tl_out - 0.01:
                    raise PlanError(
                        f"轨道 {tid} 上片段重叠：[{a.tl_in}..{a.tl_out}] 与 "
                        f"tlIn={b.tl_in}")

        for i, t in enumerate(self.titles):
            if t.tl_out <= t.tl_in + EPS:
                raise PlanError(f"titles[{i}]: tlOut 必须大于 tlIn")

        for i, c in enumerate(self.captions):
            if c.tl_out <= c.tl_in + EPS:
                raise PlanError(f"captions[{i}]: tlOut 必须大于 tlIn")
