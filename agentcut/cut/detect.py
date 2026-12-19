"""E3-2 废话、停顿与重复检测。

纯规则实现（不依赖小模型），三类可删区间：

  · 停顿：词间静音超过阈值，切掉中间部分，两端各留 guard 秒当呼吸感
  · 语气词：嗯 / 呃 / 那个 / 就是说 … 只在独立成词且前后有停顿时判为废话
  · 重复：紧邻的叠词（「我们我们」）与紧挨着的重录句（保留后一次）

每个区间都带理由与置信度，且带 id。用户可以用 `--keep c3,c7`
一键恢复任意一条，因此误删是可逆的。

这里的判断刻意保守：宁可少删，也不把正常语义删掉。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..library.asr import Word
from .segment import Segment, strip_punct

# 纯语气词：独立出现且前面有停顿时，几乎不承载语义
FILLER_PHONETIC = {"嗯", "恩", "呃", "额", "啊", "哦", "唔", "喔", "唉", "诶",
                   "哎呀", "哎", "咦", "哼"}
# 口头禅短语：只有在明显停顿后才删（否则可能是正常用法，如「这个方案」）
FILLER_PHRASE = {"那个", "这个", "就是说", "就是呢", "然后呢", "对吧",
                 "是吧", "你知道吧", "怎么说呢", "反正吧"}


@dataclass
class Cut:
    t_in: float
    t_out: float
    kind: str                 # silence | filler | repetition | retake
    reason: str
    confidence: float
    text: str = ""
    id: str = ""

    @property
    def duration(self) -> float:
        return self.t_out - self.t_in


def _add(out: list[Cut], t_in: float, t_out: float, kind: str,
         reason: str, confidence: float, text: str = "") -> None:
    if t_out - t_in >= 0.15:
        out.append(Cut(max(0.0, t_in), t_out, kind, reason, confidence, text))


def detect_silence(words: list[Word], duration: float,
                   min_gap: float = 1.0, guard: float = 0.28) -> list[Cut]:
    """词间长停顿 + 首尾静音。"""
    out: list[Cut] = []
    if not words:
        return out

    if words[0].start >= min_gap:
        _add(out, 0.0, words[0].start - guard, "silence",
             f"开头静音 {words[0].start:.2f}s", 0.9)

    for a, b in zip(words, words[1:]):
        gap = b.start - a.end
        if gap >= min_gap:
            _add(out, a.end + guard, b.start - guard, "silence",
                 f"停顿 {gap:.2f}s", 0.9)

    tail = duration - words[-1].end
    if tail >= min_gap:
        _add(out, words[-1].end + guard, duration, "silence",
             f"结尾静音 {tail:.2f}s", 0.9)
    return out


def detect_fillers(words: list[Word]) -> list[Cut]:
    out: list[Cut] = []
    for i, w in enumerate(words):
        token = strip_punct(w.text)
        if not token:
            continue
        before = w.start - words[i - 1].end if i else 99.0
        after = words[i + 1].start - w.end if i + 1 < len(words) else 99.0
        dur = w.end - w.start

        if token in FILLER_PHONETIC and dur <= 1.2 and before >= 0.18:
            _add(out, w.start, w.end, "filler", f"语气词「{token}」", 0.8, token)
        elif (token in FILLER_PHRASE and dur <= 0.9
              and before >= 0.25 and after >= 0.12):
            _add(out, w.start, w.end, "filler", f"口头禅「{token}」", 0.55, token)
    return out


def detect_repetitions(words: list[Word],
                       segments: list[Segment]) -> list[Cut]:
    out: list[Cut] = []
    # 紧邻叠词：我们我们 / 我我我。
    # 单字重复是正常中文叠词（聊聊、看看、慢慢），必须连续 3 次以上才判废话；
    # 双字以上的连续重复（我们我们）才是口误。
    i = 0
    while i < len(words):
        j = i
        while (j + 1 < len(words)
               and strip_punct(words[j + 1].text) == strip_punct(words[i].text)
               and words[j + 1].start - words[j].end <= 0.25):
            j += 1
        run = j - i + 1
        token = strip_punct(words[i].text)
        if token and run >= 2 and (len(token) >= 2 or run >= 3):
            _add(out, words[i + 1].start, words[j].end, "repetition",
                 f"重复「{token}」×{run}", 0.8, token)
        i = j + 1

    # 紧挨着的重录：同一句话立刻重说一遍，删前保后
    for a, b in zip(segments, segments[1:]):
        ta, tb = strip_punct(a.text), strip_punct(b.text)
        if len(ta) >= 5 and ta == tb and b.t_in - a.t_out <= 2.5:
            _add(out, a.t_in, a.t_out, "retake",
                 "重录：同一句连说两次，保留后一次", 0.6, a.text)
    return out


def merge(cuts: list[Cut]) -> list[Cut]:
    """合并重叠/相接区间，并分配稳定 id。"""
    if not cuts:
        return []
    ordered = sorted(cuts, key=lambda c: (c.t_in, c.t_out))
    merged: list[Cut] = []
    for c in ordered:
        if merged and c.t_in <= merged[-1].t_out + 0.05:
            prev = merged[-1]
            reasons = prev.reason if c.reason in prev.reason else f"{prev.reason}；{c.reason}"
            main = c if c.confidence > prev.confidence else prev
            merged[-1] = Cut(
                t_in=prev.t_in, t_out=max(prev.t_out, c.t_out),
                kind=main.kind, reason=reasons,
                confidence=max(prev.confidence, c.confidence),
                text=(prev.text + c.text)[:80],
            )
        else:
            merged.append(Cut(c.t_in, c.t_out, c.kind, c.reason,
                              c.confidence, c.text))
    for i, c in enumerate(merged, 1):
        c.id = f"c{i}"
    return merged


def build_cut_list(words: list[Word], segments: list[Segment],
                   duration: float, min_silence: float = 1.0,
                   guard: float = 0.28, use_fillers: bool = True,
                   use_repetition: bool = True) -> list[Cut]:
    cuts = detect_silence(words, duration, min_silence, guard)
    if use_fillers:
        cuts += detect_fillers(words)
    if use_repetition:
        cuts += detect_repetitions(words, segments)
    return merge(cuts)


def total_seconds(cuts: list[Cut]) -> float:
    return sum(c.duration for c in cuts)
