"""E4-3 约束重排打分器。

语义相关 ≠ 剪辑可用。召回之后，按下列约束逐项打分并加权：
  语义 / 时长适配 / 景别 / 画质 / 多样性 / 画幅 / 授权。

每条得分都保留在结果里（parts），方便解释「为什么选它」，
权重可整体替换（weights），便于不同风格的工程调参。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .library import cards, search

# 各约束权重，和为 1。调参只改这里，不动打分函数。
DEFAULT_WEIGHTS = {
    "semantic": 0.30,
    "visual": 0.10,
    "duration": 0.20,
    "shotSize": 0.15,
    "quality": 0.10,
    "diversity": 0.10,
    "aspect": 0.03,
    "license": 0.02,
}

SHOT_ORDER = {"特写": 0, "近景": 1, "中景": 2, "全景": 3}
PART_LABELS = {
    "semantic": "语义", "visual": "视觉", "duration": "时长", "shotSize": "景别",
    "quality": "画质", "diversity": "多样", "aspect": "画幅", "license": "授权",
}


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def duration_fit(shot_dur: float, want: float) -> float:
    """镜头够长可裁剪 → 1；略短 → 打折；远短于需求 → 几乎不可用。"""
    if want <= 0:
        return 1.0
    r = shot_dur / want
    if r >= 1.0:
        return 1.0
    if r >= 0.6:
        return 0.75
    if r >= 0.35:
        return 0.5
    return 0.15


def shot_size_fit(prefer: str, actual: str) -> float:
    if not prefer or not actual or prefer not in SHOT_ORDER or actual not in SHOT_ORDER:
        return 0.5
    d = abs(SHOT_ORDER[prefer] - SHOT_ORDER[actual])
    return {0: 1.0, 1: 0.6}.get(d, 0.2)


def aspect_fit(project_w: int, project_h: int, w: int | None,
               h: int | None) -> float:
    if not w or not h:
        return 0.5
    pr = project_w / project_h
    sr = w / h
    if abs(pr - sr) <= 0.06:
        return 1.0
    return 0.6 if (pr >= 1) == (sr >= 1) else 0.2


def license_score(license: str | None) -> float | None:
    """返回 None 表示不可用（硬过滤）。"""
    return {
        "forbidden": None, "none": None,
        "unknown": 0.5, "owned": 1.0, "cc": 1.0, "licensed": 1.0,
    }.get((license or "unknown").lower(), 0.5)


@dataclass
class RankedShot:
    hit: search.ShotHit
    total: float
    parts: dict[str, float]
    meta: dict = field(default_factory=dict)

    @property
    def reason(self) -> str:
        return " ".join(f"{PART_LABELS.get(k, k)}{v:.2f}"
                        for k, v in self.parts.items())

    def to_dict(self) -> dict:
        return {
            "shotId": self.hit.shot_id,
            "mediaId": self.hit.media_id,
            "path": self.hit.path,
            "basename": self.hit.basename,
            "tIn": round(self.hit.t_in, 3),
            "tOut": round(self.hit.t_out, 3),
            "duration": round(self.hit.duration, 3),
            "keyframe": self.hit.keyframe,
            "transcript": self.hit.transcript,
            "shotSize": self.meta.get("shot_size"),
            "total": round(self.total, 3),
            "parts": {k: round(v, 3) for k, v in self.parts.items()},
            "reason": self.reason,
        }


def score_candidate(hit: search.ShotHit, meta: dict, q: dict,
                    project: dict, weights: dict | None = None,
                    used_shots: set[int] | None = None,
                    used_media: set[int] | None = None) -> RankedShot | None:
    weights = weights or DEFAULT_WEIGHTS
    used_shots = used_shots or set()
    used_media = used_media or set()
    lic = license_score(meta.get("license"))
    if lic is None:
        return None
    scores = hit.scores or {}
    parts = {
        # 文本路优先用 BGE 分数；纯关键词召回没有文本分时沿用旧行为
        "semantic": _clamp(scores.get("text", hit.score)),
        "visual": _clamp(scores.get("visual", 0.0)),
        "duration": duration_fit(hit.duration, float(q.get("duration", 3))),
        "shotSize": shot_size_fit(q.get("shotSize", ""), meta.get("shot_size")),
        "quality": _clamp(meta.get("quality") if meta.get("quality") is not None else 0.5),
        # 只惩罚「同一个镜头」重复使用；同一素材的不同镜头不算重复，
        # 否则单条长素材的工程会被迫切到无关素材上。
        "diversity": 0.0 if hit.shot_id in used_shots else 1.0,
        "aspect": aspect_fit(int(project.get("width", 1920)),
                             int(project.get("height", 1080)),
                             meta.get("width"), meta.get("height")),
        "license": lic,
    }
    total = sum(weights[k] * parts[k] for k in weights) / sum(weights.values())
    return RankedShot(hit, total, parts, meta)


def rank_candidates(candidates: list[search.ShotHit], q: dict,
                    meta_map: dict[int, dict], project: dict,
                    weights: dict | None = None,
                    used_shots: set[int] | None = None,
                    used_media: set[int] | None = None,
                    top: int = 5) -> list[RankedShot]:
    ranked = []
    for hit in candidates:
        meta = meta_map.get(hit.shot_id, {})
        r = score_candidate(hit, meta, q, project, weights,
                            used_shots, used_media)
        if r is not None:
            ranked.append(r)
    ranked.sort(key=lambda r: r.total, reverse=True)
    return ranked[:top]


def _visual_recall(text: str, home_dir: Path | None,
                   n: int) -> list[search.ShotHit]:
    """视觉召回：模型/索引缺失时静默返回空，不影响原有链路。"""
    from .library import visual
    if not text or not visual.enabled():
        return []
    try:
        if visual.stats(home_dir)["shots"] == 0:
            return []
        vec = visual.embed_query(text)
        if vec is None:
            return []
        return visual.search(vec, home_dir, n)
    except Exception:
        return []


def recall(q: dict, home_dir: Path | None = None, n: int = 8,
           no_semantic: bool = False, use_visual: bool = True,
           log=None) -> list[search.ShotHit]:
    """语义 + 关键词 + 视觉召回，按 shot 去重并合并各路分数。"""
    cards.ensure(home_dir, log=log)
    pool: dict[int, search.ShotHit] = {}

    def add(hits, route: str):
        for h in hits:
            h.scores = {**(h.scores or {}), route: float(h.score)}
            old = pool.get(h.shot_id)
            if old is None:
                pool[h.shot_id] = h
                continue
            merged = {**old.scores, **h.scores}
            if h.score > old.score:
                h.scores = merged
                pool[h.shot_id] = h
            else:
                old.scores = merged

    semantic_text = q.get("semanticQuery") or ""
    query_text = semantic_text or " ".join(q.get("keywords") or [])
    if semantic_text and not no_semantic:
        from .library import embed
        vec = embed.embed_one(semantic_text)
        if vec is not None:
            add(search.embedding_search(vec, home_dir, n), "text")
    if query_text and not no_semantic and use_visual:
        add(_visual_recall(query_text, home_dir, n), "visual")
    if semantic_text:
        add(search.keyword_search(semantic_text, home_dir, n), "keyword")
    for kw in (q.get("keywords") or [])[:5]:
        if kw:
            add(search.keyword_search(kw, home_dir, max(4, n // 2)), "keyword")
    return list(pool.values())


def rank_unit(q: dict, home_dir: Path | None = None, project: dict | None = None,
              n: int = 8, top: int = 5, weights: dict | None = None,
              used_shots: set[int] | None = None,
              used_media: set[int] | None = None,
              no_semantic: bool = False, use_visual: bool = True,
              log=None) -> list[RankedShot]:
    project = project or {"width": 1920, "height": 1080}
    # 同一关键词可能命中同一条素材的很多镜头，召回池要比最终展示数更深，
    # 否则只能看到最长的几个镜头，前面的被占用后就无片可选。
    candidates = recall(q, home_dir, n=max(n * 4, 40),
                        no_semantic=no_semantic, use_visual=use_visual,
                        log=log)
    metas = cards.cards_for([h.shot_id for h in candidates], home_dir)
    return rank_candidates(candidates, q, metas, project, weights,
                           used_shots, used_media, top)


def load_weights(path: str | Path | None) -> dict | None:
    if not path:
        return None
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = set(DEFAULT_WEIGHTS) - set(raw)
    extra = set(raw) - set(DEFAULT_WEIGHTS)
    if missing or extra:
        raise ValueError(
            f"权重配置字段不符：缺 {sorted(missing)}，多 {sorted(extra)}")
    if sum(raw.values()) <= 0:
        raise ValueError("权重之和必须为正")
    return {k: float(v) for k, v in raw.items()}
