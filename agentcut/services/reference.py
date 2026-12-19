"""参考视频服务：CLI 与 HTTP 共用的薄封装。"""

from __future__ import annotations

from ..reference import analyze_reference
from .config import Settings


def analyze(settings: Settings, file: str, *, use_asr: bool = True,
            asr_model: str = "base", language: str | None = None,
            log=print) -> dict:
    """拆解参考视频并返回可直接 JSON 序列化的 profile。"""
    profile = analyze_reference(
        file, use_asr=use_asr, asr_model=asr_model, language=language,
        concat_bin=settings.concat_bin, log=log,
    )
    return profile.to_dict()
