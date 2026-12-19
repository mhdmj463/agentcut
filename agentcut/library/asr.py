"""语音转写：faster-whisper 词级时间戳。

模型首次使用时从 HuggingFace 下载（默认 base，约 150MB）。
国内网络慢时设环境变量 HF_ENDPOINT=https://hf-mirror.com。
转写失败不影响索引——返回空列表，调用方当作「无语音」处理。
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass

# 汉字之间的空格（whisper 中文逐字切词造成的）去掉，避免破坏关键词检索
_CJK_SPACE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")

_T2S = None


def to_simplified(text: str) -> str:
    """繁→简归一化（opencc 不可用时原样返回）。"""
    global _T2S
    if not text:
        return text
    try:
        if _T2S is None:
            from opencc import OpenCC
            _T2S = OpenCC("t2s")
        return _T2S.convert(text)
    except Exception:
        return text


def normalize_text(text: str) -> str:
    """清洗转写文本：去汉字间空格 + 繁转简。"""
    return to_simplified(_CJK_SPACE.sub("", text or ""))


@dataclass
class Word:
    text: str
    start: float
    end: float


def transcribe(path: str, model_size: str = "base",
               language: str | None = None,
               device: str | None = None,
               vad_filter: bool = False) -> list[Word]:
    """返回词级结果 [(text, start, end), ...]，秒。失败返回 []。

    device 默认 cpu（auto 在缺 CUDA 库的机器上会因 cublas 缺失崩溃）。
    可用环境变量 AGENTCUT_ASR_DEVICE=cuda 覆盖。
    vad_filter 默认关闭：实测 Silero VAD 会把偏低音量的口播整段滤掉，
    反而不如直接交给 whisper；需要时显式传 True。
    """
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return []
    dev = device or os.environ.get("AGENTCUT_ASR_DEVICE", "cpu")
    try:
        model = WhisperModel(model_size, device=dev, compute_type="int8")
        # 不把前文当上下文：否则同一段音频重转时会漂出不同的同音错字
        # （乌起/乌企），纠错规则也就追不完。beam=1 在中文口播上比 beam=5 准。
        segments, _info = model.transcribe(
            path, language=language, word_timestamps=True,
            vad_filter=vad_filter, beam_size=1,
            condition_on_previous_text=False,
        )
        words: list[Word] = []
        for seg in segments:
            for w in seg.words or []:
                words.append(Word(w.word.strip(), float(w.start), float(w.end)))
        return words
    except Exception as e:
        print(f"[asr] 转写失败 {path}: {e}", file=sys.stderr)
        return []


def assign_to_shots(words: list[Word],
                    shots: list[tuple[float, float]]) -> list[str]:
    """把词按时间分配到镜头，返回每个镜头的转写文本。
    一个词落入多个镜头时取中点所在镜头。
    相邻汉字间的空格会被去掉（中文逐字切词造成）。"""
    out = [""] * len(shots)
    for w in words:
        mid = (w.start + w.end) / 2
        for i, (t_in, t_out) in enumerate(shots):
            if t_in <= mid < t_out or (i == len(shots) - 1 and mid <= t_out):
                out[i] = (out[i] + " " + w.text).strip()
                break
    return [normalize_text(t) for t in out]


def set_hf_mirror() -> None:
    if not os.environ.get("HF_ENDPOINT"):
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
