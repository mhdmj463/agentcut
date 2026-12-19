"""语义嵌入：fastembed + BGE-small-zh（ONNX，无需 torch）。

每个镜头的嵌入文本 = 转写文本（优先）或文件名。
嵌入向量以 float32 BLOB 存进 shots.embedding，检索时全量读入 numpy 做余弦。
fastembed 未安装或模型下载失败时，所有函数优雅降级（返回 None），
检索自动退化为关键词匹配。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from . import db
from .asr import set_hf_mirror

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
_MODEL = None
_MODEL_ERROR: str | None = None


def _get_model():
    global _MODEL, _MODEL_ERROR
    if _MODEL_ERROR is not None:
        raise RuntimeError(_MODEL_ERROR)
    if _MODEL is None:
        from fastembed import TextEmbedding
        set_hf_mirror()
        try:
            _MODEL = TextEmbedding(model_name=MODEL_NAME)
        except Exception as e:
            # 记住失败，避免检索循环里反复重试下载
            _MODEL_ERROR = str(e)
            raise
    return _MODEL


def embed_texts(texts: list[str]) -> np.ndarray | None:
    """批量嵌入，返回 (n, dim) float32；失败返回 None。"""
    clean = [t or "" for t in texts]
    try:
        vecs = list(_get_model().embed(clean))
        return np.stack([np.asarray(v, dtype=np.float32) for v in vecs])
    except Exception as e:
        print(f"[embed] 嵌入失败: {e}", file=sys.stderr)
        return None


def embed_one(text: str) -> np.ndarray | None:
    r = embed_texts([text])
    return None if r is None else r[0]


def embed_shots_for_media(media_id: int, home_dir: Path | None = None,
                          conn=None) -> int:
    """给某个素材的所有镜头生成并存入嵌入。返回成功写入的镜头数。

    若传入 conn（索引主连接），则复用它，避免「database is locked」；
    否则自建连接并自行提交。嵌入计算在连接外完成，不持锁。"""
    own = conn is None
    if own:
        conn = db.connect(home_dir)
    try:
        rows = conn.execute(
            "SELECT s.id, s.transcript, m.basename FROM shots s "
            "JOIN media m ON m.id = s.media_id WHERE s.media_id = ? "
            "ORDER BY s.idx",
            (media_id,),
        ).fetchall()
    finally:
        if own:
            conn.close()
    if not rows:
        return 0
    texts = [(r["transcript"] or "").strip() or r["basename"] for r in rows]
    vecs = embed_texts(texts)  # 嵌入计算在连接外完成
    if vecs is None:
        return 0
    if own:
        conn = db.connect(home_dir)
    try:
        for r, v in zip(rows, vecs):
            conn.execute("UPDATE shots SET embedding = ? WHERE id = ?",
                         (v.tobytes(), r["id"]))
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()
    return len(rows)


def embed_missing(home_dir: Path | None = None, log=print) -> dict:
    """给所有缺文本向量的镜头的素材补嵌入。返回统计。"""
    conn = db.connect(home_dir)
    try:
        rows = conn.execute(
            "SELECT media_id, COUNT(*) n FROM shots WHERE embedding IS NULL "
            "GROUP BY media_id ORDER BY media_id"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return {"media": 0, "shots": 0, "error": None}
    total = 0
    for r in rows:
        log(f"    文本嵌入素材 {r['media_id']}（{r['n']} 个镜头）…")
        total += embed_shots_for_media(r["media_id"], home_dir)
    return {"media": len(rows), "shots": total,
            "error": None if total else "文本模型不可用或没有可嵌入镜头"}
