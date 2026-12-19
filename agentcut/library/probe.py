"""素材探测：返回规范化的元数据。

优先用 Concat 的 media_probe（VFR 感知、已实测可靠），
失败时回退到 cv2。返回结构统一，调用方不感知后端。

probe 返回字段：
  duration, width, height, fps, fps_fraction, video_codec, has_audio
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ProbeResult:
    duration: float | None
    width: int | None
    height: int | None
    fps: float | None
    fps_fraction: str | None
    video_codec: str | None
    has_audio: bool


def probe_with_concat(path: str, concat_bin: str | None = None) -> ProbeResult | None:
    try:
        from ..adapter import StdioAdapter
    except Exception:
        return None
    try:
        with StdioAdapter(concat_bin or _default_concat()) as a:
            info = a.probe(path)
    except Exception:
        return None
    v = info.get("video") or {}
    return ProbeResult(
        duration=info.get("duration"),
        width=v.get("width"),
        height=v.get("height"),
        fps=v.get("frameRate"),
        fps_fraction=v.get("frameRateFraction"),
        video_codec=v.get("codec"),
        has_audio=bool(info.get("audioTracks") or info.get("audio")),
    )


def probe_with_cv2(path: str) -> ProbeResult:
    import cv2
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return ProbeResult(None, None, None, None, None, None, False)
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
    cap.release()
    duration = (frames / fps) if fps > 0 else None
    return ProbeResult(duration, width, height, fps or None, None, None, False)


def probe(path: str, concat_bin: str | None = None) -> ProbeResult:
    r = probe_with_concat(path, concat_bin)
    if r is not None and r.duration:
        return r
    return probe_with_cv2(path)


def _default_concat() -> str:
    import os
    return os.environ.get("CONCAT_BIN", r"D:\Programs\Concat\concat.exe")
