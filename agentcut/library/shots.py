"""镜头切分 + 关键帧抽取。

用 PySceneDetect 的 ContentDetector 做内容感知切分，
用 cv2 抽每个镜头中点的关键帧（避开 ffmpeg 写权限问题）。

关键帧落盘路径：<home>/thumbnails/<path_hash>/<idx>.jpg
数据库存相对路径 thumbnails/<hash>/<idx>.jpg，迁移 home 不受影响。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import cv2
from scenedetect import ContentDetector, detect


@dataclass
class Shot:
    idx: int
    t_in: float
    t_out: float
    duration: float
    keyframe_rel: str | None  # 相对 home 的路径


def path_hash(path: str) -> str:
    return hashlib.md5(path.encode("utf-8")).hexdigest()[:12]


def detect_shots(path: str, threshold: float = 27.0,
                 min_scene_len: int = 15,
                 min_duration: float = 0.1) -> list[tuple[float, float]]:
    """返回 [(t_in, t_out), ...]，单位秒。过滤 < min_duration 的鬼影镜头。"""
    scenes = detect(path, ContentDetector(threshold=threshold, min_scene_len=min_scene_len))
    out = []
    for s, e in scenes:
        a, b = s.get_seconds(), e.get_seconds()
        if b - a > min_duration:
            out.append((a, b))
    if not out:
        # 口播等一镜到底的素材没有场景切换，退化为整段一个镜头
        dur = _video_duration(path)
        if dur > min_duration:
            out.append((0.0, dur))
    return out


def _video_duration(path: str) -> float:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return 0.0
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    cap.release()
    if fps <= 0 or frames <= 0:
        return 0.0
    return frames / fps


def extract_keyframes(path: str, shots: list[tuple[float, float]],
                      out_dir: Path) -> list[str | None]:
    """抽取每个镜头中点帧，返回相对 home 的路径列表。out_dir 是 <home>/thumbnails/<hash>。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return [None] * len(shots)
    rels: list[str | None] = []
    for i, (t_in, t_out) in enumerate(shots):
        t = t_in + (t_out - t_in) / 2
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        rel = None
        if ok and frame is not None:
            full = out_dir / f"{i:04d}.jpg"
            if cv2.imwrite(str(full), frame, [cv2.IMWRITE_JPEG_QUALITY, 85]):
                rel = str(full.relative_to(full.parents[2])).replace("\\", "/")
        rels.append(rel)
    cap.release()
    return rels


def analyze(path: str, home_dir: Path, threshold: float = 27.0,
            min_scene_len: int = 15) -> list[Shot]:
    """切分 + 抽帧，返回 Shot 列表。"""
    bounds = detect_shots(path, threshold, min_scene_len)
    h = path_hash(str(Path(path).resolve()))
    out_dir = home_dir / "thumbnails" / h
    rels = extract_keyframes(path, bounds, out_dir)
    shots = []
    for i, ((t_in, t_out), rel) in enumerate(zip(bounds, rels)):
        shots.append(Shot(i, t_in, t_out, t_out - t_in, rel))
    return shots
