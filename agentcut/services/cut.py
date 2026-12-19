"""口播粗剪服务：分析、cut list、执行构建。"""

from __future__ import annotations

import datetime
from pathlib import Path

from ..cut import pipeline
from ..ir import Plan
from .config import Settings, emit
from .timeline import _build_dict
from ..executor import build as executor_build


class NoSpeechError(RuntimeError):
    """素材里没有可用语音。"""


class CutAborted(RuntimeError):
    """删除比例超过阈值，需要人工确认。"""

    def __init__(self, message: str, ratio: float, threshold: float,
                 analysis: dict | None = None):
        super().__init__(message)
        self.ratio = ratio
        self.threshold = threshold
        self.analysis = analysis


def analyze(media: str, settings: Settings, style: str = "lecture",
            reindex: bool = False, asr_model: str = "base",
            asr_lang: str | None = None, min_silence: float | None = None,
            use_fillers: bool = True, use_repetition: bool = True,
            keep_ids: set[str] | None = None, captions: bool = True,
            log=print) -> pipeline.Analysis:
    return pipeline.analyze(
        media, home_dir=settings.library_home(), style=style,
        reindex=reindex, asr_model=asr_model, asr_lang=asr_lang,
        min_silence=min_silence, use_fillers=use_fillers,
        use_repetition=use_repetition, keep_ids=keep_ids,
        with_captions=captions, log=log,
    )


def analysis_dict(analysis: pipeline.Analysis) -> dict:
    return {
        "media": analysis.media_path,
        "duration": round(analysis.duration, 3),
        "speechSeconds": round(analysis.speech_seconds, 3),
        "removedSeconds": round(analysis.removed_seconds, 3),
        "cutRatio": round(analysis.cut_ratio, 4),
        "outDuration": round(analysis.out_duration, 3),
        "segments": [{"tIn": round(s.t_in, 3), "tOut": round(s.t_out, 3),
                      "text": s.text} for s in analysis.segments],
        "cuts": [{"id": c.id, "tIn": round(c.t_in, 3),
                  "tOut": round(c.t_out, 3), "duration": round(c.duration, 3),
                  "kind": c.kind, "reason": c.reason,
                  "confidence": c.confidence} for c in analysis.cuts],
        "keeps": [{"tIn": round(k.t_in, 3), "tOut": round(k.t_out, 3)}
                  for k in analysis.keeps],
        "plan": analysis.plan,
    }


def run(media: str, settings: Settings, style: str = "lecture",
        reindex: bool = False, asr_model: str = "base",
        asr_lang: str | None = None, min_silence: float | None = None,
        use_fillers: bool = True, use_repetition: bool = True,
        keep_ids: set[str] | None = None, captions: bool = True,
        max_remove: float = 0.4, force: bool = False,
        name: str | None = None, location: str | None = None,
        export: bool = True, log=print) -> dict:
    analysis = analyze(
        media, settings, style=style, reindex=reindex,
        asr_model=asr_model, asr_lang=asr_lang, min_silence=min_silence,
        use_fillers=use_fillers, use_repetition=use_repetition,
        keep_ids=keep_ids, captions=captions, log=log,
    )
    if not analysis.words:
        raise NoSpeechError("未识别到语音（素材可能没有旁白）")
    if analysis.cut_ratio > max_remove and not force:
        raise CutAborted(
            f"删除比例 {analysis.cut_ratio:.0%} 超过阈值 {max_remove:.0%}",
            analysis.cut_ratio, max_remove, analysis_dict(analysis))

    plan = Plan.from_dict(analysis.plan)
    plan.validate()
    project_name = name or (f"{Path(media).stem}-rough-"
                            f"{datetime.datetime.now():%H%M%S}")
    emit(log, f"构建工程 {project_name}（{len(plan.clips)} 片段）")
    with settings.adapter() as a:
        result = executor_build(a, plan, location=location or settings.location,
                                name=project_name, export=export)
    return {
        "analysis": analysis_dict(analysis),
        "build": _build_dict(result, plan.fps),
    }


__all__ = ["analyze", "analysis_dict", "run", "NoSpeechError", "CutAborted"]
