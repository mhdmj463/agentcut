"""P4-5 发布质量闭环：读取发布评测报告并检测阈值漂移。"""

from __future__ import annotations

import json
from pathlib import Path

from ..eval.quality import THRESHOLDS, THRESHOLDS_VERSION, thresholds_fingerprint
from .config import Settings

REPORT_NAME = "release-report.json"


def release_dir(settings: Settings) -> Path:
    return settings.library_home() / "eval" / "release"


def report_path(settings: Settings) -> Path:
    return release_dir(settings) / REPORT_NAME


def current_thresholds() -> dict:
    return {
        "version": THRESHOLDS_VERSION,
        "fingerprint": thresholds_fingerprint(),
        "values": THRESHOLDS,
    }


def release_status(settings: Settings) -> dict:
    path = report_path(settings)
    current = current_thresholds()
    base = {
        "status": "missing",
        "reportPath": str(path),
        "thresholds": current,
        "drift": False,
    }
    if not path.is_file():
        return base
    try:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return {**base, "status": "invalid", "error": str(exc)}
    if not isinstance(report, dict):
        return {**base, "status": "invalid", "error": "报告不是 JSON 对象"}
    frozen = report.get("thresholds") or {}
    drift = frozen.get("fingerprint") not in (None, current["fingerprint"])
    return {
        **base,
        "status": "ready",
        "report": report,
        "drift": drift,
        "frozenThresholds": {
            "version": frozen.get("version"),
            "fingerprint": frozen.get("fingerprint"),
        },
    }


__all__ = ["REPORT_NAME", "release_dir", "report_path", "current_thresholds",
           "release_status"]
