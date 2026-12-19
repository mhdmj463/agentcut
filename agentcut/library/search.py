"""素材检索。

两层能力：
  1. 关键词检索：匹配素材文件名 + 转写文本（LIKE），立即可用。
  2. 语义检索：对镜头关键帧描述 / 转写做向量余弦，需要先跑 embedding 索引。
     向量未生成时自动降级到关键词，不会报错。

返回统一结构的 ShotHit，包含可直接喂给 Concat 执行器的字段。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import db
from .asr import to_simplified


@dataclass
class ShotHit:
    media_id: int
    shot_id: int
    path: str
    basename: str
    t_in: float
    t_out: float
    duration: float
    keyframe: str | None       # 绝对路径
    transcript: str | None
    score: float
    # P2：每一路召回的原始分数，便于界面解释「为什么排在这里」
    scores: dict[str, float] | None = None
    # E4-3：镜头卡元数据（未算时为 None），供过滤与界面展示
    shot_size: str | None = None
    face_ratio: float | None = None


# 人脸占比低于该值视为「无人脸」：Haar 最小检测框 24x24，
# 在 1080p 下约占 0.05%，取更小的 0.01% 作为浮点误差兜底。
FACE_EPS = 0.0001


@dataclass(frozen=True)
class Filters:
    """结构化过滤条件。三者在 SQL 里 AND 组合，不参与排序打分。"""

    shot_sizes: tuple[str, ...] = ()
    media_ids: tuple[int, ...] = ()
    has_face: bool | None = None

    @classmethod
    def build(cls, shot_sizes=None, media_ids=None,
              has_face: bool | None = None) -> "Filters | None":
        sizes = tuple(dict.fromkeys(
            str(s).strip() for s in (shot_sizes or ()) if str(s).strip()))
        ids = tuple(dict.fromkeys(int(i) for i in (media_ids or ())))
        if not sizes and not ids and has_face is None:
            return None
        return cls(sizes, ids, has_face)

    def where(self) -> tuple[str, list]:
        """返回 (附加 SQL 片段, 参数)。片段以 ' AND ' 开头，无过滤时为空。"""
        clauses: list[str] = []
        params: list = []
        if self.shot_sizes:
            marks = ",".join("?" * len(self.shot_sizes))
            clauses.append(f"s.shot_size IN ({marks})")
            params.extend(self.shot_sizes)
        if self.media_ids:
            marks = ",".join("?" * len(self.media_ids))
            clauses.append(f"s.media_id IN ({marks})")
            params.extend(self.media_ids)
        if self.has_face is not None:
            clauses.append("COALESCE(s.face_ratio, 0) "
                           + (">= ?" if self.has_face else "< ?"))
            params.append(FACE_EPS)
        if not clauses:
            return "", []
        return " AND " + " AND ".join(clauses), params


def _abs_keyframe(home_p: Path, rel: str | None) -> str | None:
    if not rel:
        return None
    return str(home_p / rel)


def keyword_search(query: str, home_dir: Path | None = None,
                   n: int = 10,
                   filters: "Filters | None" = None) -> list[ShotHit]:
    home_p = db.home(home_dir)
    conn = db.connect(home_dir)
    extra, extra_params = filters.where() if filters else ("", [])
    try:
        q = to_simplified(query or "")
        like = f"%{q}%"
        rows = conn.execute(
            f"""SELECT m.id AS media_id, m.path, m.basename,
                      s.id AS shot_id, s.t_in, s.t_out, s.duration,
                      s.keyframe_path, s.transcript, s.shot_size, s.face_ratio
               FROM shots s JOIN media m ON m.id = s.media_id
               WHERE (m.basename LIKE ? OR m.path LIKE ?
                      OR COALESCE(s.transcript,'') LIKE ?){extra}
               ORDER BY s.duration DESC
               LIMIT ?""",
            (like, like, like, *extra_params, n * 3),
        ).fetchall()
    finally:
        conn.close()
    return [_to_hit(home_p, r, 1.0) for r in rows[:n]]


def embedding_search(query_vec: np.ndarray, home_dir: Path | None = None,
                     n: int = 10,
                     filters: "Filters | None" = None) -> list[ShotHit]:
    if query_vec is None:
        return []
    home_p = db.home(home_dir)
    conn = db.connect(home_dir)
    extra, extra_params = filters.where() if filters else ("", [])
    try:
        rows = conn.execute(
            f"""SELECT m.id AS media_id, m.path, m.basename,
                      s.id AS shot_id, s.t_in, s.t_out, s.duration,
                      s.keyframe_path, s.transcript, s.shot_size,
                      s.face_ratio, s.embedding
               FROM shots s JOIN media m ON m.id = s.media_id
               WHERE s.embedding IS NOT NULL{extra}""",
            tuple(extra_params),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return []
    q = np.asarray(query_vec, dtype=np.float32).flatten()
    qn = q / (np.linalg.norm(q) + 1e-12)
    scored = []
    for r in rows:
        v = np.frombuffer(r["embedding"], dtype=np.float32)
        if v.shape != q.shape:
            continue
        sim = float(np.dot(v, qn))
        scored.append((sim, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [_to_hit(home_p, r, sim) for sim, r in scored[:n]]


def _to_hit(home_p: Path, r: sqlite3.Row, score: float) -> ShotHit:
    keys = r.keys()
    return ShotHit(
        media_id=r["media_id"], shot_id=r["shot_id"],
        path=r["path"], basename=r["basename"],
        t_in=r["t_in"], t_out=r["t_out"], duration=r["duration"],
        keyframe=_abs_keyframe(home_p, r["keyframe_path"]),
        transcript=r["transcript"], score=score,
        shot_size=r["shot_size"] if "shot_size" in keys else None,
        face_ratio=r["face_ratio"] if "face_ratio" in keys else None,
    )


def search(query: str, query_vec: np.ndarray | None = None,
           home_dir: Path | None = None, n: int = 10,
           filters: "Filters | None" = None) -> list[ShotHit]:
    """组合检索：有向量就走语义，关键词作为补充；否则纯关键词。
    空 query 时关键词 LIKE '%%' 匹配全部，相当于列出全部镜头。"""
    sem = (embedding_search(query_vec, home_dir, n, filters)
           if query_vec is not None else [])
    kw = keyword_search(query or "", home_dir, n, filters)
    seen = {h.shot_id for h in sem}
    merged = list(sem)
    for h in kw:
        if h.shot_id not in seen:
            merged.append(h)
    return merged[:n]


def store_embedding(shot_id: int, vec: np.ndarray,
                    home_dir: Path | None = None) -> None:
    conn = db.connect(home_dir)
    try:
        conn.execute(
            "UPDATE shots SET embedding = ? WHERE id = ?",
            (np.asarray(vec, dtype=np.float32).tobytes(), shot_id),
        )
        conn.commit()
    finally:
        conn.close()
