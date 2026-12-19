"""E13-7 运行时质量门：不达标不进入默认极简模式。

E13-6 的离线 suite 评价参考/模仿质量，需要真值与人工评分；一键出片时
拿不到这些输入。所以运行时门只判定「本次交付是否可直接用」：

  · 自检问题数（黑帧/静音/字幕溢出等）；
  · 渲染校验问题数；
  · 违规数（复用参考画面/音频/台词）；
  · 首次出片耗时（可选上限，默认只记录）。

三种模式：
  · strict  不达标 → deliveryMode=review，调用方应返回失败退出码；
  · warn    不达标 → deliveryMode=review，但调用方返回成功并提示；
  · off     不判定，始终 minimal。

白名单按项目名/交付目录名匹配，命中则跳过判定（仍记录 skipped 原因）。
离线 suite（`eval suite`）仍负责拆解/模仿指标与阈值冻结。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

MODES = ("off", "warn", "strict")
DEFAULT_MODE = "strict"


@dataclass
class QualityPolicy:
    mode: str = DEFAULT_MODE
    allowlist: tuple[str, ...] = ()
    max_self_check_issues: int = 0
    max_render_issues: int = 0
    max_violations: int = 0
    max_elapsed_seconds: float | None = None

    @classmethod
    def from_env(cls) -> "QualityPolicy":
        mode = os.environ.get("AGENTCUT_QUALITY_MODE", DEFAULT_MODE)
        allow = _split(os.environ.get("AGENTCUT_QUALITY_ALLOWLIST", ""))
        return cls(
            mode=mode,
            allowlist=tuple(allow),
            max_self_check_issues=_env_int("AGENTCUT_MAX_CHECK_ISSUES", 0),
            max_render_issues=_env_int("AGENTCUT_MAX_RENDER_ISSUES", 0),
            max_violations=_env_int("AGENTCUT_MAX_VIOLATIONS", 0),
            max_elapsed_seconds=_env_float("AGENTCUT_MAX_ELAPSED"),
        )

    def normalized(self) -> "QualityPolicy":
        return QualityPolicy(
            mode=self.mode if self.mode in MODES else DEFAULT_MODE,
            allowlist=tuple(str(x).strip() for x in self.allowlist
                            if str(x).strip()),
            max_self_check_issues=max(0, int(self.max_self_check_issues)),
            max_render_issues=max(0, int(self.max_render_issues)),
            max_violations=max(0, int(self.max_violations)),
            max_elapsed_seconds=(None if self.max_elapsed_seconds is None
                                 else max(0.0, float(
                                     self.max_elapsed_seconds))),
        )


def evaluate_runtime(*, self_check_issues: int, render_issues: int,
                     violations: int, elapsed_seconds: float,
                     project: str = "",
                     policy: QualityPolicy | None = None) -> dict[str, Any]:
    """判定本次交付能否直接作为极简模式成片。"""
    policy = (policy or QualityPolicy()).normalized()
    metrics = {
        "selfCheckIssues": int(self_check_issues),
        "renderIssues": int(render_issues),
        "violations": int(violations),
        "elapsedSeconds": round(float(elapsed_seconds), 3),
    }

    if policy.mode == "off":
        return _report(True, policy, "off", minimal=True,
                       reasons=[], skipped=[], metrics=metrics,
                       skipped_reason="质量门已关闭")

    if project and _match_allowlist(project, policy.allowlist):
        return _report(True, policy, "allowlist", minimal=True,
                       reasons=[], skipped=[project], metrics=metrics,
                       skipped_reason=f"项目 {project} 在白名单内")

    reasons: list[dict] = []
    if metrics["selfCheckIssues"] > policy.max_self_check_issues:
        reasons.append({
            "kind": "self_check",
            "value": metrics["selfCheckIssues"],
            "target": policy.max_self_check_issues,
            "message": f"自检问题 {metrics['selfCheckIssues']} 项，"
                       f"上限 {policy.max_self_check_issues}",
        })
    if metrics["renderIssues"] > policy.max_render_issues:
        reasons.append({
            "kind": "render",
            "value": metrics["renderIssues"],
            "target": policy.max_render_issues,
            "message": f"渲染校验问题 {metrics['renderIssues']} 项，"
                       f"上限 {policy.max_render_issues}",
        })
    if metrics["violations"] > policy.max_violations:
        reasons.append({
            "kind": "violations",
            "value": metrics["violations"],
            "target": policy.max_violations,
            "message": f"违规 {metrics['violations']} 项，"
                       f"上限 {policy.max_violations}",
        })
    if (policy.max_elapsed_seconds is not None
            and metrics["elapsedSeconds"] > policy.max_elapsed_seconds):
        reasons.append({
            "kind": "elapsed",
            "value": metrics["elapsedSeconds"],
            "target": policy.max_elapsed_seconds,
            "message": f"首次出片 {metrics['elapsedSeconds']}s，"
                       f"上限 {policy.max_elapsed_seconds}s",
        })

    return _report(not reasons, policy, policy.mode,
                   minimal=not reasons, reasons=reasons, skipped=[],
                   metrics=metrics)


def _report(ok: bool, policy: QualityPolicy, mode: str, *, minimal: bool,
            reasons: list[dict], skipped: list[str], metrics: dict,
            skipped_reason: str = "") -> dict[str, Any]:
    return {
        "version": "1.0",
        "kind": "runtime_quality_gate",
        "ok": bool(ok),
        "mode": mode,
        "deliveryMode": "minimal" if minimal else "review",
        "policy": {
            "mode": policy.mode,
            "allowlist": list(policy.allowlist),
            "maxSelfCheckIssues": policy.max_self_check_issues,
            "maxRenderIssues": policy.max_render_issues,
            "maxViolations": policy.max_violations,
            "maxElapsedSeconds": policy.max_elapsed_seconds,
        },
        "metrics": metrics,
        "reasons": list(reasons),
        "reasonsText": [r["message"] for r in reasons],
        "skipped": skipped,
        "skippedReason": skipped_reason,
    }


def _match_allowlist(project: str, allowlist: tuple[str, ...]) -> bool:
    name = str(project).strip().lower()
    return any(name == str(item).strip().lower() for item in allowlist)


def _split(raw: str) -> list[str]:
    return [part.strip() for part in str(raw or "").split(",")
            if part.strip()]


def _env_int(key: str, default: int) -> int:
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


__all__ = ["MODES", "DEFAULT_MODE", "QualityPolicy", "evaluate_runtime"]
