"""IR v2 → Concat 执行器（增量路径，不替换现有 executor.build）。

现有 `agentcut.executor.build` 只消费 v1 字段；本模块在相同放置流程之上
追加 v2 字段映射：

  · transform          → `clip_transform`
  · keyframes          → `keyframe_set`
  · opacity/volume/淡入淡出 / transitionIn → `clip_update`
  · transitionOut      → 写到相邻下一段的 `transitionIn`
  · masks              → `clip_masks`
  · stabilize          → `clip_stabilize`
  · speedCurve         → `edit_apply: setClipSpeedCurve`
  · effects            → `effect_layer_add` + `effect_key_set`
  · 轨道静音/隐藏      → `edit_apply: setTrackFlag`
  · 冻结帧             → 截帧 + `edit_apply: freezeFrame`

暂未映射的能力（render.hardware、audioSampleRate 等）会写入 `warnings`，
不会静默丢弃；调用方应展示给用户。

用法：
    from agentcut.adapter import StdioAdapter
    from agentcut.adapter_v2 import V2AdapterMixin
    from agentcut.executor_v2 import build_v2

    class V2StdioAdapter(V2AdapterMixin, StdioAdapter):
        pass
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Any

from .adapter import Adapter
from .executor import _place_clip, verify
from .ir import Clip, EPS, Plan

_TRANSFORM_KEYS = ("scale", "offsetX", "offsetY", "rotation",
                   "stretchX", "stretchY")
_TRANSFORM_DEFAULTS = {
    "scale": 1.0, "offsetX": 0.0, "offsetY": 0.0,
    "rotation": 0.0, "stretchX": 1.0, "stretchY": 1.0,
}
_KEYFRAME_PROPS = {"scale", "offsetX", "offsetY", "rotation",
                   "stretchX", "stretchY", "opacity", "volume"}
_HIGHLIGHT_PATCH = {"color": "#FFD400", "fontWeight": 700}
# captionStyle 预设名 → Concat TextStyle；与 E3 planner.STYLES 的字幕样式一致。
_CAPTION_PRESETS: dict[str, dict[str, Any]] = {
    "lecture": {
        "fontFamily": "Hanken Grotesk", "fontSize": 0.055, "fontWeight": 700,
        "color": "#FFFFFF", "align": "center", "lineHeight": 1.2,
        "strokeWidth": 0.012, "strokeColor": "#000000",
        "shadow": True, "paddingX": 0.02, "paddingY": 0.01, "radius": 0.01,
    },
    "vlog": {
        "fontFamily": "Hanken Grotesk", "fontSize": 0.06, "fontWeight": 800,
        "color": "#FFE9B0", "align": "center", "lineHeight": 1.15,
        "strokeWidth": 0.022, "strokeColor": "#000000",
        "shadow": True, "paddingX": 0.02, "paddingY": 0.01, "radius": 0.01,
    },
}


@dataclass
class V2BuildResult:
    folder: str
    output: str | None
    expected_duration: float
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def build_v2(adapter: Any, plan: Plan, location: str,
             name: str | None = None, export: bool = True,
             crf: int | None = None) -> V2BuildResult:
    """按 IR v2 建工程，返回时间线校验问题与未映射能力警告。"""
    _require_v2_adapter(adapter)
    warnings = v2_warnings(plan)

    project_name = name or f"{plan.name}-{datetime.datetime.now():%H%M%S}"
    folder = adapter.create_project(
        location=location, name=project_name,
        fps=plan.fps, width=plan.width, height=plan.height,
        color_space=str(getattr(plan, "color_space", "sdr")),
    )

    track_ids: dict[str, str] = {}
    for t in plan.tracks:
        track_ids[t.id] = adapter.add_track(folder, bottom=True)
    for t in plan.tracks:
        if getattr(t, "muted", False):
            adapter.set_track_flag(folder, track_ids[t.id], "muted", True)
        if getattr(t, "hidden", False):
            adapter.set_track_flag(folder, track_ids[t.id], "visible", False)

    media_ids: dict[str, str] = {}
    for m in plan.media:
        media_ids[m.id] = adapter.import_media(folder, m.path)

    catalog = _load_catalog(adapter, plan)
    tracks_by_id = {t.id: t for t in plan.tracks}
    placed: list[tuple[Clip, str]] = []
    for clip in sorted(plan.clips, key=lambda c: c.tl_in):
        cid = _place_clip(adapter, folder, media_ids[clip.media],
                          track_ids[clip.track], clip)
        placed.append((clip, cid))
        _apply_clip_extras(adapter, folder, cid, clip, warnings, catalog,
                           tracks_by_id[clip.track])
        _apply_freeze_frames(adapter, folder, cid, clip)
    _apply_transition_out(adapter, folder, placed, warnings, catalog)

    for title in plan.titles:
        adapter.title_add(folder, title.text, title.tl_in, title.duration,
                          title.offset_y, style=getattr(title, "style", None))

    plain = [c for c in plan.captions if not getattr(c, "words", None)]
    worded = [c for c in plan.captions if getattr(c, "words", None)]
    caption_style = _resolve_caption_style(plan.caption_style, warnings)
    if plain:
        adapter.captions_add(folder, [
            {"start": c.tl_in, "end": c.tl_out, "text": c.text}
            for c in plain
        ], style=caption_style, offset_y=plan.caption_offset_y)
    if worded:
        _add_word_captions(adapter, folder, plan, worded, warnings,
                           caption_style)

    issues = _verify_v2(adapter, folder, plan)

    output = None
    if export:
        adapter.save(folder)
        render = getattr(plan, "render", None) or {}
        hdr = render.get("hdr")
        output = adapter.export(
            folder, f"{folder}/out.mp4",
            width=plan.width, height=plan.height, fps=plan.fps,
            codec=str(render.get("codec") or "h264"),
            crf=crf if crf is not None else render.get("crf"),
            preset=render.get("preset") or None,
            hdr=hdr if isinstance(hdr, bool) else None,
        )

    return V2BuildResult(
        folder=folder, output=output,
        expected_duration=plan.duration,
        issues=issues, warnings=warnings,
    )


def v2_warnings(plan: Plan) -> list[str]:
    """列出当前执行器还不能落到 Concat 的 v2 能力。"""
    warnings: list[str] = []
    if int(getattr(plan, "audio_sample_rate", 48000)) != 48000:
        warnings.append("audioSampleRate 暂未映射到 project_create")
    render = getattr(plan, "render", None) or {}
    hardware = render.get("hardware")
    if hardware not in (None, "", "auto"):
        warnings.append(
            f"render.hardware={hardware!r} 暂未映射：Concat 自行选择编码器")
    codec = str(render.get("codec") or "h264")
    if render.get("hdr") and codec not in ("hevc", "av1"):
        warnings.append(
            f"render.hdr=true 但 codec={codec!r}；Concat 的 HDR 导出通常需要 hevc/av1")
    return warnings


def _resolve_caption_style(value: Any,
                           warnings: list[str]) -> dict[str, Any] | None:
    """captionStyle 可以是 TextStyle 对象，也可以是 lecture/vlog 预设名。"""
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        preset = _CAPTION_PRESETS.get(value)
        if preset is None:
            warnings.append(
                f"captionStyle={value!r} 不是已知预设，已用默认样式")
            return None
        return dict(preset)
    warnings.append(f"captionStyle={value!r} 类型无效，已用默认样式")
    return None


def _verify_v2(adapter: Any, folder: str, plan: Plan) -> list[str]:
    """带冻结帧时片段会被切开，按「起点存在 + 总时长」校验。"""
    if not any(getattr(c, "freeze_frames", None) for c in plan.clips):
        return verify(adapter, folder, plan)

    issues: list[str] = []
    summary = adapter.read(folder)
    clips = summary.get("timeline", {}).get("clips", [])
    tol = 1.5 / plan.fps
    for clip in sorted(plan.clips, key=lambda c: c.tl_in):
        if not any(abs(float(c.get("start", -1)) - clip.tl_in) <= tol
                   for c in clips):
            issues.append(f"tlIn={clip.tl_in:.3f} 处找不到片段")
    expected = plan.duration
    total = float(summary.get("timeline", {}).get("duration", 0))
    if abs(total - expected) > tol:
        issues.append(f"总时长偏差：期望 {expected:.3f}，实际 {total:.3f}")
    return issues


def _require_v2_adapter(adapter: Any) -> None:
    required = ("clip_update", "clip_transform", "keyframe_set",
                "clip_masks", "clip_stabilize",
                "set_clip_speed_curve", "set_track_flag", "freeze_frame",
                "effects_list", "effect_layer_add", "effect_key_set",
                "title_style_words")
    missing = [name for name in required if not hasattr(adapter, name)]
    if missing:
        raise TypeError(
            "adapter 缺少 v2 方法 " + ", ".join(missing) +
            "；请使用 V2AdapterMixin 组合")


def _apply_clip_extras(adapter: Any, folder: str, cid: str, clip: Clip,
                       warnings: list[str],
                       catalog: list[dict[str, Any]],
                       track: Any) -> None:
    tag = f"片段(tlIn={clip.tl_in:.3f}s)"
    track_opacity = float(getattr(track, "opacity", 1.0))
    track_volume = float(getattr(track, "volume", 1.0))

    transform = getattr(clip, "transform", None) or {}
    opts: dict[str, float] = {}
    for key in _TRANSFORM_KEYS:
        if key not in transform:
            continue
        value = float(transform[key])
        if abs(value - _TRANSFORM_DEFAULTS[key]) > EPS:
            opts[key] = value
    if opts:
        adapter.clip_transform(folder, cid, **opts)

    keyframes = getattr(clip, "keyframes", None) or {}
    for prop, frames in keyframes.items():
        if prop not in _KEYFRAME_PROPS:
            warnings.append(f"{tag}: 关键帧属性 {prop!r} 不受 Concat 支持，已跳过")
            continue
        for kf in frames:
            value = float(kf["value"])
            if prop == "opacity":
                value = min(1.0, value * track_opacity)
            elif prop == "volume":
                value = value * track_volume
            adapter.keyframe_set(
                folder, cid, prop, float(kf["at"]), value,
                kf.get("ease"))

    curve = getattr(clip, "speed_curve", None) or []
    if curve:
        adapter.set_clip_speed_curve(folder, cid, [
            {
                "at": float(point["at"]),
                "speed": float(point["speed"]),
                **({"slope": float(point["slope"])}
                   if point.get("slope") is not None else {}),
            }
            for point in curve
        ])

    patch: dict[str, Any] = {}
    opacity = min(1.0, float(getattr(clip, "opacity", 1.0)) * track_opacity)
    if abs(opacity - 1.0) > EPS:
        patch["opacity"] = opacity
    volume = float(getattr(clip, "volume", 1.0)) * track_volume
    if abs(volume - 1.0) > EPS:
        patch["volume"] = volume
    fade_in = float(getattr(clip, "fade_in", 0.0))
    if fade_in > EPS:
        patch["fadeIn"] = fade_in
    fade_out = float(getattr(clip, "fade_out", 0.0))
    if fade_out > EPS:
        patch["fadeOut"] = fade_out
    transition_in = getattr(clip, "transition_in", None)
    if transition_in:
        payload = _transition(transition_in, warnings, catalog,
                              f"{tag}.transitionIn")
        if payload is not None:
            patch["transitionIn"] = payload
    if patch:
        adapter.clip_update(folder, cid, patch)

    masks = getattr(clip, "masks", None)
    if masks:
        adapter.clip_masks(folder, cid, masks)
    stabilize = getattr(clip, "stabilize", None)
    if stabilize:
        adapter.clip_stabilize(folder, cid, stabilize)

    _apply_effects(adapter, folder, clip, warnings, catalog)


def _apply_freeze_frames(adapter: Any, folder: str, cid: str,
                         clip: Clip) -> None:
    """冻结帧会切开片段并后移同轨后续片段；按时间倒序应用，避免先插入的
    静帧把尚未应用的 at 坐标推偏。

    Concat 的 freezeFrame 需要一份探测过的静帧素材：先用 preview_frame
    截取该时刻的画面，再 media_probe，最后组装 NewMedia 传入。
    """
    freezes = list(getattr(clip, "freeze_frames", None) or [])
    for i in range(len(freezes) - 1, -1, -1):
        freeze = freezes[i]
        at = float(freeze["at"])
        png = f"{folder}/freeze_{cid}_{i}.png"
        adapter.preview(folder, at, output=png)
        still = _new_media(adapter.probe(png), f"freeze_{cid}_{i}")
        adapter.freeze_frame(
            folder, cid, at, float(freeze["duration"]), still=still,
        )


def _new_media(probe: dict[str, Any], name: str) -> dict[str, Any]:
    """把 media_probe 的嵌套结果转成 edit_apply 需要的 NewMedia。"""
    video = probe.get("video") or {}
    return {
        "path": probe["path"],
        "name": name,
        "kind": probe.get("kind") or "image",
        "hasAudio": bool(probe.get("audio") or probe.get("audioTracks")),
        "duration": probe.get("duration"),
        "width": video.get("width"),
        "height": video.get("height"),
        "frameRate": video.get("frameRate"),
        "frameRateFraction": video.get("frameRateFraction"),
        "videoCodec": video.get("codec"),
        "colorSpace": "sdr",
    }


def _add_word_captions(adapter: Any, folder: str, plan: Plan,
                       captions: list[Any], warnings: list[str],
                       style: dict[str, Any] | None) -> None:
    """逐词高亮：每个词一条字幕片段（整行文本），只给当前词加样式。"""
    entries: list[dict[str, Any]] = []
    meta: list[tuple[float, float, int, int, dict[str, Any]]] = []
    for ci, cap in enumerate(captions):
        cursor = 0
        for wi, word in enumerate(cap.words):
            text = str(word.get("text") or "")
            if not text:
                warnings.append(f"字幕#{ci + 1}.words[{wi}] 文本为空，已跳过")
                continue
            start_idx = cap.text.find(text, cursor)
            if start_idx < 0:
                start_idx = cap.text.find(text)
            if start_idx < 0:
                warnings.append(
                    f"字幕#{ci + 1}.words[{wi}] {text!r} 不在整行中，已跳过")
                continue
            end_idx = start_idx + len(text)
            cursor = end_idx
            start = float(word["tlIn"])
            end = float(word["tlOut"])
            entries.append({"start": start, "end": end, "text": cap.text})
            meta.append((start, end, start_idx, end_idx, word))

    if not entries:
        return
    adapter.captions_add(folder, entries, style=style,
                         offset_y=plan.caption_offset_y)
    clips = adapter.read(folder).get("timeline", {}).get("clips", [])
    text_clips = [
        c for c in clips
        if c.get("kind") not in ("video", "audio", "layer", "effect")
    ]
    used: set[str] = set()
    for start, end, start_idx, end_idx, word in meta:
        hit = next((
            c for c in text_clips
            if c.get("id") and c["id"] not in used
            and abs(float(c.get("start", -1)) - start) < 0.02
            and abs(float(c.get("duration", 0)) - (end - start)) < 0.05
        ), None)
        if hit is None:
            warnings.append(
                f"字幕词 {word.get('text')!r}({start:.2f}s) 未找到片段，已跳过样式")
            continue
        used.add(hit["id"])
        patch = word.get("style")
        if not isinstance(patch, dict):
            patch = dict(_HIGHLIGHT_PATCH)
        adapter.title_style_words(
            folder, hit["id"], start_idx, end_idx, patch)


def _apply_transition_out(adapter: Any, folder: str,
                          placed: list[tuple[Clip, str]],
                          warnings: list[str],
                          catalog: list[dict[str, Any]]) -> None:
    by_track: dict[str, list[tuple[Clip, str]]] = {}
    for clip, cid in placed:
        by_track.setdefault(clip.track, []).append((clip, cid))
    for items in by_track.values():
        items.sort(key=lambda pair: pair[0].tl_in)
        for (a, _acid), (b, bcid) in zip(items, items[1:]):
            transition = getattr(a, "transition_out", None)
            if not transition:
                continue
            if getattr(b, "transition_in", None):
                continue
            if abs(b.tl_in - a.tl_out) > 0.05:
                continue
            payload = _transition(
                transition, warnings, catalog,
                f"片段(tlIn={a.tl_in:.3f}s).transitionOut")
            if payload is not None:
                adapter.clip_update(folder, bcid, {"transitionIn": payload})


def _apply_effects(adapter: Any, folder: str, clip: Clip,
                   warnings: list[str],
                   catalog: list[dict[str, Any]]) -> None:
    for i, effect in enumerate(getattr(clip, "effects", None) or []):
        raw = str(effect.get("type") or effect.get("id") or "")
        tag = f"片段(tlIn={clip.tl_in:.3f}s).effects[{i}]"
        item = _resolve_item(catalog, ("effect", "filter"), raw)
        if item is None:
            warnings.append(f"{tag}: 效果 {raw!r} 未在目录中匹配，已跳过")
            continue
        created = adapter.effect_layer_add(
            folder, clip.tl_in, str(item["id"]), raw,
            duration=clip.duration,
            track_id=adapter.add_track(folder, bottom=False))
        layer_id = (created or {}).get("createdId") \
            if isinstance(created, dict) else created
        if not layer_id:
            warnings.append(f"{tag}: effect_layer_add 未返回 createdId，已跳过")
            continue

        specs = {str(p.get("key")): p for p in item.get("params") or []}
        for key, value in (effect.get("params") or {}).items():
            spec = specs.get(str(key))
            if spec is None:
                warnings.append(f"{tag}: 参数 {key!r} 不在 {item['id']} 中，已跳过")
                continue
            val = float(value)
            lo, hi = spec.get("min"), spec.get("max")
            if lo is not None and val < float(lo):
                warnings.append(f"{tag}: {key}={val} 低于下限 {lo}，已收敛")
                val = float(lo)
            if hi is not None and val > float(hi):
                warnings.append(f"{tag}: {key}={val} 高于上限 {hi}，已收敛")
                val = float(hi)
            adapter.effect_key_set(folder, layer_id, 0, str(key), 0.0, val)
            adapter.effect_key_set(folder, layer_id, 0, str(key), 1.0, val)

        for key, frames in (effect.get("keyframes") or {}).items():
            if str(key) not in specs:
                warnings.append(f"{tag}: 关键帧参数 {key!r} 不在目录中，已跳过")
                continue
            for kf in frames:
                adapter.effect_key_set(
                    folder, layer_id, 0, str(key),
                    float(kf["at"]), float(kf["value"]), kf.get("ease"))


def _load_catalog(adapter: Any, plan: Plan) -> list[dict[str, Any]]:
    needed = any(
        getattr(c, "effects", None)
        or getattr(c, "transition_in", None)
        or getattr(c, "transition_out", None)
        for c in plan.clips
    )
    return adapter.effects_list() if needed else []


def _resolve_item(catalog: list[dict[str, Any]], kinds: tuple[str, ...],
                  raw: str) -> dict[str, Any] | None:
    items = [x for x in catalog if x.get("kind") in kinds]
    if not items:
        return None
    if raw.startswith("concat."):
        hit = next((x for x in items if x.get("id") == raw), None)
        if hit:
            return hit
    key = _norm(_ALIASES.get(raw.lower(), raw))
    for item in items:
        ident = _norm(str(item.get("id", "")).split(".")[-1])
        if ident == key or _norm(str(item.get("name", ""))) == key:
            return item
    for item in items:
        if key and (key in _norm(str(item.get("id", "")))
                    or key in _norm(str(item.get("name", "")))):
            return item
    return None


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


_ALIASES = {
    "crossfade": "dissolve",
    "cross-fade": "dissolve",
    "fade": "fade-black",
    "blur": "gaussian-blur",
}


def _transition(trans: dict[str, Any], warnings: list[str],
                catalog: list[dict[str, Any]],
                tag: str) -> dict[str, Any] | None:
    raw = str(trans.get("type") or trans.get("id") or "")
    item = _resolve_item(catalog, ("transition",), raw)
    if item is None:
        if catalog:
            warnings.append(f"{tag}: 转场 {raw!r} 未在目录中匹配，已跳过")
            return None
        # 没有目录（离线/旧适配器）时保持原样，由 Concat 决定
        return {
            "id": raw,
            "duration": float(trans.get("duration", 1.0)),
            "params": dict(trans.get("params") or {}),
        }
    return {
        "id": str(item["id"]),
        "duration": float(trans.get("duration", 1.0)),
        "params": dict(trans.get("params") or {}),
    }


__all__ = ["V2BuildResult", "build_v2", "v2_warnings"]
