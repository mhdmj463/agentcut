"""AgentCut —— 用 Agent 编排剪辑，内核复用 Concat。"""

__version__ = "0.1.0"

from .adapter import Adapter, ConcatError, StdioAdapter
from .executor import BuildResult, build, verify
from .ir import Caption, Clip, Media, Plan, PlanError, Title, Track

__all__ = [
    "Adapter", "ConcatError", "StdioAdapter",
    "build", "verify", "BuildResult",
    "Plan", "PlanError", "Media", "Track", "Clip", "Title", "Caption",
    "__version__",
]
