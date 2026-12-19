"""E3-1 转写分段与断句。

原始 ASR 的切分只按声学停顿，不能直接当句子用。这里按三条规则重新断句：

  1. 标点：词尾带 。！？；… 立即收句（逗号只在与停顿时一起作用）
  2. 停顿：相邻词间隔超过 max_gap 就断开
  3. 长度：单句超过 max_dur 强制断开，避免字幕一屏放不下

碎片（短于 min_dur）并入相邻句，避免产生「嗯。」这类单句。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..library.asr import Word, normalize_text

SENTENCE_END = "。！？!?；;…"
_PUNCT = re.compile(r"[。！？!?；;…，,、：:（）()\"“”'‘’\s]")
_LATIN = re.compile(r"[A-Za-z0-9]")
# 数字/英文/百分号/小数点连在一起时，中间的停顿不算句间停顿
_CONT = re.compile(r"[A-Za-z0-9.%]")


def strip_punct(text: str) -> str:
    """去掉标点与空白，用于内容比较（语气词、重复词判定）。"""
    return _PUNCT.sub("", text or "")


def join_words(words: list[Word]) -> str:
    """把词拼成自然文本：中文直接相连，英文/数字之间补空格。"""
    out = ""
    for w in words:
        t = w.text
        if not t:
            continue
        if out and _LATIN.match(t[0]) and _LATIN.match(out[-1]):
            out += " " + t
        else:
            out += t
    return normalize_text(out)


@dataclass
class Segment:
    text: str
    t_in: float
    t_out: float

    @property
    def duration(self) -> float:
        return self.t_out - self.t_in


def _make(words: list[Word]) -> Segment:
    return Segment(text=join_words(words), t_in=words[0].start,
                   t_out=words[-1].end)


def build_segments(words: list[Word], max_gap: float = 0.65,
                   max_dur: float = 12.0, min_dur: float = 0.45) -> list[Segment]:
    """词级时间戳 → 句级分段。"""
    if not words:
        return []

    raw: list[Segment] = []
    cur: list[Word] = []
    for w in words:
        if cur:
            gap = w.start - cur[-1].end
            too_long = (cur[-1].end - cur[0].start) > max_dur
            continues = (_CONT.match(cur[-1].text[-1:] or "")
                         and _CONT.match(w.text[:1] or ""))
            if (gap > max_gap and not continues) or too_long:
                raw.append(_make(cur))
                cur = []
        cur.append(w)
        if w.text and w.text[-1] in SENTENCE_END:
            raw.append(_make(cur))
            cur = []
    if cur:
        raw.append(_make(cur))

    # 碎片并入相邻句：优先并到前一句，第一句则并到后一句
    merged: list[Segment] = []
    for seg in raw:
        if merged and seg.duration < min_dur:
            prev = merged[-1]
            merged[-1] = Segment(text=prev.text + seg.text,
                                 t_in=prev.t_in, t_out=seg.t_out)
        else:
            merged.append(seg)
    if len(merged) > 1 and merged[0].duration < min_dur:
        first = merged.pop(0)
        merged[0] = Segment(text=first.text + merged[0].text,
                            t_in=first.t_in, t_out=merged[0].t_out)

    return merged
