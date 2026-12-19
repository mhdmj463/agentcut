"""E4-7 局部重生成。

只重跑指定语义单元的检索与装配，其余片段原样保留。
关键约束：**不改动其他区间的时间码**。做法是新片段必须精确占用原槽位
（tlIn / tlOut 都不变）：
  · 候选够长 → 居中截取槽位长度；
  · 候选偏短 → 用降速把时长补到槽位长度（报告里写明速度）。
锁定片段默认拒绝重生成，只给出建议候选。
"""

from __future__ import annotations

import copy

from . import rank
from .library import cards, search


class RegenError(RuntimeError):
    pass


class LockedConflict(RegenError):
    def __init__(self, message: str, suggestion: rank.RankedShot | None = None):
        super().__init__(message)
        self.suggestion = suggestion


def _duration(clip: dict) -> float:
    return (float(clip["srcOut"]) - float(clip["srcIn"])) / float(
        clip.get("speed", 1.0))


def _query_unit(query_plan: dict, unit: int) -> dict:
    for q in query_plan.get("units", []):
        if q.get("unitId") == unit:
            return q
    raise RegenError(f"query_plan 中没有单元 {unit}")


def _candidates(q: dict, doc: dict, idx: int, home_dir, project: dict,
                n: int, weights, no_semantic: bool) -> list[rank.RankedShot]:
    used = {
        (c.get("origin") or {}).get("shotId")
        for i, c in enumerate(doc["clips"]) if i != idx
    }
    used.discard(None)
    ranked = rank.rank_unit(q, home_dir=home_dir, project=project, n=n, top=n,
                            weights=weights, used_shots=used,
                            no_semantic=no_semantic)
    # 召回候选可能都被其他片段占用，补一轮全库排序兜底
    pool = search.keyword_search("", home_dir, n=500)
    metas = cards.cards_for([h.shot_id for h in pool], home_dir)
    extra = rank.rank_candidates(pool, q, metas, project, weights,
                                 used_shots=used, top=len(pool))
    seen = {r.hit.shot_id for r in ranked}
    return ranked + [r for r in extra if r.hit.shot_id not in seen]


def _fit_update(doc: dict, clip: dict, r: rank.RankedShot,
                slot: float) -> dict | None:
    """把候选塞进固定槽位，返回更新字段；不合适返回 None。"""
    hit = r.hit
    if hit.duration < slot * 0.5:
        return None
    if hit.duration + 1e-6 >= slot:
        start = hit.t_in + (hit.duration - slot) / 2
        src_in, src_out, speed = start, start + slot, 1.0
    else:
        src_in, src_out = hit.t_in, hit.t_out
        speed = round(hit.duration / slot, 4)
        if speed < 0.5:
            return None
    media_id = clip.get("media")
    path = hit.path
    if not any(m.get("path") == path for m in doc.get("media", [])):
        media_id = f"m{len(doc['media']) + 1}"
        doc["media"].append({"id": media_id, "path": path})
    else:
        media_id = next(m["id"] for m in doc["media"] if m.get("path") == path)
    return {
        "media": media_id,
        "srcIn": round(src_in, 3),
        "srcOut": round(src_out, 3),
        "speed": speed,
    }


def regen(base_doc: dict, query_plan: dict, unit: int, home_dir=None,
          no_semantic: bool = False, weights: dict | None = None,
          n: int = 12, force: bool = False,
          shot_id: int | None = None) -> tuple[dict, dict]:
    doc = copy.deepcopy(base_doc)
    idx = None
    for i, c in enumerate(doc.get("clips", [])):
        if (c.get("origin") or {}).get("unit") == unit:
            idx = i
            break
    if idx is None:
        raise RegenError(f"IR 中没有单元 {unit} 对应的片段")

    clip = doc["clips"][idx]
    project = query_plan.get("project") or {"width": 1920, "height": 1080}
    q = _query_unit(query_plan, unit)
    ranked = _candidates(q, doc, idx, home_dir, project, n, weights, no_semantic)
    if not ranked:
        raise RegenError(f"单元 {unit} 没有可用候选")

    if clip.get("locked") and not force:
        raise LockedConflict(
            f"单元 {unit} 已锁定，Agent 只建议不覆盖", ranked[0])

    used = {
        (c.get("origin") or {}).get("shotId")
        for i, c in enumerate(doc["clips"]) if i != idx
    }
    slot = _duration(clip)
    if shot_id is not None:
        # 人工指定候选：允许用户明知重复也替换，只校验能否填满槽位
        chosen = next((r for r in ranked if r.hit.shot_id == shot_id), None)
        if chosen is None:
            raise RegenError(f"候选 {shot_id} 不在本单元的召回结果里")
        if _fit_update(doc, clip, chosen, slot) is None:
            raise RegenError(f"候选 {shot_id} 无法填满 {slot:.2f}s 槽位")
    else:
        chosen = None
        for r in ranked:
            if r.hit.shot_id in used:
                continue
            if _fit_update(doc, clip, r, slot) is not None:
                chosen = r
                break
        if chosen is None:
            raise RegenError(f"单元 {unit} 没有能填满 {slot:.2f}s 槽位的候选")

    update = _fit_update(doc, clip, chosen, slot)
    assert update is not None
    before = {"media": clip.get("media"), "srcIn": clip.get("srcIn"),
              "srcOut": clip.get("srcOut"), "speed": clip.get("speed", 1.0)}
    clip.update(update)
    clip["origin"] = {
        "unit": unit,
        "text": q.get("text", ""),
        "shotId": chosen.hit.shot_id,
        "shotSize": chosen.meta.get("shot_size"),
        "scene": q.get("scene"),
        "degraded": None,
        "reason": chosen.reason,
    }
    clip["locked"] = False

    report = {
        "version": "0.1",
        "kind": "regen_report",
        "unit": unit,
        "selectedBy": "manual" if shot_id is not None else "auto",
        "slot": {"tlIn": clip.get("tlIn"),
                 "tlOut": round(float(clip.get("tlIn", 0)) + slot, 3),
                 "duration": round(slot, 3)},
        "before": before,
        "after": update,
        "shotId": chosen.hit.shot_id,
        "basename": chosen.hit.basename,
        "reason": chosen.reason,
        "stretched": update["speed"] < 1.0,
        "timecodesUnchanged": True,
    }
    return doc, report
