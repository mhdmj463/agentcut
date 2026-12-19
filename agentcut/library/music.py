"""本地音乐库：扫描目录、选曲、铺进 IR v2。

E13-5 原本只有「原声/静音」兜底。本模块补上本地曲库匹配的最小闭环：

    scan_music(dir)  →  MusicTrack 列表（时长 + RMS 响度，可缓存）
    choose_track(...) →  按时长与参考响度挑一首
    apply_music(ir)  →  新增 a1 音频轨，循环铺满目标时长，首尾淡入淡出

匹配只用可测指标：够长、响度接近参考；不猜 BPM、不做风格向量。
曲目由用户提供，授权需用户自行确认；不下载、不复制参考音频。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MUSIC_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"}
CACHE_NAME = "music-library.json"
CACHE_VERSION = "1.0"

DEFAULT_TARGET_LUFS = -18.0   # 参考响度未知时的选曲目标
BGM_TARGET_LUFS = -24.0       # 背景音乐混音目标（低于人声）
MIN_VOLUME = 0.06
MAX_VOLUME = 0.5
DEFAULT_VOLUME = 0.18
FADE_IN = 1.5
FADE_OUT = 2.0


class MusicError(ValueError):
    """音乐目录或曲目不可用。"""


@dataclass
class MusicTrack:
    path: str
    name: str
    duration: float
    loudness_lufs: float | None = None
    size: int = 0
    mtime: float = 0.0


def scan_music(root: str | Path, *, cache_path: str | Path | None = None,
               refresh: bool = False, log=print) -> list[MusicTrack]:
    """扫描目录**顶层**的音频文件，返回按文件名排序的曲目。"""
    folder = Path(root).expanduser()
    if not folder.is_dir():
        raise MusicError(f"音乐目录不存在：{folder}")

    cache = {} if refresh else _load_cache(cache_path)
    tracks: list[MusicTrack] = []
    for file in sorted(folder.iterdir()):
        if not file.is_file() or file.suffix.lower() not in MUSIC_EXTS:
            continue
        stat = file.stat()
        key = str(file.resolve())
        hit = cache.get(key)
        if (hit and int(hit.get("size", -1)) == stat.st_size
                and abs(float(hit.get("mtime", -1)) - stat.st_mtime) < 1e-6
                and hit.get("duration") and hit.get("loudnessLufs") is not None):
            track = MusicTrack(
                path=key, name=file.name,
                duration=float(hit["duration"]),
                loudness_lufs=float(hit["loudnessLufs"]),
                size=stat.st_size, mtime=stat.st_mtime,
            )
        else:
            track = MusicTrack(
                path=key, name=file.name,
                duration=_probe_duration(key),
                loudness_lufs=_probe_loudness(key),
                size=stat.st_size, mtime=stat.st_mtime,
            )
            cache[key] = {
                "path": key, "name": file.name,
                "duration": track.duration,
                "loudnessLufs": track.loudness_lufs,
                "size": track.size, "mtime": track.mtime,
            }
        tracks.append(track)

    _save_cache(cache_path, cache)
    usable = [t for t in tracks if t.duration > 0]
    log(f"音乐库 {folder}：{len(usable)} 首可用"
        + (f"（跳过 {len(tracks) - len(usable)} 首）"
           if len(tracks) > len(usable) else ""))
    return tracks


def choose_track(tracks: list[MusicTrack], duration: float, *,
                 target_lufs: float | None = None) -> MusicTrack | None:
    """按响度接近程度挑一首；时长不足会循环铺满，不因此淘汰。"""
    usable = [t for t in tracks if t.duration > 0]
    if not usable:
        return None
    target = float(target_lufs if target_lufs is not None
                   else DEFAULT_TARGET_LUFS)
    return min(usable, key=lambda t: (match_score(t, target), t.name))


def match_score(track: MusicTrack, target_lufs: float | None = None) -> float:
    """响应度匹配分：越小越接近参考。缺失响度按目标值处理。"""
    target = float(target_lufs if target_lufs is not None
                   else DEFAULT_TARGET_LUFS)
    lufs = track.loudness_lufs if track.loudness_lufs is not None else target
    return round(abs(float(lufs) - target), 3)


def apply_music(ir: dict[str, Any], track: MusicTrack, duration: float, *,
                volume: float | None = None,
                fade_in: float = FADE_IN,
                fade_out: float = FADE_OUT) -> tuple[dict, dict]:
    """新增 a1 音频轨，循环铺满 duration；返回新 IR 与混音信息。"""
    import copy

    if duration <= 0 or track.duration <= 0:
        raise MusicError("目标时长或曲目时长必须为正")
    doc = copy.deepcopy(ir)
    vol = _volume(track, volume)

    media_id = _unique_id(doc.get("media") or [], "m_music", "id")
    media = {"id": media_id, "path": track.path,
             "duration": round(track.duration, 6), "hasAudio": True}
    doc.setdefault("media", []).append(media)

    track_id = _unique_id(doc.get("tracks") or [], "a1", "id")
    doc.setdefault("tracks", []).append({
        "id": track_id, "kind": "audio", "name": "背景音乐",
        "order": len(doc.get("tracks") or []),
        "volume": round(vol, 3),
    })

    clips = []
    cursor = 0.0
    while cursor < duration - 1e-6:
        take = min(track.duration, duration - cursor)
        clip = {
            "id": f"c_music_{len(clips) + 1:03d}",
            "media": media_id, "track": track_id,
            "srcIn": 0.0, "srcOut": round(take, 6),
            "tlIn": round(cursor, 6), "speed": 1.0,
            "origin": {"kind": "music", "path": track.path,
                       "name": track.name, "license": "user-provided"},
        }
        if not clips and fade_in > 0:
            clip["fadeIn"] = round(min(fade_in, take / 2), 3)
        if cursor + take >= duration - 1e-6 and fade_out > 0:
            clip["fadeOut"] = round(min(fade_out, take / 2), 3)
        clips.append(clip)
        cursor += take
    doc.setdefault("clips", []).extend(clips)

    from ..ir_v2 import V2Plan
    V2Plan.from_dict(doc).validate()

    info = {
        "mode": "local-library",
        "path": track.path,
        "name": track.name,
        "duration": round(track.duration, 3),
        "loudnessLufs": track.loudness_lufs,
        "volume": round(vol, 3),
        "loops": len(clips),
        "fadeIn": round(min(fade_in, track.duration / 2), 3),
        "fadeOut": round(min(fade_out, track.duration / 2), 3),
        "license": "user-provided",
    }
    return doc, info


def _volume(track: MusicTrack, volume: float | None) -> float:
    if volume is not None:
        return max(MIN_VOLUME, min(MAX_VOLUME, float(volume)))
    if track.loudness_lufs is None:
        return DEFAULT_VOLUME
    raw = 10.0 ** ((BGM_TARGET_LUFS - float(track.loudness_lufs)) / 20.0)
    return max(MIN_VOLUME, min(MAX_VOLUME, raw))


def _probe_duration(path: str) -> float:
    try:
        import av
        with av.open(path) as container:
            if container.duration and av.time_base:
                return round(float(container.duration) / av.time_base, 3)
            stream = next(
                (s for s in container.streams if s.type == "audio"), None)
            if stream is not None and stream.duration and stream.time_base:
                return round(float(stream.duration * stream.time_base), 3)
    except Exception:
        return 0.0
    return 0.0


def _probe_loudness(path: str) -> float | None:
    try:
        from ..reference.audio import analyze_audio
        metrics = analyze_audio(path)
        return metrics.loudness_lufs
    except Exception:
        return None


def _unique_id(items: list[dict], base: str, key: str = "id") -> str:
    used = {str(x.get(key)) for x in items}
    if base not in used:
        return base
    i = 2
    while f"{base}_{i}" in used:
        i += 1
    return f"{base}_{i}"


def _load_cache(path: str | Path | None) -> dict:
    if not path:
        return {}
    file = Path(path)
    if not file.is_file():
        return {}
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if str(raw.get("version")) != CACHE_VERSION:
        return {}
    tracks = raw.get("tracks")
    return tracks if isinstance(tracks, dict) else {}


def _save_cache(path: str | Path | None, cache: dict) -> None:
    if not path:
        return
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(
        {"version": CACHE_VERSION, "tracks": cache},
        ensure_ascii=False, indent=2), encoding="utf-8")


__all__ = [
    "MUSIC_EXTS", "CACHE_NAME", "MusicError", "MusicTrack",
    "scan_music", "choose_track", "match_score", "apply_music",
]
