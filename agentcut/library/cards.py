"""E4-3 镜头可用性元数据：景别、画质、画幅。

都从**关键帧**算，不重新解码视频：
  · 景别：主体占画框高度。优先 Haar 人脸框；无人脸时用静态显著性
    （OpenCV saliency）估计主体框。两者都拿不到才当作环境镜（全景）。
  · 画质：拉普拉斯方差（清晰度）+ 平均亮度（曝光）综合。
  · 画幅：关键帧宽高，供 rank 匹配项目画幅。

结果写回 shots 表，后续检索/装配直接读，不再重复计算。

2026-12-20 修正：此前只看人脸面积占比，无脸素材（游戏/空镜/产品）一律
判「全景」，40/40 全退化。现在改成「主体占画框高度」，并记录判定来源
`shot_size_src`（face/saliency/fallback），便于审计。
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2

from . import db

_CASCADE = None
FACE_SIZES = ("特写", "近景", "中景", "全景")

# 主体占画框高度分档，与 docs/annotation-single-annotator.md 的判据一致
_SIZE_BANDS = ((0.70, "特写"), (0.45, "近景"), (0.20, "中景"))


def _cascade():
    global _CASCADE
    if _CASCADE is None:
        path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _CASCADE = cv2.CascadeClassifier(path)
    return _CASCADE


def _shot_size(height_ratio: float) -> str:
    for threshold, name in _SIZE_BANDS:
        if height_ratio >= threshold:
            return name
    # 主体很小或没有主体：当作环境镜
    return "全景"


def _subject_from_face(gray) -> tuple[float, float]:
    """返回 (主体高度占比, 人脸面积占比)；无人脸时均为 0。"""
    h, w = gray.shape[:2]
    faces = _cascade().detectMultiScale(gray, scaleFactor=1.2,
                                        minNeighbors=5, minSize=(24, 24))
    if not len(faces):
        return 0.0, 0.0
    fh = max(f[3] for f in faces)
    area = max((f[2] * f[3]) / float(w * h) for f in faces)
    return fh / float(h), area


def _subject_from_saliency(gray) -> float:
    """无脸时的主体高度占比：显著性图 + Otsu + 最大连通域外接框。

    显著性覆盖过大（>90% 画框）说明没有明确主体，返回 0（按全景处理）。
    """
    try:
        sal = cv2.saliency.StaticSaliencyFineGrained_create()
        ok, m = sal.computeSaliency(gray)
        if not ok:
            return 0.0
        m = cv2.normalize(m, None, 0, 255, cv2.NORM_MINMAX).astype("uint8")
        _, th = cv2.threshold(m, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(th, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return 0.0
        h, w = gray.shape[:2]
        x, y, cw, ch = cv2.boundingRect(max(contours, key=cv2.contourArea))
        if cw * ch > 0.90 * w * h:
            return 0.0
        return ch / float(h)
    except Exception:
        return 0.0


def _quality(sharpness: float, brightness: float) -> float:
    """清晰度对数归一 + 曝光偏离惩罚，结果 0–1。"""
    sharp_score = min(1.0, math.log1p(max(0.0, sharpness)) / math.log1p(500))
    exposure = max(0.0, 1.0 - abs(brightness - 0.55) / 0.55)
    return round(0.65 * sharp_score + 0.35 * exposure, 3)


def analyze_keyframe(path: str | Path) -> dict:
    """返回 {shot_size, quality, brightness, sharpness, width, height}。"""
    img = cv2.imread(str(path))
    return analyze_frame(img)


def analyze_frame(img) -> dict:
    """对一帧 BGR 图做景别/画质/亮度分析；img 为空返回 {}。"""
    if img is None:
        return {}
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean()) / 255.0

    height_ratio, face_area = _subject_from_face(gray)
    if height_ratio > 0:
        src = "face"
    else:
        height_ratio = _subject_from_saliency(gray)
        src = "saliency" if height_ratio > 0 else "fallback"

    return {
        "shot_size": _shot_size(height_ratio),
        "shot_size_src": src,
        "subject_ratio": round(height_ratio, 4),
        "face_ratio": round(face_area, 4),
        "quality": _quality(sharpness, brightness),
        "brightness": round(brightness, 3),
        "sharpness": round(sharpness, 1),
        "width": w,
        "height": h,
    }


def refresh(home_dir: Path | None = None, log=None) -> int:
    """重算所有有可读关键帧的镜头元数据。返回更新条数。"""
    home_p = db.home(home_dir)
    conn = db.connect(home_dir)
    try:
        rows = conn.execute(
            "SELECT id, keyframe_path FROM shots WHERE keyframe_path IS NOT NULL"
        ).fetchall()
        updated = 0
        for r in rows:
            info = analyze_keyframe(home_p / r["keyframe_path"])
            if not info:
                # 关键帧读不到：写空值，避免每次 ensure 都重试
                conn.execute(
                    "UPDATE shots SET shot_size='', quality=0 WHERE id=?", (r["id"],))
                continue
            conn.execute(
                "UPDATE shots SET shot_size=?, shot_size_src=?, subject_ratio=?, "
                "face_ratio=?, quality=?, brightness=?, sharpness=?, width=?, "
                "height=? WHERE id=?",
                (info["shot_size"], info["shot_size_src"], info["subject_ratio"],
                 info["face_ratio"], info["quality"], info["brightness"],
                 info["sharpness"], info["width"], info["height"], r["id"]),
            )
            updated += 1
        conn.commit()
        if log:
            log(f"镜头元数据：更新 {updated}/{len(rows)} 个")
        return updated
    finally:
        conn.close()


def ensure(home_dir: Path | None = None, log=None) -> None:
    """有镜头缺元数据时才补齐，正常检索路径零成本。"""
    conn = db.connect(home_dir)
    try:
        n = conn.execute(
            "SELECT COUNT(*) n FROM shots WHERE keyframe_path IS NOT NULL "
            "AND shot_size IS NULL"
        ).fetchone()["n"]
    finally:
        conn.close()
    if n:
        if log:
            log(f"补齐镜头元数据（{n} 个）…")
        refresh(home_dir, log=log)


def cards_for(shot_ids: list[int], home_dir: Path | None = None) -> dict[int, dict]:
    """按 shot id 取元数据 + 素材授权/画幅。"""
    if not shot_ids:
        return {}
    conn = db.connect(home_dir)
    try:
        marks = ",".join("?" * len(shot_ids))
        rows = conn.execute(
            f"""SELECT s.id, s.duration, s.shot_size, s.quality, s.width, s.height,
                       m.license
                FROM shots s JOIN media m ON m.id = s.media_id
                WHERE s.id IN ({marks})""",
            tuple(shot_ids),
        ).fetchall()
        return {r["id"]: dict(r) for r in rows}
    finally:
        conn.close()
