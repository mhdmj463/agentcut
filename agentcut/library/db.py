"""素材库：SQLite 存储层。

所有索引产物（数据库、缩略图）都落在「home」目录下。
home 优先级：
  1. 环境变量 AGENTCUT_HOME
  2. 工作区根目录下的 .agentcut（本包位于 <workspace>/agentcut/，取上两级）

设计约束：
  · 数据库只存**事实**（位置、时长、镜头边界、关键帧路径），
    转写文本和嵌入向量是可重算的派生字段，允许为 NULL。
  · shot 的 keyframe_path 是相对 home 的路径，迁移 home 时不用改库。
  · 向量用 BLOB 存 float32 原始字节；检索时一次性读到 numpy 做余弦。
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS media (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  path          TEXT UNIQUE NOT NULL,
  basename      TEXT NOT NULL,
  duration      REAL,
  width         INTEGER,
  height        INTEGER,
  fps           REAL,
  fps_fraction  TEXT,
  video_codec   TEXT,
  has_audio     INTEGER DEFAULT 0,
  shot_count    INTEGER DEFAULT 0,
  license       TEXT DEFAULT 'unknown',
  indexed_at    TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS shots (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  media_id        INTEGER NOT NULL,
  idx             INTEGER NOT NULL,
  t_in            REAL NOT NULL,
  t_out           REAL NOT NULL,
  duration        REAL NOT NULL,
  keyframe_path   TEXT,
  transcript      TEXT,
  embedding       BLOB,
  scene_score     REAL,
  shot_size       TEXT,          -- E4-3 由主体占画框高度估计
  shot_size_src   TEXT,          -- E4-3 判定来源：face/saliency/fallback
  subject_ratio   REAL,          -- E4-3 主体占画框高度比（0–1）
  face_ratio      REAL,          -- E4-3 关键帧最大人脸面积占比
  quality         REAL,          -- E4-3 清晰度 + 曝光综合分
  brightness      REAL,
  sharpness       REAL,
  width           INTEGER,
  height          INTEGER,
  UNIQUE (media_id, idx),
  FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS words (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  media_id  INTEGER NOT NULL,
  idx       INTEGER NOT NULL,
  text      TEXT NOT NULL,
  start     REAL NOT NULL,
  end       REAL NOT NULL,
  UNIQUE (media_id, idx),
  FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
);

-- P2 视觉向量：按镜头 + 模型 + 帧位存，frame='agg' 表示多帧均值。
-- 单独成表而不是加列，便于同一镜头并存多个模型/多帧，切换模型不用重建库。
CREATE TABLE IF NOT EXISTS shot_vectors (
  shot_id     INTEGER NOT NULL,
  model       TEXT NOT NULL,
  frame       TEXT NOT NULL,
  dim         INTEGER NOT NULL,
  vector      BLOB NOT NULL,
  created_at  TEXT DEFAULT (datetime('now')),
  PRIMARY KEY (shot_id, model, frame),
  FOREIGN KEY (shot_id) REFERENCES shots(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_shots_media   ON shots(media_id);
CREATE INDEX IF NOT EXISTS idx_words_media   ON words(media_id);
CREATE INDEX IF NOT EXISTS idx_media_path     ON media(path);
CREATE INDEX IF NOT EXISTS idx_vectors_model ON shot_vectors(model);
"""

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wmv", ".flv"}


def default_home() -> Path:
    env = os.environ.get("AGENTCUT_HOME")
    if env:
        return Path(env).expanduser()
    # 本文件：<workspace>/agentcut/library/db.py → 上两级是 workspace
    return Path(__file__).resolve().parents[2] / ".agentcut"


def home(home_dir: Path | None = None) -> Path:
    p = home_dir or default_home()
    p.mkdir(parents=True, exist_ok=True)
    (p / "thumbnails").mkdir(parents=True, exist_ok=True)
    return p


def db_path(home_dir: Path | None = None) -> Path:
    return home(home_dir) / "library.db"


def connect(home_dir: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path(home_dir)))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# E4-3 需要的镜头/素材元数据。老库用 ALTER TABLE 原地补齐，不重建。
_SHOT_COLUMNS = {
    "shot_size": "TEXT", "shot_size_src": "TEXT", "subject_ratio": "REAL",
    "face_ratio": "REAL", "quality": "REAL",
    "brightness": "REAL", "sharpness": "REAL", "width": "INTEGER",
    "height": "INTEGER",
}
_MEDIA_COLUMNS = {"license": "TEXT DEFAULT 'unknown'"}


def _migrate(conn: sqlite3.Connection) -> None:
    shot_cols = {r["name"] for r in conn.execute("PRAGMA table_info(shots)")}
    for name, typ in _SHOT_COLUMNS.items():
        if name not in shot_cols:
            conn.execute(f"ALTER TABLE shots ADD COLUMN {name} {typ}")
    media_cols = {r["name"] for r in conn.execute("PRAGMA table_info(media)")}
    for name, typ in _MEDIA_COLUMNS.items():
        if name not in media_cols:
            conn.execute(f"ALTER TABLE media ADD COLUMN {name} {typ}")
    conn.commit()


def reset(home_dir: Path | None = None) -> None:
    """清空重建。测试用。"""
    p = db_path(home_dir)
    if p.exists():
        p.unlink()


def is_video(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTS
