"""参考视频音频指标：响度、静音比例、是否可能有音乐。

v1 用 PyAV 解码成单声道 PCM，按 0.1s 小块算 RMS：
  · 整体响度用 RMS dBFS 近似 LUFS（文档中标注为近似值）；
  · 静音比例 = 低于 -45 dBFS 的小块占比；
  · 音乐判断只做保守启发：无转写但有持续声音 → 可能有音乐；
    有转写且语音占比高 → 判定无音乐；其余返回 None。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..library.asr import Word, normalize_text

SILENCE_DBFS = -45.0
BLOCK_SECONDS = 0.1


@dataclass
class AudioMetrics:
    loudness_lufs: float | None = None
    silence_ratio: float | None = None
    music: bool | None = None
    music_confidence: float = 0.0
    speech_rate: float | None = None


def analyze_audio(path: str, words: list[Word] | None = None,
                  duration: float | None = None,
                  has_audio: bool = True) -> AudioMetrics:
    """解码音频并返回指标；无音轨或解码失败时返回空指标。"""
    words = words or []
    speech_rate = _speech_rate(words)
    if not has_audio:
        return AudioMetrics(speech_rate=speech_rate, music=False,
                            music_confidence=0.1)

    blocks = _block_rms(path)
    if not blocks:
        return AudioMetrics(speech_rate=speech_rate)

    arr = np.asarray(blocks, dtype=np.float32)
    rms = float(np.sqrt(np.mean(np.square(arr))))
    loudness = 20.0 * np.log10(max(rms, 1e-9))
    silent = float(np.mean(arr < 10 ** (SILENCE_DBFS / 20.0)))
    voiced = 1.0 - silent

    music, music_conf = _music_guess(words, duration, voiced)
    return AudioMetrics(
        loudness_lufs=round(float(loudness), 1),
        silence_ratio=round(silent, 3),
        music=music,
        music_confidence=music_conf,
        speech_rate=speech_rate,
    )


def _block_rms(path: str) -> list[float]:
    """按 0.1s 小块返回 RMS；解码失败返回空列表。"""
    try:
        import av
    except Exception:
        return []
    try:
        with av.open(path) as container:
            stream = next(
                (s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                return []
            rate = int(stream.rate or 16000)
            block = max(1, int(rate * BLOCK_SECONDS))
            resampler = av.AudioResampler(
                format="flt", layout="mono", rate=rate)
            out: list[float] = []
            carry = np.zeros(0, dtype=np.float32)
            for frame in container.decode(stream):
                for converted in _as_frames(resampler.resample(frame)):
                    arr = converted.to_ndarray().astype(np.float32).reshape(-1)
                    if carry.size:
                        arr = np.concatenate([carry, arr])
                    usable = (arr.size // block) * block
                    if usable:
                        chunks = arr[:usable].reshape(-1, block)
                        out.extend(float(np.sqrt(np.mean(np.square(c))))
                                   for c in chunks)
                    carry = arr[usable:]
            for converted in _as_frames(resampler.resample(None)):
                arr = converted.to_ndarray().astype(np.float32).reshape(-1)
                carry = np.concatenate([carry, arr])
            if carry.size:
                out.append(float(np.sqrt(np.mean(np.square(carry)))))
            return out
    except Exception:
        return []


def _as_frames(result) -> list:
    if result is None:
        return []
    if isinstance(result, (list, tuple)):
        return list(result)
    return [result]


def _speech_rate(words: list[Word]) -> float | None:
    """汉字/字符数 ÷ 实际发声时长，单位 字/秒。"""
    if not words:
        return None
    chars = sum(len(normalize_text(w.text).strip()) for w in words)
    spoken = sum(max(0.0, w.end - w.start) for w in words)
    if chars <= 0 or spoken <= 1e-6:
        return None
    return round(chars / spoken, 2)


def _music_guess(words: list[Word], duration: float | None,
                 voiced: float) -> tuple[bool | None, float]:
    if duration and words:
        spoken = sum(max(0.0, w.end - w.start) for w in words)
        if spoken / max(duration, 1e-6) > 0.6:
            return False, 0.55
    if not words and voiced > 0.3:
        return True, 0.4
    return None, 0.2


__all__ = ["SILENCE_DBFS", "BLOCK_SECONDS", "AudioMetrics", "analyze_audio"]
