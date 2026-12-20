"""素材库服务：探测、索引、检索、镜头卡。

所有函数返回可直接 JSON 序列化的 dict，CLI 与 HTTP 共用。
"""

from __future__ import annotations

import os
from pathlib import Path

from ..library import cards as cards_mod
from ..library import db as libdb
from ..library import embed, indexer, retrieval, search, visual
from .config import Settings


def doctor(settings: Settings) -> dict:
    with settings.adapter() as a:
        info = a.call("concat_version", {})
        tools = a.list_tools()
    mcp = info.get("mcp") or {}
    writes = [p[4:] if p.startswith("\\\\?\\") else p
              for p in mcp.get("writesUnder", [])]
    return {
        "concat": info.get("concat"),
        "apiVersion": info.get("apiVersion"),
        "mcpMode": mcp.get("mode"),
        "writesUnder": writes,
        "tools": len(tools),
        "binary": settings.concat_bin,
    }


def probe(settings: Settings, file: str) -> dict:
    with settings.adapter() as a:
        return a.probe(file)


def stats(settings: Settings) -> dict:
    home = settings.library_home()
    s = indexer.stats(home)
    return {
        "home": str(home),
        "db": str(libdb.db_path(home)),
        "media": s["media"],
        "shots": s["shots"],
        "mediaSeconds": s["media_seconds"],
    }


def index(source: str, settings: Settings, threshold: float = 27.0,
          min_len: int = 15, reindex: bool = False,
          asr: bool = True, asr_model: str = "base",
          asr_lang: str | None = None, do_embed: bool = True,
          log=print) -> dict:
    home = settings.library_home()
    report = indexer.index_folder(
        source, home_dir=home, concat_bin=settings.concat_bin,
        threshold=threshold, min_scene_len=min_len,
        reindex=reindex, do_asr=asr, asr_model=asr_model,
        asr_lang=asr_lang, do_embed=do_embed, log=log,
    )
    return {
        "source": source,
        "home": str(home),
        "scanned": report.scanned,
        "indexed": report.indexed,
        "skipped": report.skipped,
        "failed": report.failed,
    }


def search_hits(query: str, settings: Settings, n: int = 10,
                semantic: bool = True, mode: str = "auto",
                shot_sizes: list[str] | None = None,
                media_ids: list[int] | None = None,
                has_face: bool | None = None) -> dict:
    """多路检索。mode=auto 时：视觉索引存在则融合，否则文本+关键词。

    shot_sizes / media_ids / has_face 是结构化过滤，在三路检索里都生效，
    只收窄候选集，不改变排序打分。
    """
    home = settings.library_home()
    if not semantic and mode == "auto":
        mode = "keyword"
    filters = search.Filters.build(shot_sizes, media_ids, has_face)
    result = retrieval.retrieve(query or "", home, n=n, mode=mode,
                                filters=filters)
    return {
        "query": query,
        "mode": result.mode,
        "routes": result.routes,
        "degraded": result.degraded,
        "filters": {
            "shotSizes": list(filters.shot_sizes) if filters else [],
            "mediaIds": list(filters.media_ids) if filters else [],
            "hasFace": filters.has_face if filters else None,
        },
        "hits": [_hit(h) for h in result.hits],
    }


def facets(settings: Settings) -> dict:
    """检索过滤器的可选项：景别分布、素材（场景）列表、有人脸的镜头数。"""
    home = settings.library_home()
    conn = libdb.connect(home)
    try:
        sizes = conn.execute(
            "SELECT COALESCE(shot_size,'未算') s, COUNT(*) n FROM shots "
            "GROUP BY s ORDER BY n DESC"
        ).fetchall()
        media = conn.execute(
            "SELECT id, basename, shot_count FROM media ORDER BY basename"
        ).fetchall()
        faces = conn.execute(
            "SELECT COUNT(*) n FROM shots WHERE COALESCE(face_ratio,0) >= ?",
            (search.FACE_EPS,),
        ).fetchone()["n"]
        total = conn.execute("SELECT COUNT(*) n FROM shots").fetchone()["n"]
    finally:
        conn.close()
    return {
        "total": total,
        "shotSizes": [{"shotSize": r["s"], "count": r["n"]} for r in sizes],
        "media": [{"mediaId": r["id"], "basename": r["basename"],
                   "shotCount": r["shot_count"]} for r in media],
        "faces": faces,
    }


