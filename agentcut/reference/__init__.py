"""参考视频拆解与模仿（P2.6）。

入口：
    from agentcut.reference import analyze_reference, ReferenceProfile

分析流水线见 `analyze.py`，数据模型见 `model.py`。
"""

from __future__ import annotations

from .analyze import analyze_reference
from .ingest import ingest_local
from .model import (
    Audio, Beat, Pacing, ReferenceProfile, ReferenceProfileError, Script,
    Source, Structure, StyleEmbedding, Visual,
)

__all__ = [
    "analyze_reference", "ingest_local", "ReferenceProfile",
    "ReferenceProfileError", "Source", "Beat", "Structure", "Pacing",
    "Visual", "Audio", "Script", "StyleEmbedding",
]
