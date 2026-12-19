"""视觉向量：SigLIP2 多帧镜头嵌入（fastembed + ONNX，无需 torch）。

设计：
  · 每个镜头取首/中/尾三帧（0.15 / 0.5 / 0.85），逐帧嵌入后取均值再归一化；
  · 向量存 `shot_vectors` 表，`frame='0'/'1'/'2'` 为单帧，`'agg'` 为多帧均值；
  · 模型缺失、下载失败或未建索引时，所有函数返回空/None，检索自动降级；
  · 文本查询与图片使用同一 SigLIP2 空间，可直接做余弦。

模型可用环境变量覆盖：`AGENTCUT_VISUAL_MODEL`。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import cv2
import numpy as np

from . import db
from .asr import set_hf_mirror
from .search import Filters, ShotHit, _to_hit
from .shots import path_hash

MODEL_NAME = os.environ.get(
    "AGENTCUT_VISUAL_MODEL", "google/siglip2-base-patch16-224")
FRAME_FRACTIONS = (0.15, 0.5, 0.85)

_IMAGE_MODEL = None
_TEXT_MODEL = None
_IMAGE_ERROR: str | None = None
_TEXT_ERROR: str | None = None


def current_model() -> str:
    return os.environ.get("AGENTCUT_VISUAL_MODEL", MODEL_NAME)


def enabled() -> bool:
    return os.environ.get("AGENTCUT_VISUAL", "1").lower() not in ("0", "false", "off")


def _get_image_model():
    global _IMAGE_MODEL, _IMAGE_ERROR
    if _IMAGE_MODEL is None:
        if not enabled():
            raise RuntimeError("视觉向量已通过 AGENTCUT_VISUAL=0 关闭")
        from fastembed import ImageEmbedding
        set_hf_mirror()
        try:
            _IMAGE_MODEL = ImageEmbedding(current_model())
            _IMAGE_ERROR = None
        except Exception as e:  # 下载失败/缺依赖：记录一次，后续直接降级
            _IMAGE_ERROR = str(e)
            raise
    return _IMAGE_MODEL


def _get_text_model():
    global _TEXT_MODEL, _TEXT_ERROR
    if _TEXT_MODEL is None:
        if not enabled():
            raise RuntimeError("视觉向量已通过 AGENTCUT_VISUAL=0 关闭")
        from fastembed import TextEmbedding
        set_hf_mirror()
        try:
            _TEXT_MODEL = TextEmbedding(current_model())
            _TEXT_ERROR = None
        except Exception as e:
            _TEXT_ERROR = str(e)
            raise
    return _TEXT_MODEL


def available() -> bool:
    """模型是否可用。首次调用会触发加载/下载，失败后不再重试。"""
    if _IMAGE_ERROR is not None:
        return False
    try:
        _get_image_model()
        return True
    except Exception:
        return False


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32).flatten()
    return a / (np.linalg.norm(a) + 1e-12)


def embed_query(text: str) -> np.ndarray | None:
    """把文本查询嵌入 SigLIP2 空间；失败返回 None。"""
    text = (text or "").strip()
    if not text or _TEXT_ERROR is not None:
        return None
    try:
        v = next(iter(_get_text_model().embed([text])))
        return _unit(v)
    except Exception as e:
        print(f"[visual] 文本查询嵌入失败: {e}", file=sys.stderr)
        return None


# ------------------------------------------------------------------ 索引

def _extract_frames(cap, shot, frames_dir: Path, force: bool) -> list[Path]:
    """按 FRAME_FRACTIONS 抽帧，返回可读的帧路径列表。"""
    frames_dir.mkdir(parents=True, exist_ok=True)
    t_in, t_out = float(shot["t_in"]), float(shot["t_out"])
    out: list[Path] = []
    for k, frac in enumerate(FRAME_FRACTIONS):
        p = frames_dir / f"{int(shot['idx']):04d}_{k}.jpg"
        if p.exists() and not force:
            out.append(p)
            continue
        cap.set(cv2.CAP_PROP_POS_MSEC, (t_in + (t_out - t_in) * frac) * 1000)
        ok, frame = cap.read()
        if ok and frame is not None and cv2.imwrite(
                str(p), frame, [cv2.IMWRITE_JPEG_QUALITY, 85]):
            out.append(p)
    return out


def ensure_index(home_dir: Path | None = None, media_id: int | None = None,
                 force: bool = False, log=print) -> dict:
    """为缺失视觉向量的镜头补建索引。返回统计。"""
    home_p = db.home(home_dir)
    model = current_model()
    conn = db.connect(home_dir)
    try:
        sql = ("SELECT s.id, s.media_id, s.idx, s.t_in, s.t_out, s.keyframe_path, "
               "       m.path AS media_path "
               "FROM shots s JOIN media m ON m.id = s.media_id")
        args: list = []
        if media_id is not None:
            sql += " WHERE s.media_id = ?"
            args.append(media_id)
        sql += " ORDER BY s.media_id, s.idx"
        rows = conn.execute(sql, args).fetchall()
        if not force:
            have = {r["shot_id"] for r in conn.execute(
                "SELECT shot_id FROM shot_vectors WHERE model = ? AND frame = 'agg'",
                (model,))}
            rows = [r for r in rows if r["id"] not in have]
    finally:
        conn.close()

    if not rows:
        return {"model": model, "shots": 0, "vectors": 0, "frames": 0,
                "skipped": "已是最新", "error": None}

    try:
        model_obj = _get_image_model()
    except Exception as e:
        return {"model": model, "shots": 0, "vectors": 0, "frames": 0,
                "error": f"模型不可用：{e}"}

    # 按素材分组，复用 VideoCapture；抽帧阶段不持有数据库连接。
    grouped: dict[int, dict] = {}
    for r in rows:
        grouped.setdefault(r["media_id"], {"path": r["media_path"], "shots": []})
        grouped[r["media_id"]]["shots"].append(r)

    items: list[tuple[dict, list[Path]]] = []
    for media in grouped.values():
        cap = cv2.VideoCapture(media["path"])
        h = path_hash(str(Path(media["path"]).resolve()))
        frames_dir = home_p / "thumbnails" / h / "frames"
        for shot in media["shots"]:
            if cap.isOpened():
                paths = _extract_frames(cap, shot, frames_dir, force)
            else:
                paths = []
            if not paths and shot["keyframe_path"]:
                # 视频打不开时退回已有关键帧，保证仍能产出向量
                kf = home_p / shot["keyframe_path"]
                if kf.exists():
                    paths = [kf]
            if paths:
                items.append((shot, paths))
        cap.release()

    if not items:
        return {"model": model, "shots": 0, "vectors": 0, "frames": 0,
                "error": "没有可读的关键帧"}

    all_paths = [str(p) for _, paths in items for p in paths]
    log(f"    视觉嵌入 {len(all_paths)} 帧（{len(items)} 个镜头，{model}）…")
    try:
        vecs = [_unit(v) for v in model_obj.embed(all_paths, batch_size=16)]
    except Exception as e:
        return {"model": model, "shots": 0, "vectors": 0, "frames": 0,
                "error": f"嵌入失败：{e}"}

    payload: list[tuple] = []
    cursor = 0
    for shot, paths in items:
        frame_vecs = vecs[cursor:cursor + len(paths)]
        cursor += len(paths)
        for k, v in enumerate(frame_vecs):
            payload.append((shot["id"], model, str(k), int(v.size), v.tobytes()))
        agg = _unit(np.mean(np.stack(frame_vecs), axis=0))
        payload.append((shot["id"], model, "agg", int(agg.size), agg.tobytes()))

    conn = db.connect(home_dir)
    try:
        if force:
            ids = [it[0]["id"] for it in items]
            marks = ",".join("?" * len(ids))
            conn.execute(
                f"DELETE FROM shot_vectors WHERE model = ? AND shot_id IN ({marks})",
                (model, *ids))
        conn.executemany(
            "INSERT OR REPLACE INTO shot_vectors "
            "(shot_id, model, frame, dim, vector) VALUES (?,?,?,?,?)", payload)
        conn.commit()
    finally:
        conn.close()

    return {"model": model, "shots": len(items),
            "vectors": len(items), "frames": len(all_paths), "error": None}


def stats(home_dir: Path | None = None, model: str | None = None) -> dict:
    model = model or current_model()
    conn = db.connect(home_dir)
    try:
        row = conn.execute(
            "SELECT COUNT(DISTINCT shot_id) n, COUNT(*) v FROM shot_vectors "
            "WHERE model = ?", (model,)).fetchone()
        total = conn.execute("SELECT COUNT(*) n FROM shots").fetchone()["n"]
    finally:
        conn.close()
    return {"model": model, "shots": row["n"], "vectors": row["v"],
            "libraryShots": total}


# ------------------------------------------------------------------ 检索

def search(query_vec: np.ndarray, home_dir: Path | None = None,
           n: int = 10, model: str | None = None,
           filters: Filters | None = None) -> list[ShotHit]:
    """余弦检索聚合向量。索引缺失或维度不符时跳过。"""
    if query_vec is None:
        return []
    model = model or current_model()
    home_p = db.home(home_dir)
    conn = db.connect(home_dir)
    extra, extra_params = filters.where() if filters else ("", [])
    try:
        rows = conn.execute(
            f"""SELECT m.id AS media_id, m.path, m.basename,
                      s.id AS shot_id, s.t_in, s.t_out, s.duration,
                      s.keyframe_path, s.transcript, s.shot_size,
                      s.face_ratio, v.vector
               FROM shot_vectors v
               JOIN shots s ON s.id = v.shot_id
               JOIN media m ON m.id = s.media_id
               WHERE v.model = ? AND v.frame = 'agg'{extra}""",
            (model, *extra_params),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return []

    q = _unit(query_vec)
    scored = []
    for r in rows:
        v = np.frombuffer(r["vector"], dtype=np.float32)
        if v.shape != q.shape:
            continue
        scored.append((float(np.dot(v, q)), r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [_to_hit(home_p, r, sim) for sim, r in scored[:n]]
