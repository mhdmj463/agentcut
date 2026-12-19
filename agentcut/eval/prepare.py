"""评测准备：抽样镜头、生成标注模板、生成弱标签冒烟查询。

产出都落在 <workspace>/eval/annotations/：
  · shots.todo.jsonl      待人工标注的镜头（rubric 字段留空）
  · contact_sheet.html    联系表，直接打开即可看图打分
  · smoke_queries.jsonl   用现有转写生成的弱标签查询，仅用于跑通链路
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from ..library import db


def eval_dir() -> Path:
    # 本文件：<workspace>/agentcut/eval/prepare.py → 上两级是 workspace
    return Path(__file__).resolve().parents[2] / "eval"


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8")
    return path


def _evenly(items: list, limit: int) -> list:
    if limit <= 0 or len(items) <= limit:
        return items
    step = len(items) / float(limit)
    return [items[min(len(items) - 1, int(i * step))] for i in range(limit)]


def sample_shots(home_dir: Path | None, limit: int = 50) -> list[dict]:
    home_p = db.home(home_dir)
    conn = db.connect(home_dir)
    try:
        rows = conn.execute(
            """SELECT s.id, s.idx, s.media_id, s.t_in, s.t_out, s.keyframe_path,
                      s.shot_size, s.quality, m.basename
               FROM shots s JOIN media m ON m.id = s.media_id
               WHERE s.keyframe_path IS NOT NULL
               ORDER BY s.media_id, s.idx"""
        ).fetchall()
    finally:
        conn.close()

    records = []
    for r in _evenly(list(rows), limit):
        kf = home_p / r["keyframe_path"]
        records.append({
            "shotId": r["id"],
            "projectId": f"m{r['media_id']}",
            "media": r["basename"],
            "tIn": round(r["t_in"], 3),
            "tOut": round(r["t_out"], 3),
            "keyframe": kf.resolve().as_uri() if kf.exists() else None,
            "auto": {
                "shotSize": r["shot_size"],
                "quality": r["quality"],
            },
            "annotations": {
                "relevance": None,
                "aesthetic": None,
                "shotSize": None,
                "motion": {"type": None, "intensity": None},
                "technical": None,
                "usability": None,
                "continuity": {
                    "screenDirection": None, "eyeline": None,
                    "setting": None, "lighting": None,
                },
                "content": [],
                "note": "",
            },
            "annotator": None,
            "version": "v1",
        })
    return records


def write_contact_sheet(records: list[dict], path: Path) -> Path:
    cards = []
    for r in records:
        src = html.escape(r.get("keyframe") or "")
        img = (f'<img loading="lazy" src="{src}" alt="{r["shotId"]}">'
               if src else '<div class="noimg">无关键帧</div>')
        cards.append(f"""
        <figure>
          {img}
          <figcaption>
            <b>#{r['shotId']}</b> · {html.escape(str(r.get('projectId', '')))}<br>
            <span>{r['tIn']:.2f}–{r['tOut']:.2f}s · {html.escape(str(r['media']))}</span>
          </figcaption>
        </figure>""")
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>AgentCut 镜头标注联系表</title>
<style>
  body {{ background:#111; color:#eee; font:14px/1.5 system-ui, sans-serif; margin:24px; }}
  h1 {{ font-size:20px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:14px; }}
  figure {{ margin:0; background:#1c1c1c; border:1px solid #333; border-radius:8px; overflow:hidden; }}
  img {{ width:100%; height:150px; object-fit:cover; display:block; background:#000; }}
  .noimg {{ height:150px; display:flex; align-items:center; justify-content:center; color:#777; }}
  figcaption {{ padding:8px 10px; font-size:12px; color:#bbb; }}
  b {{ color:#fff; }}
</style></head><body>
<h1>镜头标注联系表 · {len(records)} 个镜头</h1>
<p>对照 rubric 在 shots.todo.jsonl 中填写：relevance(0–3)、aesthetic(1–5)、
shotSize、motion、technical、usability、continuity、content。</p>
<div class="grid">{''.join(cards)}</div>
</body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path


def build_smoke_queries(home_dir: Path | None, limit: int = 30) -> list[dict]:
    """用已有转写生成弱标签查询：同一转写的所有镜头都算相关。

    只用于验证「文本 / 视觉 / 融合」链路是否跑通，不能当作真实评测结论。
    """
    conn = db.connect(home_dir)
    try:
        rows = conn.execute(
            """SELECT id, transcript FROM shots
               WHERE transcript IS NOT NULL AND LENGTH(TRIM(transcript)) >= 6
               ORDER BY id"""
        ).fetchall()
    finally:
        conn.close()

    groups: dict[str, list[int]] = {}
    for r in rows:
        groups.setdefault(r["transcript"].strip(), []).append(r["id"])

    queries = []
    for i, (text, ids) in enumerate(groups.items(), 1):
        if len(queries) >= limit:
            break
        queries.append({
            "queryId": f"smoke_{i:03d}",
            "type": "transcript",
            "text": text,
            "relevantShots": ids,
            "graded": {str(i): 3 for i in ids},
            "split": "smoke",
            "note": "弱标签：查询来自镜头转写，仅用于冒烟",
        })
    return queries


def run_prepare(home_dir: Path | None, limit: int = 50,
                out_dir: Path | None = None) -> dict:
    out = out_dir or eval_dir() / "annotations"
    records = sample_shots(home_dir, limit)
    shots_path = _write_jsonl(out / "shots.todo.jsonl", records)
    sheet_path = write_contact_sheet(records, out / "contact_sheet.html")
    return {"shots": len(records), "shotsPath": str(shots_path),
            "sheetPath": str(sheet_path)}


def run_smoke(home_dir: Path | None, limit: int = 30,
              out_dir: Path | None = None) -> dict:
    out = out_dir or eval_dir() / "annotations"
    queries = build_smoke_queries(home_dir, limit)
    path = _write_jsonl(out / "smoke_queries.jsonl", queries)
    return {"queries": len(queries), "path": str(path)}
