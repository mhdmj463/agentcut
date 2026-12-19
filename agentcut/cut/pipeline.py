"""E3-5 端到端编排：素材 → 词级转写 → 断句 → cut list → 粗剪 IR。

素材没索引过也能直接剪：先按需建索引（词级转写落库），再走决策层。
索引结果与 `agentcut index` 完全一致，不存在两套缓存。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..library import db, indexer, probe
from ..library.asr import Word
from . import detect, planner, segment


@dataclass
class Analysis:
    media_path: str
    duration: float
    words: list[Word]
    segments: list[segment.Segment]
    cuts: list[detect.Cut]
    keeps: list[planner.KeepRange]
    plan: dict

    @property
    def removed_seconds(self) -> float:
        return detect.total_seconds(self.cuts)

    @property
    def speech_seconds(self) -> float:
        if not self.words:
            return 0.0
        return max(0.0, self.words[-1].end - self.words[0].start)

    @property
    def cut_ratio(self) -> float:
        span = self.speech_seconds
        return self.removed_seconds / span if span else 0.0

    @property
    def out_duration(self) -> float:
        return sum(k.duration for k in self.keeps)


def read_words(conn, media_id: int) -> list[Word]:
    rows = conn.execute(
        "SELECT text, start, end FROM words WHERE media_id = ? ORDER BY idx",
        (media_id,),
    ).fetchall()
    return [Word(r["text"], float(r["start"]), float(r["end"])) for r in rows]


def ensure_words(media_path: str, home_dir: Path | None = None,
                 reindex: bool = False, asr_model: str = "base",
                 asr_lang: str | None = None,
                 log=print) -> tuple[list[Word], float, int, int]:
    """返回 (词级时间戳, 素材时长, 宽, 高)。缺索引/缺词时自动补建。

    宽高来自索引，用于让成片沿用素材画幅（竖屏口播不会被塞进 16:9 画布）。
    """
    resolved = str(Path(media_path).resolve())
    if not Path(resolved).exists():
        raise FileNotFoundError(f"素材不存在：{media_path}")
    home_p = db.home(home_dir)

    def fetch() -> tuple[float | None, list[Word], int, int]:
        conn = db.connect(home_p)
        try:
            row = conn.execute(
                "SELECT id, duration, width, height FROM media WHERE path = ?",
                (resolved,),
            ).fetchone()
            if not row:
                return None, [], 0, 0
            return (row["duration"], read_words(conn, row["id"]),
                    int(row["width"] or 0), int(row["height"] or 0))
        finally:
            conn.close()

    duration, words, width, height = fetch()
    if duration is None or not words or reindex:
        log(f"建索引 / 词级转写（{asr_model}）…")
        indexer.index_folder(resolved, home_dir=home_p, reindex=True,
                             asr_model=asr_model, asr_lang=asr_lang, log=log)
        duration, words, width, height = fetch()

    if duration is None:
        info = probe.probe(resolved)
        duration = info.duration
        width, height = info.width, info.height
    if duration is None:
        raise RuntimeError(f"无法取得素材时长：{media_path}")
    return words, float(duration), width, height


def analyze(media_path: str, home_dir: Path | None = None,
            style: str = "lecture", reindex: bool = False,
            asr_model: str = "base", asr_lang: str | None = None,
            min_silence: float | None = None,
            use_fillers: bool = True, use_repetition: bool = True,
            keep_ids: set[str] | None = None,
            with_captions: bool = True, log=print) -> Analysis:
    """完整分析并产出粗剪 IR（不执行构建）。"""
    if style not in planner.STYLES:
        raise ValueError(f"未知风格 {style!r}，可选：{', '.join(planner.STYLES)}")
    preset = planner.STYLES[style]

    words, duration, width, height = ensure_words(media_path, home_dir, reindex,
                                                  asr_model, asr_lang, log)
    segments = segment.build_segments(words)
    cuts = detect.build_cut_list(
        words, segments, duration,
        min_silence=min_silence if min_silence is not None else preset["min_silence"],
        guard=preset["guard"],
        use_fillers=use_fillers, use_repetition=use_repetition,
    )
    if keep_ids:
        cuts = [c for c in cuts if c.id not in keep_ids]
    keeps = planner.keep_ranges(duration, cuts, pad=preset["pad"],
                                min_keep=preset["min_keep"])
    plan = planner.make_plan(
        str(Path(media_path).resolve()), duration, words, keeps, style=style,
        width=width or 1920, height=height or 1080,
        name=f"{Path(media_path).stem}-rough", with_captions=with_captions,
    )
    return Analysis(str(Path(media_path).resolve()), duration, words,
                    segments, cuts, keeps, plan)
