"""参考视频模仿计划（P2.6 E13-3）。

入口：
    from agentcut.imitation import build_imitation, ImitationPlan

拆解结果见 `agentcut.reference`，本包只消费 `ReferenceProfile`：
    profile → 节拍骨架 → 脚本/检索占位 → 3 方案 → IR v2 骨架 + 报告
"""

from __future__ import annotations

from .model import (
    BeatPlan, ImitationError, ImitationPlan, ImitationReport, KeepChange,
    MediaNeed, ScriptBrief, Skeleton, Target, Variant, VariantEstimate,
)
from .auto import (
    MAX_AUTO_DURATION, attach_captions, caption_style, default_duration,
)
from .check import estimate_caption_ratio, repair, run_checks
from .mapping import MappingResult, map_variant
from .plan import build_imitation, build_report

__all__ = [
    "build_imitation", "build_report", "map_variant", "MappingResult",
    "ImitationPlan", "ImitationError", "ImitationReport", "Target",
    "ScriptBrief", "MediaNeed", "BeatPlan", "Skeleton", "VariantEstimate",
    "KeepChange", "Variant",
    "MAX_AUTO_DURATION", "default_duration", "caption_style",
    "attach_captions", "run_checks", "repair", "estimate_caption_ratio",
]
