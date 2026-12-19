"""多路检索：关键词 / 文本语义 / 视觉 / 融合。

单路模式返回原始相似度；融合模式用 RRF（Reciprocal Rank Fusion）合并，
避免不同模型的分数尺度不一致。每个结果保留各路原始分数，供 UI 解释。

降级原则：
  · 视觉模型或索引缺失 → 跳过视觉路，不报错；
  · 文本模型缺失 → 文本路退化为关键词；
  · 所有路都为空 → 返回空列表。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import embed, search, visual

MODES = ("auto", "keyword", "text", "visual", "fusion")
RRF_K = 60
# 视觉路在示例集上噪声较大，默认只做「轻量加分」，避免稀释文本召回。
# 等 P2 评测证明视觉更强后再调高。
FUSION_WEIGHTS = {"keyword": 0.8, "text": 1.0, "visual": 0.1}


@dataclass
class Retrieval:
    mode: str
    hits: list[search.ShotHit]
    routes: dict[str, int] = field(default_factory=dict)
    degraded: list[str] = field(default_factory=list)


def _rrf(route_hits: dict[str, list[search.ShotHit]], n: int,
         k: int = RRF_K,
         weights: dict[str, float] | None = None) -> list[search.ShotHit]:
    weights = weights or FUSION_WEIGHTS
    acc: dict[int, list] = {}
    for route, hits in route_hits.items():
        w = float(weights.get(route, 1.0))
        for rank, h in enumerate(hits, 1):
            item = acc.setdefault(h.shot_id, [h, 0.0, {}])
            item[1] += w / (k + rank)
            item[2][route] = round(float(h.score), 4)
    ordered = sorted(acc.values(), key=lambda x: x[1], reverse=True)[:n]
    out: list[search.ShotHit] = []
    for hit, score, scores in ordered:
        hit.score = score
        hit.scores = scores
        out.append(hit)
    return out


def _visual_index_ready(home_dir: Path | None) -> bool:
    try:
        return visual.stats(home_dir)["shots"] > 0
    except Exception:
        return False


def retrieve(query: str, home_dir: Path | None = None, n: int = 10,
             mode: str = "auto",
             filters: search.Filters | None = None) -> Retrieval:
    query = (query or "").strip()
    if mode not in MODES:
        raise ValueError(f"未知检索模式 {mode!r}，可选 {MODES}")

    if mode == "auto":
        mode = "fusion" if _visual_index_ready(home_dir) else "text"

    if mode == "keyword":
        hits = search.keyword_search(query, home_dir, n, filters)
        for h in hits:
            h.scores = {"keyword": 1.0}
        return Retrieval("keyword", hits, {"keyword": len(hits)})

    if mode == "text":
        if not query:
            hits = search.keyword_search("", home_dir, n, filters)
            return Retrieval("keyword", hits, {"keyword": len(hits)},
                             ["空查询，退回关键词"])
        qv = embed.embed_one(query)
        if qv is None:
            hits = search.keyword_search(query, home_dir, n, filters)
            return Retrieval("keyword", hits, {"keyword": len(hits)},
                             ["文本模型不可用，退回关键词"])
        hits = search.embedding_search(qv, home_dir, n, filters)
        for h in hits:
            h.scores = {"text": round(float(h.score), 4)}
        return Retrieval("text", hits, {"text": len(hits)})

    if mode == "visual":
        if not query:
            return Retrieval("visual", [], {}, ["空查询"])
        qv = visual.embed_query(query)
        if qv is None:
            return Retrieval("visual", [], {},
                             ["视觉模型不可用或未加载"])
        hits = visual.search(qv, home_dir, n, filters=filters)
        for h in hits:
            h.scores = {"visual": round(float(h.score), 4)}
        degraded = [] if hits else ["视觉索引为空，请先运行 visual 命令"]
        return Retrieval("visual", hits, {"visual": len(hits)}, degraded)

    # fusion：文本/关键词为主，视觉做「重排加分」。
    # 当前评测里视觉路噪声较大，若让视觉独有结果直接挤进前 N，
    # 会稀释文本召回；因此视觉只给已有候选加分，不足 N 时才补位。
    base: dict[str, list[search.ShotHit]] = {}
    visual_hits: list[search.ShotHit] = []
    degraded: list[str] = []

    kw = search.keyword_search(query, home_dir, n * 3, filters)
    if kw:
        base["keyword"] = kw

    if query:
        qv = embed.embed_one(query)
        if qv is not None:
            th = search.embedding_search(qv, home_dir, n * 3, filters)
            if th:
                base["text"] = th
        else:
            degraded.append("文本模型不可用，融合缺文本路")

        if _visual_index_ready(home_dir):
            vv = visual.embed_query(query)
            if vv is not None:
                visual_hits = visual.search(vv, home_dir, n * 3,
                                            filters=filters)
            else:
                degraded.append("视觉模型不可用，融合缺视觉路")
        else:
            degraded.append("视觉索引为空，融合仅用文本路")
    else:
        degraded.append("空查询，融合仅用关键词")

    if not base:
        hits = visual_hits[:n]
        for h in hits:
            h.scores = {"visual": round(float(h.score), 4)}
        return Retrieval("fusion", hits, {"visual": len(visual_hits)}, degraded)

    # 只在文本/关键词的前 N 名内做视觉重排：保证不把文本已召回的相关镜头
    # 挤出窗口，视觉只负责把更贴合画面的候选提前。
    hits = _rrf(base, n * 3, weights={"keyword": 0.8, "text": 1.0})[:n]
    visual_rank = {h.shot_id: i for i, h in enumerate(visual_hits, 1)}
    w_visual = FUSION_WEIGHTS["visual"]
    for h in hits:
        rank = visual_rank.get(h.shot_id)
        if rank is not None:
            h.score += w_visual / (RRF_K + rank)
            h.scores["visual"] = round(float(visual_hits[rank - 1].score), 4)
    hits.sort(key=lambda h: h.score, reverse=True)

    # 文本路不足 N 条时，用视觉独有结果补位
    if len(hits) < n:
        seen = {h.shot_id for h in hits}
        for rank, h in enumerate(visual_hits, 1):
            if len(hits) >= n:
                break
            if h.shot_id in seen:
                continue
            h.score = w_visual / (RRF_K + rank)
            h.scores = {"visual": round(float(visual_hits[rank - 1].score), 4)}
            hits.append(h)
            seen.add(h.shot_id)

    counts = {k: len(v) for k, v in base.items()}
    if visual_hits:
        counts["visual"] = len(visual_hits)
    return Retrieval("fusion", hits[:n], counts, degraded)
