"""E4-4 时间线装配：检索意图 + 重排候选 → 可渲染的 IR。

规则：
  · 按时长填充：镜头够长就居中截取，不够长就整段用掉并把单元缩短；
  · 避免跳切：同一素材 + 同一景别的相邻安排会被跳过，除非别无选择；
  · 优先未用镜头，但不硬性排除：单源素材只有一个镜头时，允许复用同一
    shot 的不同时间窗继续装配，否则会被迫切到无关素材；
  · 缺口显式降级：找不到匹配素材时复用空镜并在报告里写清原因；
  · 越轴只提示不阻断：同场景下景别从特写跳到全景时给出 warning。

产物是 IR（可直接交给 executor.build）与装配报告 JSON。
"""

from __future__ import annotations

from dataclasses import dataclass

from . import rank
from .cut.pipeline import read_words
from .cut.planner import STYLES, KeepRange, caption_lines
from .library import cards, db as libdb, search

MIN_CLIP = 1.0          # 短于这个时长的片段不参与装配
WINDOW_STEP = 0.5       # 复用镜头时，寻找新时间窗的步长
REUSE_MARGIN = 0.15     # 复用候选比未用候选高出多少才放弃多样性
MIN_WORD_DENSITY = 1.0  # 每秒至少这么多词才算转写有效，否则不出字幕


class AssemblyError(RuntimeError):
    pass


def _pick_window(t_in: float, t_out: float, take: float,
                 occupied: list[tuple[float, float]]) -> float | None:
    """在 [t_in, t_out] 里找一段长度 take、不与 occupied 重叠的窗口。"""
    if t_out - t_in < take:
        return None
    center = (t_in + t_out - take) / 2
    starts = [center, t_in, t_out - take]
    starts += [t_in + k * WINDOW_STEP for k in range(
        int((t_out - t_in - take) / WINDOW_STEP) + 1)]
    for s in starts:
        if s < t_in - 1e-6 or s + take > t_out + 1e-6:
            continue
        if all(s + take <= a + 1e-3 or s >= b - 1e-3 for a, b in occupied):
            return round(s, 3)
    return None


def _all_shots(home_dir, limit: int = 500) -> list[search.ShotHit]:
    hits = search.keyword_search("", home_dir, n=limit)
    return hits


@dataclass
class Placement:
    unit: dict
    ranked: rank.RankedShot | None
    hit: search.ShotHit
    meta: dict
    src_in: float
    src_out: float
    tl_in: float
    degraded: str = ""
    reused: bool = False

    @property
    def duration(self) -> float:
        return self.src_out - self.src_in


