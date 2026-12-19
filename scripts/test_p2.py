"""P2 视觉检索回归测试：SQLite 向量表、余弦检索、RRF 融合、指标。

    python scripts/test_p2.py

不依赖网络与模型：向量用手写 float32 写入，检索只做余弦。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.library import db, retrieval, visual  # noqa: E402
from agentcut.library.search import ShotHit  # noqa: E402
from agentcut.eval.dataset import load_queries  # noqa: E402
from agentcut.eval.metrics import (  # noqa: E402
    mrr, ndcg_at_k, recall_at_k, spearman,
)


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def _seed(home: Path) -> None:
    conn = db.connect(home)
    try:
        cur = conn.execute(
            "INSERT INTO media (path, basename, duration) VALUES (?,?,?)",
            (str(home / "a.mp4"), "a.mp4", 10.0))
        media_id = cur.lastrowid
        ids = []
        for i in range(3):
            cur = conn.execute(
                "INSERT INTO shots (media_id, idx, t_in, t_out, duration, "
                "keyframe_path, transcript) VALUES (?,?,?,?,?,?,?)",
                (media_id, i, i, i + 1, 1.0, f"thumbnails/a/{i}.jpg",
                 f"台词{i}"))
            ids.append(cur.lastrowid)
        vecs = [
            np.array([1.0, 0.0, 0.0], dtype=np.float32),
            np.array([0.0, 1.0, 0.0], dtype=np.float32),
            np.array([0.0, 0.0, 1.0], dtype=np.float32),
        ]
        for sid, v in zip(ids, vecs):
            conn.execute(
                "INSERT INTO shot_vectors (shot_id, model, frame, dim, vector) "
                "VALUES (?,?,?,?,?)",
                (sid, visual.current_model(), "agg", int(v.size), v.tobytes()))
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    print("[1] 指标")
    check("Recall@2", recall_at_k([1, 2, 3], {2, 4}, 2) == 0.5)
    check("MRR", abs(mrr([1, 2, 3], {3}) - 1 / 3) < 1e-9)
    check("nDCG 完全排序", abs(ndcg_at_k([1, 2], {1: 3, 2: 2}, 2) - 1.0) < 1e-9)
    check("Spearman 完全正相关", abs(spearman([1, 2, 3], [2, 4, 6]) - 1.0) < 1e-9)

    print("[2] 查询数据加载")
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p2-"))
    qpath = tmp / "q.jsonl"
    qpath.write_text(json.dumps({
        "queryId": "q1", "text": "测试", "relevantShots": [1],
        "graded": {"1": 3}, "split": "dev"}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    qs = load_queries(qpath, split="dev")
    check("读到 1 条查询", len(qs) == 1 and qs[0].relevant == {1})

    print("[3] 向量表与余弦检索")
    home = tmp / ".agentcut"
    _seed(home)
    stats = visual.stats(home)
    check("3 个镜头有聚合向量", stats["shots"] == 3, str(stats))
    hits = visual.search(np.array([0.0, 1.0, 0.0], dtype=np.float32),
                         home, n=3)
    check("余弦命中第二条", len(hits) == 3 and hits[0].shot_id == 2, str(hits))
    check("相似度接近 1", abs(hits[0].score - 1.0) < 1e-6)

    print("[4] RRF 融合")
    a = ShotHit(1, 1, "a", "a", 0, 1, 1, None, None, 1.0)
    b = ShotHit(1, 2, "a", "a", 1, 2, 1, None, None, 0.9)
    c = ShotHit(1, 3, "a", "a", 2, 3, 1, None, None, 0.8)
    merged = retrieval._rrf({"text": [a, b], "visual": [b, c]}, n=3)
    check("融合第一条为 b", merged[0].shot_id == 2)
    check("b 有两路分数", set(merged[0].scores) == {"text", "visual"})
    check("融合结果 3 条", len(merged) == 3)

    print("[5] 视觉分进入 rank")
    from agentcut import rank
    check("权重含 visual", "visual" in rank.DEFAULT_WEIGHTS)
    check("权重和为 1", abs(sum(rank.DEFAULT_WEIGHTS.values()) - 1.0) < 1e-9)
    hybrid = ShotHit(1, 2, "a", "a", 1, 2, 1, None, None, 0.5,
                     {"text": 0.6, "visual": 0.9})
    scored = rank.score_candidate(
        hybrid, {"license": "owned", "shot_size": "中景", "quality": 0.8,
                 "width": 1920, "height": 1080},
        {"duration": 2, "shotSize": "中景"}, {"width": 1920, "height": 1080})
    check("视觉分进入 parts", abs(scored.parts["visual"] - 0.9) < 1e-9)
    check("语义分用文本路", abs(scored.parts["semantic"] - 0.6) < 1e-9)

    print("[6] HTTP 检索模式")
    from fastapi.testclient import TestClient
    from agentcut.server.app import create_app
    from agentcut.services.config import Settings

    settings = Settings(concat_bin="", home=home, location=str(tmp))
    client = TestClient(create_app(settings=settings))
    stats_api = client.get("/api/library/visual").json()
    check("视觉统计可读", stats_api["shots"] == 3, str(stats_api))
    body = client.get("/api/library/search", params={
        "q": "台词1", "n": 2, "mode": "keyword"}).json()
    check("API 返回模式", body["mode"] == "keyword", str(body.get("mode")))

    print("[7] 标注工具")
    from agentcut.eval import annotate

    ann_dir = tmp / "annotations"
    ann_dir.mkdir()
    orig_dir = annotate.annotations_dir
    annotate.annotations_dir = lambda: ann_dir
    try:
        good = {
            "aesthetic": 4, "shotSize": "近景", "technical": 4,
            "usability": "usable",
            "motion": {"type": "固定", "intensity": 0},
            "continuity": {"screenDirection": "朝向镜头", "eyeline": "中",
                           "setting": "室内", "lighting": "人工光"},
            "content": ["单人", "口播"], "note": "测试",
        }
        records = [
            {"shotId": 1, "annotations": dict(good), "annotator": "A"},
            {"shotId": 2, "annotations": dict(good), "annotator": "A"},
        ]
        (ann_dir / "shots.A.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
            encoding="utf-8")
        p = annotate.progress(annotate.load(ann_dir / "shots.A.jsonl"))
        check("标注进度 2/2", p["complete"] == 2, str(p))
        check("标注校验通过", annotate.validate(records) == [])

        annotate.save(ann_dir / "shots.A.jsonl", 1,
                      {"aesthetic": 5}, annotator="A")
        check("保存后更新", annotate.load(ann_dir / "shots.A.jsonl")[0]
              ["annotations"]["aesthetic"] == 5)

        b_records = annotate.load(ann_dir / "shots.A.jsonl")
        for r in b_records:
            r["annotator"] = "B"
        (ann_dir / "shots.B.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in b_records) + "\n",
            encoding="utf-8")
        agree = annotate.agreement(ann_dir / "shots.A.jsonl",
                                   ann_dir / "shots.B.jsonl")
        check("一致性有重叠", agree["overlap"] == 2, str(agree))
        check("景别 κ 为 1", agree["fields"]["shotSize"]["kappa"] == 1.0)
        check("审美 ICC 为 1", abs(agree["fields"]["aesthetic"]["icc"] - 1.0) < 1e-6)

        page = client.get("/annotate")
        check("标注页面可访问", page.status_code == 200)
        data = client.get("/api/annotate/file",
                          params={"name": "shots.A.jsonl"}).json()
        check("标注 API 返回 2 条", len(data["shots"]) == 2)
        saved = client.post("/api/annotate/save", json={
            "file": "shots.A.jsonl", "annotator": "A",
            "shotId": 1, "annotations": {"note": "API 保存"}}).json()
        check("标注 API 保存", saved["progress"]["total"] == 2)
    finally:
        annotate.annotations_dir = orig_dir

    print("\n全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
