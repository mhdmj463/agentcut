"""E3-3 / E3-4 粗剪装配：cut list → 保留区间 → IR（含字幕）。

做法是「重建时间线」而不是逐段波纹删除：
把保留下来的源区间按顺序首尾相接，等价于一次波纹删除，
但只产生一条可整体校验的 IR，失败可整体回滚。

字幕直接由词级时间戳映射到时间线，按字数/时长/停顿断行，
不会出现字幕超屏或与语音错位。
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..library.asr import Word
from .detect import Cut
from .segment import SENTENCE_END, join_words, strip_punct

# 两套内置字幕样式（Concat TextStyle 字段）
_STYLE_LECTURE = {
    "fontFamily": "Hanken Grotesk", "fontSize": 0.055, "fontWeight": 700,
    "color": "#FFFFFF", "align": "center", "lineHeight": 1.2,
    "strokeWidth": 0.012, "strokeColor": "#000000",
    "shadow": True, "paddingX": 0.02, "paddingY": 0.01, "radius": 0.01,
}
_STYLE_DYNAMIC = {
    "fontFamily": "Hanken Grotesk", "fontSize": 0.06, "fontWeight": 800,
    "color": "#FFE9B0", "align": "center", "lineHeight": 1.15,
    "strokeWidth": 0.022, "strokeColor": "#000000",
    "shadow": True, "paddingX": 0.02, "paddingY": 0.01, "radius": 0.01,
}

STYLES: dict[str, dict] = {
    # 知识口播：保守删减，字幕小一点放低处，不挡脸
    "lecture": {
        "min_silence": 1.0, "guard": 0.28, "pad": 0.06, "min_keep": 0.3,
        "max_chars": 16, "caption_offset_y": 0.33,
        "caption_style": _STYLE_LECTURE,
    },
    # 快节奏：停顿删得更狠，字幕更大更亮
    "vlog": {
        "min_silence": 0.7, "guard": 0.2, "pad": 0.05, "min_keep": 0.25,
        "max_chars": 10, "caption_offset_y": 0.28,
        "caption_style": _STYLE_DYNAMIC,
    },
}


@dataclass
class KeepRange:
    t_in: float
    t_out: float

    @property
    def duration(self) -> float:
        return self.t_out - self.t_in


def _merge_close(cuts: list[Cut], min_keep: float) -> list[Cut]:
    """两个 cut 之间的保留段太短就并成一个 cut，避免碎成单字。"""
    out: list[Cut] = []
    for c in sorted(cuts, key=lambda x: x.t_in):
        if out and c.t_in - out[-1].t_out < min_keep:
            out[-1] = replace(out[-1], t_out=max(out[-1].t_out, c.t_out))
        else:
            out.append(replace(c))
    return out


def keep_ranges(duration: float, cuts: list[Cut],
                pad: float = 0.06, min_keep: float = 0.3) -> list[KeepRange]:
    """cut list 的补集，两端留 pad，过短的保留段直接并入 cut。"""
    ranges: list[KeepRange] = []
    cursor = 0.0
    for c in _merge_close(cuts, min_keep):
        t_in = max(0.0, c.t_in - pad)
        t_out = min(duration, c.t_out + pad)
        if t_in - cursor >= min_keep:
            ranges.append(KeepRange(cursor, t_in))
        cursor = max(cursor, t_out)
    if duration - cursor >= min_keep:
        ranges.append(KeepRange(cursor, duration))
    return ranges


def _flush_line(line: list[Word]) -> str:
    text = join_words(line).rstrip("。！？!?；;…，,、：:")
    return text.strip()


def _split_balanced(words: list[Word], max_chars: int) -> list[list[Word]]:
    """按字数把一句话均分成若干行，避免贪心切出 1–2 字的孤尾。"""
    total = sum(len(strip_punct(w.text)) for w in words)
    if total <= max_chars or len(words) < 2:
        return [words]
    k = -(-total // max_chars)  # ceil
    cum, s = [], 0
    for w in words:
        s += len(strip_punct(w.text))
        cum.append(s)
    bounds = [0]
    for i in range(1, k):
        target = total * i / k
        lo, hi = max(bounds[-1] + 1, 1), len(words) - 1
        if lo > hi:
            break
        j = min(range(lo, hi + 1), key=lambda x: abs(cum[x - 1] - target))
        bounds.append(j)
    bounds.append(len(words))
    return [words[a:b] for a, b in zip(bounds, bounds[1:]) if b > a]


def caption_lines(words: list[Word], keep: KeepRange, tl_offset: float,
                  max_chars: int = 16, min_dur: float = 0.6,
                  max_dur: float = 3.5, gap_break: float = 0.4
                  ) -> list[dict]:
    """把落在 keep 区间内的词排成字幕行，时间是时间线时间。

    两步：先按标点/停顿切成语义块，再把过长的块按字数均衡分页。
    """
    chunks: list[list[Word]] = []
    cur: list[Word] = []

    def flush() -> None:
        nonlocal cur
        if cur:
            chunks.append(cur)
            cur = []

    for w in words:
        mid = (w.start + w.end) / 2
        if not (keep.t_in - 1e-6 <= mid <= keep.t_out + 1e-6):
            continue
        if cur:
            gap = w.start - cur[-1].end
            span = cur[-1].end - cur[0].start
            if (gap > gap_break or span > max_dur
                    or (cur[-1].text and cur[-1].text[-1] in SENTENCE_END)):
                flush()
        cur.append(w)
        if w.text and w.text[-1] in SENTENCE_END:
            flush()
    flush()

    lines: list[list[Word]] = []
    for chunk in chunks:
        lines.extend(_split_balanced(chunk, max_chars))

    raw: list[list] = []
    for line in lines:
        text = _flush_line(line)
        if not text:
            continue
        start = tl_offset + max(0.0, line[0].start - keep.t_in)
        end = tl_offset + min(keep.duration, line[-1].end - keep.t_in)
        raw.append([text, start, end])

    # 时长下限兜底，但不得压到下一行开始
    for i, item in enumerate(raw):
        start, end = item[1], item[2]
        end = max(end, start + min_dur)
        if i + 1 < len(raw):
            end = min(end, max(start + 0.2, raw[i + 1][1] - 0.02))
        item[2] = min(end, tl_offset + keep.duration)

    out: list[dict] = []
    prev_end = -1.0
    for text, start, end in raw:
        start = max(start, prev_end + 0.02 if prev_end >= 0 else 0.0)
        if end - start < 0.25:
            continue
        out.append({"text": text, "tlIn": round(start, 3),
                    "tlOut": round(end, 3)})
        prev_end = end

    # 「好」「对」这类一拍即过的短行并入下一行，避免单字字幕闪一下
    merged: list[dict] = []
    for item in out:
        if merged:
            prev = merged[-1]
            short = prev["tlOut"] - prev["tlIn"] < min_dur * 1.35
            near = item["tlIn"] - prev["tlOut"] < 0.35
            fits = (len(prev["text"]) + len(item["text"]) + 1 <= max_chars
                    and item["tlOut"] - prev["tlIn"] <= max_dur)
            if short and near and fits:
                merged[-1] = {"text": prev["text"] + "，" + item["text"],
                              "tlIn": prev["tlIn"], "tlOut": item["tlOut"]}
                continue
        merged.append(item)
    return merged


def make_plan(media_path: str, duration: float, words: list[Word],
              keeps: list[KeepRange], style: str = "lecture",
              fps: int = 30, width: int = 1920, height: int = 1080,
              name: str = "roughcut", with_captions: bool = True) -> dict:
    """保留区间 → IR v0.1（视频轨 + 字幕轨）。"""
    preset = STYLES[style]
    clips: list[dict] = []
    captions: list[dict] = []
    offset = 0.0
    for k in keeps:
        clips.append({
            "media": "src", "track": "v1",
            "srcIn": round(k.t_in, 3), "srcOut": round(k.t_out, 3),
            "tlIn": round(offset, 3),
        })
        if with_captions and words:
            captions.extend(caption_lines(
                words, k, offset, max_chars=preset["max_chars"]))
        offset += k.duration

    return {
        "version": "0.1",
        "project": {"name": name, "fps": fps, "width": width, "height": height},
        "media": [{"id": "src", "path": media_path,
                   "duration": round(duration, 3)}],
        "tracks": [{"id": "v1", "kind": "video"}],
        "clips": clips,
        "captions": captions,
        "captionStyle": {
            "offsetY": preset["caption_offset_y"],
            "style": preset["caption_style"],
        },
    }