def assemble(plan_doc: dict, home_dir=None, name: str = "script-cut",
             no_semantic: bool = False, weights: dict | None = None,
             n: int = 12, with_captions: bool = True,
             caption_style: str = "lecture",
             log=None) -> tuple[dict, dict]:
    project = plan_doc.get("project") or {"width": 1920, "height": 1080, "fps": 30}
    fps = int(project.get("fps", 30))
    units = plan_doc.get("units", [])
    if not units:
        raise AssemblyError("query_plan 没有语义单元")

    cards.ensure(home_dir, log=log)
    fallback_pool = _all_shots(home_dir)
    if not fallback_pool:
        raise AssemblyError("素材库为空：先运行 agentcut index <目录>")

    all_meta = cards.cards_for([h.shot_id for h in fallback_pool], home_dir)
    used_shots: set[int] = set()
    used_media: set[int] = set()
    used_windows: dict[int, list[tuple[float, float]]] = {}
    placements: list[Placement] = []
    cursor = 0.0

    for q in units:
        want = float(q.get("duration", 3.0))
        candidates = rank.rank_unit(
            q, home_dir=home_dir, project=project, n=n, top=n,
            weights=weights, used_shots=used_shots, used_media=used_media,
            no_semantic=no_semantic, log=log,
        )
        # 先收集时间窗还放得下的候选（含已用镜头：复用要换窗口）
        usable = []
        for r in candidates:
            take = min(want, r.hit.duration)
            if take < MIN_CLIP:
                continue
            if _pick_window(r.hit.t_in, r.hit.t_out, take,
                            used_windows.get(r.hit.shot_id, [])) is None:
                continue
            usable.append(r)
        chosen: rank.RankedShot | None = None
        unused = next((r for r in usable if r.hit.shot_id not in used_shots), None)
        # 未用镜头优先；只有复用候选明显更好（单源素材）时才复用同一 shot
        if usable and (unused is None
                       or usable[0].total > unused.total + REUSE_MARGIN):
            chosen = usable[0]
        elif unused is not None:
            chosen = unused
        degraded = ""
        if chosen is None:
            chosen, degraded = _degrade(
                q, want, fallback_pool, all_meta, used_shots, used_windows)
            if chosen is None:
                raise AssemblyError(
                    f"单元 {q['unitId']} 找不到任何可用镜头（素材库过小）")

        hit, meta = chosen.hit, chosen.meta
        take = min(want, hit.duration)
        if take < MIN_CLIP:
            take = min(hit.duration, MIN_CLIP)
        window = _pick_window(hit.t_in, hit.t_out, take,
                              used_windows.get(hit.shot_id, []))
        if window is None:
            # 时间窗用尽：缩短到能放下为止
            take = min(take, max(MIN_CLIP, hit.duration / 2))
            window = _pick_window(hit.t_in, hit.t_out, take,
                                  used_windows.get(hit.shot_id, []))
        if window is None:
            raise AssemblyError(f"镜头 {hit.shot_id} 没有可用时间窗")

        reused = hit.shot_id in used_shots
        used_windows.setdefault(hit.shot_id, []).append((window, window + take))
        used_shots.add(hit.shot_id)
        used_media.add(hit.media_id)
        placements.append(Placement(
            unit=q, ranked=chosen, hit=hit, meta=meta,
            src_in=round(window, 3), src_out=round(window + take, 3),
            tl_in=round(cursor, 3), degraded=degraded, reused=reused,
        ))
        cursor += take
        if want - take > 0.5 and not degraded:
            degraded = f"镜头偏短，单元由 {want:.1f}s 缩为 {take:.1f}s"
            placements[-1].degraded = degraded

    # ---------------------------------------------------------- IR 组装
    media_ids: dict[str, str] = {}
    media_list = []
    clips = []
    for i, p in enumerate(placements):
        path = p.hit.path
        if path not in media_ids:
            mid = f"m{len(media_ids) + 1}"
            media_ids[path] = mid
            media_list.append({"id": mid, "path": path})
        origin = {
            "unit": p.unit["unitId"],
            "text": p.unit.get("text", ""),
            "shotId": p.hit.shot_id,
            "shotSize": p.meta.get("shot_size"),
            "scene": p.unit.get("scene"),
            "degraded": p.degraded or None,
            "reason": p.degraded or (p.ranked.reason if p.ranked else "缺口降级"),
        }
        clips.append({
            "media": media_ids[path], "track": "v1",
            "srcIn": p.src_in, "srcOut": p.src_out,
            "tlIn": p.tl_in, "speed": 1.0,
            "origin": origin, "locked": False,
        })

    # ---------------------------------------------------------- 字幕
    # 复用 E3 的字幕逻辑：取素材原声在片段区间内的词级时间戳，映射到时间线。
    # 没有转写的素材片段就没有字幕，不拿脚本文字硬凑。
    preset = STYLES.get(caption_style) or STYLES["lecture"]
    # 竖屏画布窄，16 字一行会被渲染器二次折行，收紧到 10 字
    max_chars = preset["max_chars"]
    if int(project.get("height", 1080)) > int(project.get("width", 1920)):
        max_chars = min(max_chars, 10)
    captions: list[dict] = []
    if with_captions:
        conn = libdb.connect(home_dir)
        try:
            word_cache = {mid: read_words(conn, mid)
                          for mid in {p.hit.media_id for p in placements}}
        finally:
            conn.close()
        for p in placements:
            ws = word_cache.get(p.hit.media_id) or []
            if not ws:
                continue
            inside = [w for w in ws
                      if w.end > p.src_in and w.start < p.src_out]
            # 转写密度过低说明旁白没被识别出来（音乐盖住人声），
            # 硬生成只会得到「运运运」这种乱码字幕，不如不给
            if len(inside) / max(p.duration, 0.1) < MIN_WORD_DENSITY:
                continue
            lines = caption_lines(
                ws, KeepRange(p.src_in, p.src_out), p.tl_in,
                max_chars=max_chars)
            captions.extend(line for line in lines
                            if not _garbage_caption(line["text"]))

    plan = {
        "version": "0.1",
        "project": {"name": name, "fps": fps,
                    "width": int(project.get("width", 1920)),
                    "height": int(project.get("height", 1080))},
        "media": media_list,
        "tracks": [{"id": "v1", "kind": "video"}],
        "clips": clips,
        "captions": captions,
        "captionStyle": {
            "offsetY": preset["caption_offset_y"],
            "style": preset["caption_style"],
        },
    }

    report = _report(plan_doc, placements, cursor)
    return plan, report


