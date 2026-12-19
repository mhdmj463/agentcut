"""检索指标：Recall@K / MRR / nDCG@K，以及 bootstrap 置信区间、Spearman。

不依赖 scipy，全部用 numpy 实现，避免为评测引入重依赖。
"""

from __future__ import annotations

import math

import numpy as np


def recall_at_k(ranked: list[int], relevant: set[int], k: int) -> float:
    if not relevant:
        return 0.0
    top = set(ranked[:k])
    return len(top & relevant) / len(relevant)


def mrr(ranked: list[int], relevant: set[int]) -> float:
    for i, sid in enumerate(ranked, 1):
        if sid in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: list[int], graded: dict[int, float], k: int) -> float:
    if not graded:
        return 0.0

    def gain(rel: float) -> float:
        return (2 ** rel) - 1

    dcg = 0.0
    for i, sid in enumerate(ranked[:k], 1):
        rel = graded.get(sid, 0.0)
        dcg += gain(rel) / math.log2(i + 1)
    ideal = sorted(graded.values(), reverse=True)[:k]
    idcg = sum(gain(r) / math.log2(i + 1) for i, r in enumerate(ideal, 1))
    return dcg / idcg if idcg > 0 else 0.0


def bootstrap_ci(values: list[float], n: int = 1000, alpha: float = 0.05,
                 seed: int = 42, fn=np.mean) -> tuple[float, float]:
    """对逐查询指标做 bootstrap，返回 (lo, hi)。样本 < 2 时退化为点估计。"""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size < 2:
        v = float(fn(arr)) if arr.size else 0.0
        return v, v
    rng = np.random.default_rng(seed)
    stats = np.empty(n, dtype=np.float64)
    for i in range(n):
        sample = rng.choice(arr, size=arr.size, replace=True)
        stats[i] = fn(sample)
    lo, hi = np.percentile(stats, [alpha / 2 * 100, (1 - alpha / 2) * 100])
    return float(lo), float(hi)


def _rankdata(values: list[float]) -> np.ndarray:
    a = np.asarray(values, dtype=np.float64)
    order = np.argsort(a)
    ranks = np.empty(a.size, dtype=np.float64)
    ranks[order] = np.arange(1, a.size + 1)
    # 处理并列：取平均名次
    i = 0
    while i < a.size:
        j = i + 1
        while j < a.size and a[order[j]] == a[order[i]]:
            j += 1
        if j - i > 1:
            avg = (i + 1 + j) / 2.0
            ranks[order[i:j]] = avg
        i = j
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    if len(x) != len(y) or len(x) < 2:
        return 0.0
    rx, ry = _rankdata(x), _rankdata(y)
    rx = rx - rx.mean()
    ry = ry - ry.mean()
    denom = float(np.linalg.norm(rx) * np.linalg.norm(ry))
    return float(np.dot(rx, ry) / denom) if denom else 0.0
