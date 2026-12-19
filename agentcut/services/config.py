"""服务层公共配置。

CLI 与 HTTP 都从这里取同一份默认值，避免两套路径/二进制配置漂移。
环境变量仍优先，便于换机器与测试。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..adapter import StdioAdapter
from ..library import db as libdb

DEFAULT_CONCAT = os.environ.get("CONCAT_BIN", r"D:\Programs\Concat\concat.exe")
DEFAULT_LOCATION = os.environ.get("AGENTCUT_LOCATION",
                                  str(Path.home() / "agentcut-test"))
DEFAULT_QUALITY_MODE = os.environ.get("AGENTCUT_QUALITY_MODE", "strict")
DEFAULT_QUALITY_ALLOWLIST = tuple(
    item.strip() for item in
    os.environ.get("AGENTCUT_QUALITY_ALLOWLIST", "").split(",")
    if item.strip()
)


def _env_int(key: str, default: int = 0) -> int:
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


def _env_float(key: str) -> float | None:
    raw = os.environ.get(key)
    if raw in (None, ""):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass
class Settings:
    concat_bin: str = DEFAULT_CONCAT
    home: Path | None = None
    location: str = DEFAULT_LOCATION
    quality_mode: str = DEFAULT_QUALITY_MODE
    quality_allowlist: tuple[str, ...] = DEFAULT_QUALITY_ALLOWLIST
    max_self_check_issues: int = _env_int("AGENTCUT_MAX_CHECK_ISSUES", 0)
    max_render_issues: int = _env_int("AGENTCUT_MAX_RENDER_ISSUES", 0)
    max_violations: int = _env_int("AGENTCUT_MAX_VIOLATIONS", 0)
    max_elapsed_seconds: float | None = _env_float("AGENTCUT_MAX_ELAPSED")

    def adapter(self) -> StdioAdapter:
        return StdioAdapter(self.concat_bin)

    def library_home(self) -> Path:
        return libdb.home(self.home)

    def quality_policy(self):
        from ..eval.runtime import QualityPolicy
        return QualityPolicy(
            mode=self.quality_mode,
            allowlist=tuple(self.quality_allowlist or ()),
            max_self_check_issues=self.max_self_check_issues,
            max_render_issues=self.max_render_issues,
            max_violations=self.max_violations,
            max_elapsed_seconds=self.max_elapsed_seconds,
        )


def emit(log, message: str, progress: float | None = None) -> None:
    """统一日志出口：普通 print 忽略 progress，Job 会记录进度。"""
    if progress is not None:
        try:
            log(message, progress=progress)
            return
        except TypeError:
            pass
    log(message)