def _garbage_caption(text: str) -> bool:
    """乱码行过滤：「运运运」这类单字重复不是有效字幕。"""
    t = text.strip("，。！？、,. ")
    if len(t) < 2:
        return True
    most = max(t.count(ch) for ch in set(t))
    return most / len(t) > 0.6


def _degrade(q, want, pool, all_meta, used_shots, used_windows):
    """缺口降级：优先同场景未用镜头，其次任意未用，最后复用不同时间窗。"""
    scene = q.get("scene") or ""
    preferred = [h for h in pool if scene and scene in (h.basename or "")]
    ordered = preferred + [h for h in pool if h not in preferred]
    for h in ordered:
        if h.shot_id in used_shots:
            continue
        take = min(want, h.duration)
        if take < MIN_CLIP:
            continue
        w = _pick_window(h.t_in, h.t_out, take, used_windows.get(h.shot_id, []))
        if w is None:
            continue
        return (rank.RankedShot(h, 0.0, {}, all_meta.get(h.shot_id, {})),
                "无匹配素材：复用库内空镜（未用镜头）")
    # 所有镜头都用过了：换成不同时间窗
    for h in sorted(pool, key=lambda x: x.duration, reverse=True):
        take = min(want, h.duration / 2, h.duration)
        if take < MIN_CLIP:
            continue
        w = _pick_window(h.t_in, h.t_out, take, used_windows.get(h.shot_id, []))
        if w is None:
            continue
        return (rank.RankedShot(h, 0.0, {}, all_meta.get(h.shot_id, {})),
                "无匹配素材：复用已用镜头（不同时间窗）")
    return None, ""


def _report(plan_doc: dict, placements: list[Placement],
            duration: float) -> dict:
    warnings = []
    for a, b in zip(placements, placements[1:]):
        sa, sb = a.meta.get("shot_size"), b.meta.get("shot_size")
        # 跳切：同素材、同景别，而且源时间几乎相接（同一机位连续剪）
        if sa and sa == sb and a.hit.media_id == b.hit.media_id \
                and abs(b.src_in - a.src_out) <= 1.0:
            warnings.append({
                "kind": "jump_cut", "unitId": b.unit["unitId"],
                "detail": f"与上一段同为「{sa}」且源时间相接，可能像跳切",
            })
        scenes = {a.unit.get("scene"), b.unit.get("scene")}
        if len(scenes) == 1 and None not in scenes and sa != sb \
                and {sa, sb} == {"特写", "全景"} \
                and a.hit.media_id != b.hit.media_id:
            warnings.append({
                "kind": "axis", "unitId": b.unit["unitId"],
                "detail": f"同场景「{scenes.pop()}」内景别从 {sa} 跳到 {sb}，"
                          f"注意越轴",
            })

    rows = []
    for p in placements:
        rows.append({
            "unitId": p.unit["unitId"],
            "text": p.unit.get("text", ""),
            "shotId": p.hit.shot_id,
            "basename": p.hit.basename,
            "srcIn": p.src_in, "srcOut": p.src_out,
            "tlIn": p.tl_in, "tlOut": round(p.tl_in + p.duration, 3),
            "shotSize": p.meta.get("shot_size"),
            "total": round(p.ranked.total, 3) if p.ranked else 0.0,
            "reused": p.reused,
            "degraded": p.degraded or None,
        })
    degraded = [r for r in rows if r["degraded"]]
    return {
        "version": "0.1",
        "kind": "assembly_report",
        "duration": round(duration, 3),
        "project": plan_doc.get("project", {}),
        "stats": {
            "units": len(rows),
            "matched": len(rows) - len(degraded),
            "degraded": len(degraded),
            "reused": sum(1 for r in rows if r["reused"]),
        },
        "warnings": warnings,
        "units": rows,
    }