def visual_index(settings: Settings, force: bool = False,
                 media_id: int | None = None, log=print) -> dict:
    """为镜头补建 SigLIP2 视觉向量，返回统计。"""
    return visual.ensure_index(settings.library_home(), media_id=media_id,
                               force=force, log=log)


def visual_stats(settings: Settings) -> dict:
    return visual.stats(settings.library_home())


def embed_library(settings: Settings, log=print) -> dict:
    """补齐缺失的文本向量（BGE），不重建索引。"""
    return embed.embed_missing(settings.library_home(), log=log)


def _hit(h: search.ShotHit) -> dict:
    return {
        "mediaId": h.media_id,
        "shotId": h.shot_id,
        "path": h.path,
        "basename": h.basename,
        "tIn": round(h.t_in, 3),
        "tOut": round(h.t_out, 3),
        "duration": round(h.duration, 3),
        "keyframe": h.keyframe,
        "transcript": h.transcript,
        "score": round(h.score, 4),
        "scores": h.scores or {},
        "shotSize": h.shot_size or None,
        "faceRatio": h.face_ratio,
    }


def cards(settings: Settings, refresh: bool = False, log=print) -> dict:
    home = settings.library_home()
    if refresh:
        cards_mod.refresh(home, log=log)
    else:
        cards_mod.ensure(home, log=log)
    conn = libdb.connect(home)
    try:
        rows = conn.execute(
            "SELECT COALESCE(shot_size,'未算') s, COUNT(*) n, "
            "AVG(quality) q FROM shots GROUP BY s ORDER BY n DESC"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) n FROM shots").fetchone()["n"]
    finally:
        conn.close()
    return {
        "total": total,
        "sizes": [{"shotSize": r["s"], "count": r["n"],
                   "avgQuality": round(r["q"] or 0, 3)} for r in rows],
    }


def _norm_path(value: str | Path) -> str:
    """绝对化 + 大小写归一，用于 Windows 上的路径比较。"""
    return os.path.normcase(os.path.abspath(str(value)))


def _under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + os.sep)


def allowed_media(path: str | Path, settings: Settings) -> bool:
    """只允许读取素材库已登记的文件，或素材库/导出目录内的文件。

    预览接口不接受任意本地路径，避免把服务变成文件读取器。

    同一文件可能有两套字符串：登记时用的是用户给的路径，而 `resolve()`
    会跟随 junction / 符号链接（例如把 `~/.trae-cn` 链到其他盘）。因此
    原始路径与解析后的路径都要与「根目录 + media 表」比一遍，否则已登记
    的素材会被误判成 403。
    """
    from . import project as project_service

    raw = os.path.abspath(str(path))
    resolved = str(Path(raw).resolve())
    variants = {raw, resolved, _norm_path(raw), _norm_path(resolved)}

    home = settings.library_home()
    root_paths = [Path(home), Path(settings.location)]
    # 导入工程时登记过的素材根目录（media-roots.json）。
    root_paths += list(project_service.load_media_roots(home))
    for root in root_paths:
        for base in {str(root), str(Path(root).resolve())}:
            parent = _norm_path(base)
            if any(_under(v, parent) for v in (_norm_path(raw),
                                               _norm_path(resolved))):
                return True

    conn = libdb.connect(home)
    try:
        for value in variants:
            row = conn.execute(
                "SELECT 1 FROM media WHERE path = ?", (value,)).fetchone()
            if row is not None:
                return True
        return False
    finally:
        conn.close()
