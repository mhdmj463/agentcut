"""模仿质量与零基础全自动评测（E13-6 §8.2–8.3）。

模仿质量：
  · structureAlignment  节拍角色 LCS 与时长比例 DTW 的均值（0–1）；
  · gapRate             映射缺口占槽位比例；
  · likeness            人工「像不像」1–5 均值；
  · wouldPublish        是否愿意发布（单例布尔 / 批量比例）。

全自动：
  · completed           是否一键完成（报告 ok 或 checks.ok + 无渲染问题）；
  · firstOutputSeconds  首次出片耗时（auto 报告 timing）；
  · manualEdits         成片后人工修改次数；
  · crashRecovery       中断后是否恢复（人工/清单提供）；
  · violationRate       是否复制参考画面/音频/台词（0/1，逐例）。

所有函数只吃 JSON dict，便于批量 suite 聚合与复现。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def evaluate_imitation(profile: dict[str, Any], plan: dict[str, Any], *,
                       mapping: dict[str, Any] | None = None,
                       human: dict | list | None = None,
                       variant: str | None = None) -> dict[str, Any]:
    """对比参考结构、模仿方案与映射报告。"""
    src_roles, src_durations = _beats(profile)
    chosen = _select_variant(plan, variant)
    var_roles, var_durations = _beats_from_variant(chosen)

    role_lcs = lcs_ratio(src_roles, var_roles)
    duration_sim = dtw_similarity(src_durations, var_durations)
    structure = _blend(role_lcs, duration_sim)

    gap_rate, gap_detail = _gap_rate(mapping)
    likeness = _human_number(human, "likeness")
    publish = _human_bool(human, "wouldPublish")

    return {
        "version": "1.0",
        "kind": "imitation_eval",
        "variant": (chosen or {}).get("id"),
        "metrics": {
            "structureAlignment": _round(structure),
            "roleLcs": _round(role_lcs),
            "durationSimilarity": _round(duration_sim),
            "gapRate": _round(gap_rate),
            "likeness": _round(likeness),
            "wouldPublish": publish,
        },
        "detail": {
            "sourceBeats": len(src_roles),
            "variantBeats": len(var_roles),
            "sourceRoles": src_roles,
            "variantRoles": var_roles,
            "gaps": gap_detail,
        },
    }


def evaluate_auto(report: dict[str, Any], *,
                  profile: dict[str, Any] | None = None,
                  ir: dict[str, Any] | None = None,
                  human: dict | list | None = None) -> dict[str, Any]:
    """评测一份 `auto_delivery_report`（或同结构 dict）。"""
    completed = _completed(report)
    timing = report.get("timing") or {}
    first_output = timing.get("elapsedSeconds")
    if first_output is None:
        first_output = report.get("elapsedSeconds")
    manual = _human_number(human, "manualEdits")
    if manual is None:
        manual = report.get("manualEdits")
    recovery = _human_bool(human, "crashRecovery")
    if recovery is None:
        recovery = report.get("crashRecovery")

    violations = list(report.get("violations") or [])
    violations.extend(_content_violations(profile, ir))
    unique = _unique_violations(violations)

    return {
        "version": "1.0",
        "kind": "auto_eval",
        "metrics": {
            "completed": bool(completed),
            "completionRate": 1.0 if completed else 0.0,
            "firstOutputSeconds": _round(first_output),
            "manualEdits": _round(manual),
            "crashRecovery": recovery,
            "violationRate": 1.0 if unique else 0.0,
            "violationCount": len(unique),
        },
        "detail": {
            "checksOk": bool((report.get("checks") or {}).get("ok")),
            "deliveryMode": report.get("deliveryMode"),
            "renderIssues": len((report.get("render") or {}).get("issues")
                                or []),
            "violations": unique,
        },
    }


# ---------------------------------------------------------------------------
# 结构指标
# ---------------------------------------------------------------------------

def lcs_ratio(a: list[str], b: list[str]) -> float | None:
    """角色序列的最长公共子序列占较长序列的比例。"""
    if not a or not b:
        return None
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[n][m] / max(n, m)


def dtw_similarity(a: list[float], b: list[float]) -> float | None:
    """时长比例序列的 DTW 距离转相似度（0–1）。"""
    if not a or not b:
        return None
    pa, pb = _proportions(a), _proportions(b)
    n, m = len(pa), len(pb)
    inf = float("inf")
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = abs(pa[i - 1] - pb[j - 1])
            dp[i][j] = cost + min(dp[i - 1][j], dp[i][j - 1],
                                  dp[i - 1][j - 1])
    distance = dp[n][m] / max(n, m)
    return max(0.0, 1.0 - distance)


def _proportions(values: list[float]) -> list[float]:
    total = sum(max(0.0, float(v)) for v in values)
    if total <= 0:
        return [1.0 / len(values)] * len(values) if values else []
    return [max(0.0, float(v)) / total for v in values]


def _beats(profile: dict) -> tuple[list[str], list[float]]:
    beats = ((profile.get("structure") or {}).get("beats") or [])
    roles = [str(b.get("role") or "") for b in beats]
    durations = [max(0.0, float(b.get("end", 0)) - float(b.get("start", 0)))
                 for b in beats]
    return roles, durations


def _beats_from_variant(variant: dict | None) -> tuple[list[str], list[float]]:
    beats = ((variant or {}).get("beats") or [])
    roles = [str(b.get("role") or "") for b in beats]
    durations = [max(0.0, float(b.get("end", 0)) - float(b.get("start", 0)))
                 for b in beats]
    return roles, durations


def _select_variant(plan: dict, variant: str | None) -> dict | None:
    variants = plan.get("variants") or []
    if not variants:
        return None
    if variant:
        return next((v for v in variants if v.get("id") == variant),
                    variants[0])
    recommended = next((
        d.get("value") for d in (plan.get("report") or {}).get("decisions")
        or [] if d.get("decision") == "recommendedVariant"), None)
    return next((v for v in variants if v.get("id") == recommended),
                variants[0])


def _blend(a: float | None, b: float | None) -> float | None:
    if a is None:
        return b
    if b is None:
        return a
    return 0.5 * a + 0.5 * b


# ---------------------------------------------------------------------------
# 缺口、人工与违规
# ---------------------------------------------------------------------------

def _gap_rate(mapping: dict | None) -> tuple[float | None, dict]:
    if not mapping:
        return None, {}
    stats = mapping.get("stats") or {}
    slots = int(stats.get("slots") or 0)
    gaps = stats.get("gaps")
    if gaps is None:
        gaps = len(mapping.get("gaps") or [])
    gaps = int(gaps)
    rate = (gaps / slots) if slots else None
    return rate, {"slots": slots, "gaps": gaps}


def _human_number(human: dict | list | None, key: str) -> float | None:
    values = _human_values(human, key)
    values = [float(v) for v in values if isinstance(v, (int, float))]
    if not values:
        return None
    return sum(values) / len(values)


def _human_bool(human: dict | list | None, key: str) -> bool | None:
    values = [v for v in _human_values(human, key) if isinstance(v, bool)]
    if not values:
        return None
    return sum(1 for v in values if v) > len(values) / 2


def _human_values(human: dict | list | None, key: str) -> list:
    if isinstance(human, list):
        return [h.get(key) for h in human if isinstance(h, dict)]
    if isinstance(human, dict):
        return [human.get(key)]
    return []


def _completed(report: dict) -> bool:
    if report.get("deliveryMode") == "review":
        return False
    if "ok" in report:
        return bool(report.get("ok"))
    checks = report.get("checks") or {}
    render = report.get("render") or {}
    return bool(checks.get("ok")) and not list(render.get("issues") or [])


def _content_violations(profile: dict | None,
                        ir: dict | None) -> list[dict]:
    """IR 里出现参考源文件、参考音频或参考原句，视为违规。"""
    if not ir:
        return []
    out: list[dict] = []
    ref_path = _resolve((profile or {}).get("source", {}).get("path"))
    for media in ir.get("media") or []:
        path = _resolve(media.get("path"))
        if ref_path and path == ref_path:
            out.append({"kind": "reference_media",
                        "path": media.get("path")})
    ref_texts = {_norm(b.get("text")) for b in
                 ((profile or {}).get("structure") or {}).get("beats") or []
                 if b.get("text")}
    for cap in ir.get("captions") or []:
        text = _norm(cap.get("text"))
        if text and len(text) >= 4 and text in ref_texts:
            out.append({"kind": "reference_line", "text": cap.get("text")})
    return out


def _unique_violations(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for item in items:
        key = (item.get("kind"), item.get("path") or item.get("text"))
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(item))
    return out


def _resolve(path) -> str | None:
    if not path:
        return None
    try:
        return str(Path(path).expanduser().resolve()).lower()
    except OSError:
        return str(path).lower()


def _norm(text) -> str:
    text = str(text or "")
    return "".join(ch for ch in text if ch.isalnum())


def _round(value: float | None) -> float | None:
    return None if value is None else round(float(value), 4)


__all__ = [
    "evaluate_imitation", "evaluate_auto", "lcs_ratio", "dtw_similarity",
]
