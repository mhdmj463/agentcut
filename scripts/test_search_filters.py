"""检索结构化过滤回归（景别 / 素材 / 人脸）。

    python scripts/test_search_filters.py

不依赖模型与真实素材：造一个临时 home，直接写 media/shots/向量行，
再验证关键词、语义、视觉、融合四条路径的过滤是否都生效。

覆盖：
  1. Filters 归一化（去空、去重、空条件返回 None）；
  2. 关键词检索：景别 / 素材 / 人脸 / 组合过滤；
  3. 语义检索（embedding_search）：过滤在打分之前生效；
  4. 视觉检索（visual.search）：过滤在打分之前生效；
  5. 融合检索的文本/关键词路带过滤；
  6. 服务层 search_hits 序列化与 facets 统计；
  7. HTTP 路由与前端控件已接上参数（静态检查）；
  8. 老库迁移补齐 face_ratio 列。
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.library import db, retrieval, search, visual  # noqa: E402
from agentcut.services import library as library_service  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def seed(home: Path) -> dict:
    """两台素材、五个镜头：景别/人脸/向量各不相同。"""
    conn = db.connect(home)
    try:
        cur = conn.execute(
            "INSERT INTO media (path, basename, duration, shot_count) "
            "VALUES (?, ?, ?, ?)", (str(home / "a.mp4"), "a.mp4", 60.0, 3))
        a = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO media (path, basename, duration, shot_count) "
            "VALUES (?, ?, ?, ?)", (str(home / "b.mp4"), "b.mp4", 30.0, 2))
        b = cur.lastrowid
        rows = [
            # (media, idx, t_in, t_out, transcript, shot_size, face_ratio)
            (a, 0, 0.0, 10.0, "林则徐 站在城墙", "近景", 0.06),
            (a, 1, 10.0, 20.0, "空镜 城墙 远景", "全景", 0.0),
            (a, 2, 20.0, 30.0, "特写 手写信", "特写", None),
            (b, 0, 0.0, 12.0, "街头 人群", "中景", 0.02),
            (b, 1, 12.0, 24.0, "空镜 天空", "", None),
        ]
        conn.executemany(
            "INSERT INTO shots (media_id, idx, t_in, t_out, duration, "
            "transcript, shot_size, face_ratio) VALUES (?,?,?,?,?,?,?,?)",
            [(m, i, s, e, e - s, t, z, f) for m, i, s, e, t, z, f in rows],
        )
        conn.commit()
        ids = [r["id"] for r in conn.execute("SELECT id FROM shots ORDER BY id")]
        media = {"a": a, "b": b}
    finally:
        conn.close()
    return {"shots": ids, "media": media}


def test_filters_dataclass() -> None:
    print("\n[1] Filters 归一化")
    check("空条件返回 None", search.Filters.build() is None)
    f = search.Filters.build(["近景", "近景", " 全景 ", ""], [1, 1, 2], True)
    check("景别去重去空", f is not None and f.shot_sizes == ("近景", "全景"),
          str(f.shot_sizes if f else None))
    check("素材去重", f is not None and f.media_ids == (1, 2),
          str(f.media_ids if f else None))
    check("人脸标志保留", f is not None and f.has_face is True)
    sql, params = f.where()
    check("SQL 片段以 AND 开头", sql.startswith(" AND s.shot_size IN ("), sql)
    check("参数顺序景别在前", params[:2] == ["近景", "全景"], str(params))
    check("无人脸条件用 <", "< ?" in search.Filters(has_face=False).where()[0])


def test_keyword(home: Path, ids: list[int]) -> None:
    print("\n[2] 关键词检索过滤")
    all_hits = search.keyword_search("", home, 10)
    check("无过滤返回全部 5 条", len(all_hits) == 5, str(len(all_hits)))
    check("命中带景别字段", {h.shot_size for h in all_hits} >= {"近景", "全景"},
          str([h.shot_size for h in all_hits]))

    hits = search.keyword_search("", home, 10,
                                 search.Filters(shot_sizes=("近景", "全景")))
    check("景别过滤只剩 2 条", len(hits) == 2, str(len(hits)))
    check("景别值正确", {h.shot_size for h in hits} == {"近景", "全景"})

    hits = search.keyword_search("城墙", home, 10)
    check("关键词命中 2 条", len(hits) == 2, str(len(hits)))
    hits = search.keyword_search("城墙", home, 10,
                                 search.Filters(shot_sizes=("近景",)))
    check("关键词 + 景别 = 1 条", len(hits) == 1, str(len(hits)))

    hits = search.keyword_search("", home, 10, search.Filters(media_ids=(ids[0],)))
    check("素材过滤只剩该素材", len(hits) == 3 and all(h.media_id == ids[0]
                                                for h in hits), str(len(hits)))

    hits = search.keyword_search("", home, 10, search.Filters(has_face=True))
    check("有人脸只剩 2 条", len(hits) == 2, str(len(hits)))
    check("face_ratio 都 > 0", all((h.face_ratio or 0) > 0 for h in hits))
    hits = search.keyword_search("", home, 10, search.Filters(has_face=False))
    check("无人脸只剩 3 条", len(hits) == 3, str(len(hits)))
    check("NULL 人脸归入无人脸", any(h.face_ratio is None for h in hits))


def test_embedding(home: Path) -> None:
    print("\n[3] 语义检索过滤")
    conn = db.connect(home)
    try:
        rows = conn.execute("SELECT id FROM shots ORDER BY id").fetchall()
    finally:
        conn.close()
    vecs = {
        rows[0]["id"]: [1.0, 0.0, 0.0, 0.0],
        rows[3]["id"]: [0.9, 0.1, 0.0, 0.0],
        rows[4]["id"]: [0.0, 1.0, 0.0, 0.0],
    }
    for sid, v in vecs.items():
        search.store_embedding(sid, np.array(v, dtype=np.float32), home)

    q = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    hits = search.embedding_search(q, home, 10)
    check("无过滤返回 3 条", len(hits) == 3, str(len(hits)))
    hits = search.embedding_search(q, home, 10, search.Filters(shot_sizes=("近景",)))
    check("景别过滤后 1 条", len(hits) == 1 and hits[0].shot_size == "近景",
          str([h.shot_size for h in hits]))
    hits = search.embedding_search(q, home, 10, search.Filters(has_face=False))
    check("无人脸过滤后 1 条（空镜）", len(hits) == 1 and hits[0].face_ratio is None,
          str([(h.shot_size, h.face_ratio) for h in hits]))


def test_visual(home: Path) -> None:
    print("\n[4] 视觉检索过滤")
    conn = db.connect(home)
    try:
        rows = conn.execute("SELECT id FROM shots ORDER BY id").fetchall()
        model = visual.current_model()
        for i, r in enumerate(rows[:2]):
            v = np.array([1.0, i * 0.1, 0.0, 0.0], dtype=np.float32)
            conn.execute(
                "INSERT INTO shot_vectors (shot_id, model, frame, dim, vector) "
                "VALUES (?, ?, 'agg', ?, ?)",
                (r["id"], model, int(v.size), v.tobytes()))
        conn.commit()
    finally:
        conn.close()
    q = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    hits = visual.search(q, home, 10)
    check("视觉无过滤 2 条", len(hits) == 2, str(len(hits)))
    hits = visual.search(q, home, 10, filters=search.Filters(shot_sizes=("近景",)))
    check("视觉景别过滤 1 条", len(hits) == 1 and hits[0].shot_size == "近景",
          str([h.shot_size for h in hits]))
    hits = visual.search(q, home, 10, filters=search.Filters(media_ids=(999,)))
    check("视觉素材过滤为空", hits == [])


def test_retrieval(home: Path) -> None:
    print("\n[5] 融合/多路检索过滤")
    f = search.Filters(shot_sizes=("全景",))
    r = retrieval.retrieve("城墙", home, n=5, mode="keyword", filters=f)
    check("keyword 模式带过滤", len(r.hits) == 1 and r.hits[0].shot_size == "全景",
          str([h.shot_size for h in r.hits]))
    r = retrieval.retrieve("", home, n=5, mode="fusion",
                           filters=search.Filters(has_face=True))
    check("fusion 空查询带过滤", len(r.hits) == 2, str(len(r.hits)))
    check("fusion 每条都有人脸", all((h.face_ratio or 0) > 0 for h in r.hits))


def test_service(home: Path) -> None:
    print("\n[6] 服务层序列化与 facets")
    settings = Settings(home=home, location=str(home))
    report = library_service.search_hits(
        "", settings, n=10, shot_sizes=["近景"], media_ids=[], has_face=True)
    check("服务层过滤生效", len(report["hits"]) == 1, str(len(report["hits"])))
    hit = report["hits"][0]
    check("响应含 shotSize", hit.get("shotSize") == "近景", str(hit.get("shotSize")))
    check("响应含 faceRatio", isinstance(hit.get("faceRatio"), float),
          str(hit.get("faceRatio")))
    check("回显过滤条件", report["filters"] == {"shotSizes": ["近景"],
                                          "mediaIds": [], "hasFace": True},
          str(report["filters"]))

    f = library_service.facets(settings)
    check("facets 总数 5", f["total"] == 5, str(f["total"]))
    check("facets 景别分布", {s["shotSize"]: s["count"] for s in f["shotSizes"]}
          == {"全景": 1, "近景": 1, "中景": 1, "特写": 1, "": 1},
          str(f["shotSizes"]))
    check("facets 素材 2 个", len(f["media"]) == 2, str(len(f["media"])))
    check("facets 人脸数 2", f["faces"] == 2, str(f["faces"]))


def test_wiring() -> None:
    print("\n[7] HTTP 与前端接线")
    app = (ROOT / "agentcut" / "server" / "app.py").read_text(encoding="utf-8")
    check("API 支持 shot_sizes", "shot_sizes: str = \"\"" in app)
    check("API 支持 media_ids", "media_ids: str = \"\"" in app)
    check("API 支持 has_face", "has_face: bool | None = None" in app)
    check("新增 facets 路由", "/api/library/facets" in app)
    api_ts = (ROOT / "web" / "src" / "api.ts").read_text(encoding="utf-8")
    check("前端传 shot_sizes", "params.set(\"shot_sizes\"" in api_ts)
    check("前端传 media_ids", "params.set(\"media_ids\"" in api_ts)
    check("前端传 has_face", "params.set(\"has_face\"" in api_ts)
    view = (ROOT / "web" / "src" / "views" / "LibraryView.tsx").read_text(
        encoding="utf-8")
    check("素材库有景别筛选", "SIZE_OPTIONS" in view and "toggleSize" in view)
    check("素材库有人物开关", "有人物" in view)
    check("素材库有场景下拉", "全部素材 / 场景" in view)
    cli = (ROOT / "agentcut" / "cli.py").read_text(encoding="utf-8")
    check("CLI 支持 --shot-size", "--shot-size" in cli)
    check("CLI 支持 --media", '"--media"' in cli)
    check("CLI 支持 --faces", '"--faces"' in cli)


def test_migration() -> None:
    print("\n[8] 老库迁移补 face_ratio")
    with tempfile.TemporaryDirectory(prefix="agentcut-filter-") as tmp:
        home = Path(tmp)
        conn = sqlite3.connect(str(home / "library.db"))
        conn.execute(
            "CREATE TABLE shots (id INTEGER PRIMARY KEY, media_id INTEGER, "
            "idx INTEGER, t_in REAL, t_out REAL, duration REAL, "
            "keyframe_path TEXT, transcript TEXT, embedding BLOB, "
            "scene_score REAL, shot_size TEXT)")
        conn.execute(
            "CREATE TABLE media (id INTEGER PRIMARY KEY, path TEXT UNIQUE, "
            "basename TEXT)")
        conn.commit()
        conn.close()
        conn = db.connect(home)
        try:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(shots)")}
        finally:
            conn.close()
        check("face_ratio 已补齐", "face_ratio" in cols, str(sorted(cols)))


def main() -> None:
    test_filters_dataclass()
    test_migration()
    with tempfile.TemporaryDirectory(prefix="agentcut-filter-") as tmp:
        home = Path(tmp)
        seeded = seed(home)
        test_keyword(home, seeded["shots"])
        test_embedding(home)
        test_visual(home)
        test_retrieval(home)
        test_service(home)
    test_wiring()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
