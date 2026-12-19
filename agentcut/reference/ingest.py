"""参考视频接入：本地文件优先，URL 暂不支持。

v1 只处理本地文件：校验路径与扩展名，再用现有 probe（Concat 优先、cv2 回退）
读取时长/分辨率/帧率/音轨。不做转码复制，避免无谓磁盘占用。
"""

from __future__ import annotations

from pathlib import Path

from ..library.probe import ProbeResult, probe
from .model import ReferenceProfileError, Source

SUPPORTED_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
MAX_DURATION = 60 * 30  # 30 分钟，超过视为选错文件


def ingest_local(path: str, concat_bin: str | None = None,
                 language: str | None = None) -> tuple[Source, ProbeResult]:
    """校验并探测本地参考视频，返回 Source 与原始 probe 结果。"""
    if path.startswith(("http://", "https://")):
        raise ReferenceProfileError(
            "URL 参考视频暂未支持：请先下载到本地，再传入文件路径")
    file = Path(path).expanduser()
    if not file.is_file():
        raise ReferenceProfileError(f"参考视频不存在：{file}")
    if file.suffix.lower() not in SUPPORTED_EXTS:
        raise ReferenceProfileError(
            f"不支持的视频格式 {file.suffix!r}；支持 {sorted(SUPPORTED_EXTS)}")

    info = probe(str(file), concat_bin)
    if not info.duration or info.duration <= 0:
        raise ReferenceProfileError(f"无法读取视频时长：{file}")
    if info.duration > MAX_DURATION:
        raise ReferenceProfileError(
            f"参考视频过长（{info.duration:.0f}s），上限 {MAX_DURATION}s")

    source = Source(
        kind="local",
        path=str(file.resolve()),
        duration=float(info.duration),
        fps=_as_float(info.fps),
        width=info.width,
        height=info.height,
        language=language,
        has_audio=bool(info.has_audio),
    )
    return source, info


def _as_float(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


__all__ = ["SUPPORTED_EXTS", "MAX_DURATION", "ingest_local"]
