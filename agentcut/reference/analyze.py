"""参考视频拆解流水线：probe → shots → ASR → visual / audio → structure。

    analyze_reference(path) -> ReferenceProfile

v1 只做可测量的指标：节奏、镜头长度、景别、运动、色彩、响度、语速、
节拍角色启发。转场类型、字幕 OCR、BPM 等留到 v1.1。
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any, Callable

import cv2
import numpy as np

from ..library import visual
from ..library.asr import Word, normalize_text, transcribe
from ..library.cards import analyze_frame
from ..library.shots import detect_shots
from .audio import analyze_audio
from .ingest import ingest_local
from .model import (
    Audio, Beat, Pacing, ReferenceProfile, Script, Structure,
    StyleEmbedding, Visual,
)

Log = Callable[[str], None]

PUNCT_END = set("。！？!?；;")
HOOK_WORDS = ("为什么", "怎么", "如何", "你知道吗", "有没有", "别再", "千万不要")
PROOF_WORDS = ("比如", "例如", "数据显示", "实验", "我自己", "朋友", "案例")
CTA_WORDS = ("关注", "订阅", "点赞", "评论", "留言", "收藏", "follow", "subscribe")
ROLE_INTENT = {
    "hook": "制造好奇",
    "context": "交代背景",
    "point": "给出论点",
    "proof": "提供证据",
    "cta": "引导行动",
}


def confidence_for(*, shots: int, words: int, has_audio: bool,
                   loudness: float | None, palette: bool) -> dict[str, float]:
    """只对「本素材能可靠算出来」的字段给置信度。

    不适用的字段直接不出现，而不是写一个很低的数——低置信度应该表示
    「算出来了但没把握」，不适用表示「这个素材没有这个维度」。
    之前把无台词素材的 script 记 0.2、未实现的 styleEmbedding 记 0.0，
    导致低置信度占比被无谓拉高（游戏素材 0.667）。
    """
    conf: dict[str, float] = {}
    if shots:
        # 镜头数只影响节奏统计的稳定性；结构即便无台词也能由镜头切分确定
        conf["pacing"] = 0.9 if shots >= 2 else 0.6
        conf["structure"] = 0.8 if words else 0.65
        conf["visual"] = 0.75 if palette else 0.3
    if words:
        conf["script"] = 0.7
    if has_audio and loudness is not None:
        conf["audio"] = 0.7
    return conf


def analyze_reference(path: str, *, use_asr: bool = True,
                      asr_model: str = "base",
                      language: str | None = None,
                      concat_bin: str | None = None,
                      log: Log = print) -> ReferenceProfile:
    """拆解一条本地参考视频，返回可校验的 ReferenceProfile。"""
    log(f"参考视频接入：{path}")
    source, info = ingest_local(path, concat_bin=concat_bin, language=language)
    log(f"  时长 {source.duration:.2f}s · "
        f"{source.width}x{source.height} @ {source.fps or '?'} fps · "
        f"{'有' if source.has_audio else '无'}音轨")

    shots = _shots(path, source.duration)
    log(f"  镜头 {len(shots)} 个")

    words: list[Word] = []
    if use_asr and source.has_audio:
        log(f"  转写（{asr_model}）…")
        try:
            words = transcribe(path, model_size=asr_model, language=language)
        except Exception as exc:  # 转写失败不阻塞拆解
            log(f"  转写失败，按无台词处理：{exc}")
            words = []
    log(f"  词 {len(words)} 个")

    visual_metrics = _analyze_visual(path, shots)
    audio_metrics = analyze_audio(path, words, source.duration,
                                  source.has_audio)
    structure = _analyze_structure(shots, words, source.duration)
    pacing = _analyze_pacing(shots, source.duration, words,
                             audio_metrics.silence_ratio)
    script = _analyze_script(words, structure)
    broll = _broll_ratio(shots, words)
    visual_metrics["broll_ratio"] = broll

    profile = ReferenceProfile(
        source=source,
        structure=structure,
        pacing=pacing,
        visual=Visual(**visual_metrics),
        audio=Audio(
            speech_rate=audio_metrics.speech_rate,
            music=audio_metrics.music,
            beats_per_minute=None,
            loudness_lufs=audio_metrics.loudness_lufs,
            sfx_density=None,
        ),
        script=script,
        style_embedding=StyleEmbedding(model=visual.current_model(), ref=None),
        confidence=confidence_for(
            shots=len(shots), words=len(words),
            has_audio=bool(source.has_audio),
            loudness=audio_metrics.loudness_lufs,
            palette=bool(visual_metrics.get("palette")),
        ),
    )
    profile.validate()
    return profile


# ------------------------------------------------------------------ 镜头与视觉

def _shots(path: str, duration: float) -> list[tuple[float, float]]:
    try:
        shots = detect_shots(path)
    except Exception:
        shots = []
    if shots:
        return shots
    return [(0.0, duration)] if duration > 0 else []


def _analyze_visual(path: str, shots: list[tuple[float, float]]) -> dict[str, Any]:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return _empty_visual()
    sizes: dict[str, int] = {}
    motions: dict[str, int] = {}
    brightness: list[float] = []
    contrast: list[float] = []
    palette_pixels: list[np.ndarray] = []
    try:
        for t_in, t_out in shots:
            mid = t_in + (t_out - t_in) * 0.5
            frame = _read_at(cap, mid)
            if frame is not None:
                info = analyze_frame(frame)
                if info.get("shot_size"):
                    key = info["shot_size"]
                    sizes[key] = sizes.get(key, 0) + 1
                brightness.append(float(np.mean(cv2.cvtColor(
                    frame, cv2.COLOR_BGR2GRAY))) / 255.0)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                contrast.append(float(np.std(gray)) / 255.0)
                palette_pixels.append(_palette_sample(frame))
            prev = _read_at(cap, t_in + (t_out - t_in) * 0.15)
            nxt = _read_at(cap, t_in + (t_out - t_in) * 0.85)
            motion = _motion_class(prev, nxt)
            if motion:
                motions[motion] = motions.get(motion, 0) + 1
    finally:
        cap.release()

    return {
        "shot_size_distribution": _distribution(sizes),
        "motion": _distribution(motions),
        "palette": _palette(palette_pixels),
        "brightness": round(float(np.mean(brightness)), 3) if brightness else None,
        "contrast": round(float(np.mean(contrast)), 3) if contrast else None,
        "transitions": {},
        "captions": {"present": None, "position": None, "style": None},
    }


def _read_at(cap, seconds: float):
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, seconds) * 1000)
    ok, frame = cap.read()
    return frame if ok else None


def _motion_class(prev, nxt) -> str | None:
    if prev is None or nxt is None:
        return None
    g1 = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(nxt, cv2.COLOR_BGR2GRAY)
    h, w = g1.shape[:2]
    if w <= 0:
        return None
    scale = 160.0 / w
    size = (160, max(1, int(h * scale)))
    g1 = cv2.resize(g1, size)
    g2 = cv2.resize(g2, size)
    try:
        flow = cv2.calcOpticalFlowFarneback(
            g1, g2, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    except Exception:
        return None
    mag = np.linalg.norm(flow, axis=2)
    mean_mag = float(np.mean(mag))
    if mean_mag < 0.5:
        return "static"
    consistency = float(np.hypot(np.mean(flow[..., 0] / (mag + 1e-6)),
                                 np.mean(flow[..., 1] / (mag + 1e-6))))
    if mean_mag >= 2.0 and consistency >= 0.7:
        return "push"
    return "handheld"


def _palette_sample(frame) -> np.ndarray:
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (max(1, w // 8), max(1, h // 8)))
    pixels = small.reshape(-1, 3).astype(np.float32)
    step = max(1, len(pixels) // 400)
    return pixels[::step]


def _palette(samples: list[np.ndarray]) -> list[str]:
    if not samples:
        return []
    pixels = np.vstack(samples)
    if len(pixels) < 3:
        return []
    try:
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
        _, labels, centers = cv2.kmeans(
            pixels, 3, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
        counts = np.bincount(labels.flatten(), minlength=3)
        order = np.argsort(-counts)
        out: list[str] = []
        for i in order:
            b, g, r = centers[i]
            color = f"#{int(r):02x}{int(g):02x}{int(b):02x}"
            if color not in out:
                out.append(color)
        return out
    except Exception:
        return []


def _distribution(counts: dict[str, int]) -> dict[str, float]:
    total = sum(counts.values())
    if total <= 0:
        return {}
    return {k: round(v / total, 3) for k, v in counts.items()}


def _empty_visual() -> dict[str, Any]:
    return {
        "shot_size_distribution": {},
        "motion": {},
        "palette": [],
        "brightness": None,
        "contrast": None,
        "transitions": {},
        "captions": {"present": None, "position": None, "style": None},
    }


def _broll_ratio(shots: list[tuple[float, float]],
                 words: list[Word]) -> float | None:
    if not shots:
        return None
    empty = 0
    for t_in, t_out in shots:
        has_word = any(t_in <= (w.start + w.end) / 2 < t_out for w in words)
        if not has_word:
            empty += 1
    return round(empty / len(shots), 3)


# ------------------------------------------------------------------ 结构

@dataclass
class _Sentence:
    text: str
    start: float
    end: float


def _sentences(words: list[Word]) -> list[_Sentence]:
    out: list[_Sentence] = []
    cur: list[Word] = []
    chars = 0
    for i, word in enumerate(words):
        if not cur:
            chars = 0
        cur.append(word)
        chars += len(normalize_text(word.text).strip())
        text = word.text.strip()
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt.start - word.end) if nxt else 0.0
        if (text[-1:] in PUNCT_END) or gap >= 0.6 or chars >= 22 or nxt is None:
            out.append(_Sentence(
                text=normalize_text(" ".join(w.text for w in cur)).strip(),
                start=cur[0].start, end=cur[-1].end))
            cur = []
    return out


def _analyze_structure(shots: list[tuple[float, float]], words: list[Word],
                       duration: float) -> Structure:
    sentences = _sentences(words)
    if sentences:
        beats = []
        total = len(sentences)
        for i, sent in enumerate(sentences):
            role = _role_for(sent.text, i, total)
            start = max(0.0, min(sent.start, duration))
            end = max(start + 0.001, min(sent.end, duration))
            beats.append(Beat(
                id=f"b{i + 1}", role=role,
                start=round(start, 3), end=round(end, 3),
                text=sent.text,
                shot_ids=_shot_ids(shots, start, end),
                intent=ROLE_INTENT.get(role, ""),
            ))
        return Structure(role_sequence=[b.role for b in beats], beats=beats)

    # 无台词：按镜头或等分时间给出骨架，角色只做位置启发
    beats = []
    if len(shots) <= 6:
        bounds = shots
    else:
        bounds = [(duration * i / 5, duration * (i + 1) / 5) for i in range(5)]
    total = len(bounds)
    for i, (t_in, t_out) in enumerate(bounds):
        role = _role_for("", i, total)
        beats.append(Beat(
            id=f"b{i + 1}", role=role,
            start=round(t_in, 3), end=round(t_out, 3),
            text="",
            shot_ids=_shot_ids(shots, t_in, t_out),
            intent=ROLE_INTENT.get(role, ""),
        ))
    return Structure(role_sequence=[b.role for b in beats], beats=beats)


def _role_for(text: str, index: int, total: int) -> str:
    if total == 1:
        return "hook"
    if index == 0:
        return "hook"
    if index == total - 1:
        return "cta" if any(k in text for k in CTA_WORDS) else "point"
    if any(k in text for k in PROOF_WORDS):
        return "proof"
    return "context" if index <= total // 2 else "point"


def _shot_ids(shots: list[tuple[float, float]], start: float,
              end: float) -> list[int]:
    ids = []
    for i, (t_in, t_out) in enumerate(shots):
        mid = (t_in + t_out) / 2
        if start <= mid < end:
            ids.append(i)
    return ids


# ------------------------------------------------------------------ 节奏与文案

def _analyze_pacing(shots: list[tuple[float, float]], duration: float,
                    words: list[Word],
                    audio_silence: float | None) -> Pacing:
    lengths = [round(t_out - t_in, 3) for t_in, t_out in shots]
    cuts = max(len(shots) - 1, 0)
    cpm = round(cuts / duration * 60.0, 2) if duration > 0 else 0.0
    median = round(float(statistics.median(lengths)), 3) if lengths else 0.0
    return Pacing(
        cuts_per_minute=cpm,
        median_shot=median,
        shot_lengths=lengths,
        fastest_window=_fastest_window([t_in for t_in, _ in shots], duration),
        silence_ratio=_silence_ratio(words, duration, audio_silence),
    )


def _fastest_window(starts: list[float], duration: float) -> list[float]:
    window = min(10.0, duration)
    if duration <= 0 or not starts:
        return [0.0, round(max(0.0, duration), 3)]
    best_start, best_count = 0.0, -1
    for s in [0.0] + sorted(starts):
        if s + window > duration + 1e-6:
            s = max(0.0, duration - window)
        count = sum(1 for t in starts if s <= t < s + window)
        if count > best_count:
            best_start, best_count = s, count
    return [round(best_start, 3), round(min(duration, best_start + window), 3)]


def _silence_ratio(words: list[Word], duration: float,
                   audio_silence: float | None) -> float:
    if words and duration > 0:
        spoken = sum(max(0.0, min(w.end, duration) - max(0.0, w.start))
                     for w in words)
        return round(min(1.0, max(0.0, 1.0 - spoken / duration)), 3)
    return round(float(audio_silence or 0.0), 3)


def _analyze_script(words: list[Word], structure: Structure) -> Script:
    sentences = _sentences(words)
    lengths = [len(s.text) for s in sentences if s.text]
    median = round(float(statistics.median(lengths)), 1) if lengths else 0.0
    first = structure.beats[0].text if structure.beats else ""
    last = structure.beats[-1].text if structure.beats else ""
    hook = "question" if ("?" in first or "？" in first
                          or any(k in first for k in HOOK_WORDS)) else "statement"
    if any(k in last for k in ("关注", "订阅", "follow", "subscribe")):
        cta = "follow"
    elif any(k in last for k in ("点赞", "like")):
        cta = "like"
    elif any(k in last for k in ("评论", "留言", "comment")):
        cta = "comment"
    else:
        cta = "none"
    tone = "direct" if (median and median <= 18) or "你" in first else "calm"
    return Script(hook_pattern=hook, median_sentence_length=median,
                  cta=cta, tone=tone)


__all__ = ["analyze_reference"]
