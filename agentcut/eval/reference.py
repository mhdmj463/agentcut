"""参考片拆解准确性评测（E13-6 §8.1）。

输入：
  · `ReferenceProfile` JSON（E13-2 产出）；
  · 人工真值 JSON：

    {
      "version": "1.0",
      "kind": "reference_truth",
      "beats": [{"start": 0.0, "end": 3.0, "role": "hook"}, ...],
      "shotLengths": [2.0, 1.5, ...],
      "shotSizeDistribution": {"中景": 0.4, "近景": 0.3},
      "styleVector": [0.01, ...]
    }

指标：
  · roleRecall         节拍按时间 IoU 匹配后的角色召回；
  · pacingDistance     镜头长度分布的 JS 距离（0 最好）；
  · shotSizeL1         景别分布 L1 距离（0 最好）；
  · styleCosine        风格向量余弦（真值/预测缺失时为 None）；
  · lowConfidenceRatio confidence < 0.5 的字段占比。

所有指标都是 0–1 或距离值，阈值由 `quality.py` 的质量门判断。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

PACE_BIN = 0.5          # 镜头长度直方图分辨率（秒）
MIN_IOU = 0.05          # 低于该重叠视为未匹配


def evaluate_reference(profile: dict[str, Any],
                       truth: dict[str, Any]) -> dict[str, Any]:
    """对比预测 profile 与人工真值，返回指标与逐节拍匹配明细。"""
    pred_beats = ((profile.get("structure") or {}).get("beats") or [])
    true_beats = truth.get("beats") or []
    matches = _match_beats(pred_beats, true_beats)
    correct = sum(1 for m in matches if m["roleMatch"])
    role_recall = (correct / len(true_beats)) if true_beats else None

    pred_pacing = ((profile.get("pacing") or {}).get("shotLengths") or [])
    true_pacing = truth.get("shotLengths") or []
    pacing = js_distance(pred_pacing, true_pacing)

    pred_sizes = ((profile.get("visual") or {})
                  .get("shotSizeDistribution") or {})
    true_sizes = truth.get("shotSizeDistribution") or {}
    size_l1 = distribution_l1(pred_sizes, true_sizes)

    style = style_cosine(_style_ref(profile), truth.get("styleVector"))
    low = low_confidence_ratio(profile.get("confidence") or {})

    return {
        "version": "1.0",
        "kind": "reference_eval",
        "metrics": {
            "roleRecall": _round(role_recall),
            "pacingDistance": _round(pacing),
            "shotSizeL1": _round(size_l1),
            "styleCosine": _round(style),
            "lowConfidenceRatio": _round(low),
        },
        "detail": {
            "predictedBeats": len(pred_beats),
            "truthBeats": len(true_beats),
            "matchedBeats": len(matches),
            "roleMatches": correct,
            "beats": matches,
        },
    }


def _match_beats(pred: list[dict], truth: list[dict]) -> list[dict]:
    """每条真值节拍匹配 IoU 最大的预测节拍（一对一）。"""
    used: set[int] = set()
    out = []
    for t in truth:
        best = None
        best_iou = 0.0
        for i, p in enumerate(pred):
            if i in used:
                continue
            iou = _iou(t, p)
            if iou > best_iou:
                best, best_iou = i, iou
        if best is None or best_iou < MIN_IOU:
            out.append({
                "truth": _beat_row(t), "predicted": None,
                "iou": 0.0, "roleMatch": False,
            })
            continue
        used.add(best)
        p = pred[best]
        out.append({
            "truth": _beat_row(t), "predicted": _beat_row(p),
            "iou": round(best_iou, 4),
            "roleMatch": str(t.get("role")) == str(p.get("role")),
        })
    return out


def _beat_row(beat: dict) -> dict:
    return {"start": beat.get("start"), "end": beat.get("end"),
            "role": beat.get("role")}


def _iou(a: dict, b: dict) -> float:
    a0, a1 = float(a.get("start", 0.0)), float(a.get("end", 0.0))
    b0, b1 = float(b.get("start", 0.0)), float(b.get("end", 0.0))
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return inter / union if union > 0 else 0.0


def js_distance(pred: list[float], truth: list[float]) -> float | None:
    """镜头长度分布的 Jensen–Shannon 距离（取平方根）。"""
    if not pred or not truth:
        return None
    top = max(max(pred), max(truth))
    edges = np.arange(0.0, top + PACE_BIN, PACE_BIN)
    if len(edges) < 2:
        return 0.0
    p, _ = np.histogram(np.asarray(pred, dtype=np.float64), bins=edges)
    q, _ = np.histogram(np.asarray(truth, dtype=np.float64), bins=edges)
    p = p.astype(np.float64) / max(p.sum(), 1)
    q = q.astype(np.float64) / max(q.sum(), 1)
    m = (p + q) / 2.0
    js = 0.5 * _kl(p, m) + 0.5 * _kl(q, m)
    return float(math.sqrt(max(0.0, js)))


def _kl(p: np.ndarray, q: np.ndarray) -> float:
    mask = p > 0
    return float(np.sum(p[mask] * np.log2(p[mask] / np.maximum(q[mask], 1e-12))))


def distribution_l1(pred: dict, truth: dict) -> float | None:
    """两个分布键的并集上求 L1 距离（0–2，通常 0–1）。"""
    if not pred or not truth:
        return None
    keys = set(pred) | set(truth)
    return float(sum(abs(float(pred.get(k, 0.0)) - float(truth.get(k, 0.0)))
                     for k in keys))


def style_cosine(pred: list[float] | None,
                 truth: list[float] | None) -> float | None:
    if not pred or not truth or len(pred) != len(truth):
        return None
    a = np.asarray(pred, dtype=np.float64)
    b = np.asarray(truth, dtype=np.float64)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return None
    return float(np.dot(a, b) / denom)


def low_confidence_ratio(confidence: dict) -> float | None:
    values = [float(v) for v in confidence.values()
              if isinstance(v, (int, float))]
    if not values:
        return None
    return sum(1 for v in values if v < 0.5) / len(values)


def _style_ref(profile: dict) -> list[float] | None:
    emb = profile.get("styleEmbedding") or {}
    ref = emb.get("ref")
    return ref if isinstance(ref, list) else None


def _round(value: float | None) -> float | None:
    return None if value is None else round(float(value), 4)


__all__ = [
    "PACE_BIN", "MIN_IOU", "evaluate_reference", "js_distance",
    "distribution_l1", "style_cosine", "low_confidence_ratio",
]
