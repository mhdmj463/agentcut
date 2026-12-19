"""E13-4 素材映射与缺口处理。

把模仿计划里每个节拍的素材需求（`mediaNeeds`）落到本地素材库：
  1. 按方案策略把节拍切成若干镜头槽位；
  2. 每个槽位用 text + visual + fusion 检索（复用 `agentcut.rank`），
     按八项约束打分选候选；
  3. 候选必须能填满槽位（够长直接裁，略短可放慢到最低 0.5x）；
  4. 缺口依次降级：复用相邻镜头 → 免费素材（可选钩子）→ 文字卡；
  5. 把片段写进 IR v2 的 `v1` 轨，文字卡只覆盖仍然缺口的槽位；
  6. 产出映射报告：每个槽位的来源、分数、降级原因与缺口统计。

边界：本模块不下载外部素材，也不写字幕/音乐；免费素材通过
`free_stock` 回调接入，默认不配置。字幕与音乐匹配留给 E13-5。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import rank
from ..ir_v2 import V2Plan
from .ir_builder import CARD_STYLE, build_ir
from .model import BeatPlan, ImitationError, ImitationPlan, Variant

MIN_SLOT = 0.6          # 单个镜头槽位最短时长
MIN_FILL_SPEED = 0.5    # 镜头偏短时最多放慢到 0.5x
WINDOW_STEP = 0.5       # 复用同一镜头时寻找新时间窗的步长

# (query, project, used_shots, used_media, top) -> 候选列表
Retriever = Callable[[dict, dict, set[int], set[int], int], list[Any]]
# (query, duration) -> {path, srcIn, srcOut, shotId?, basename?, license?}
FreeStockResolver = Callable[[str, float], dict | None]


@dataclass
class MappedSlot:
    beat: BeatPlan
    order: int
    index: int
    start: float
    end: float
    query: str
    kind: str = "pending"
    path: str | None = None
    hit: Any = None
    meta: dict[str, Any] = field(default_factory=dict)
    ranked: Any = None
    src_in: float = 0.0
    src_out: float = 0.0
    reason: str = ""
    gap_kind: str = ""
    free_id: str | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class MappingResult:
    variant: str
    ir: dict[str, Any]
    report: dict[str, Any]


def map_variant(plan: ImitationPlan, variant_id: str | None = None, *,
                home_dir: Path | None = None, n: int = 8,
                weights: dict | None = None, no_semantic: bool = False,
                use_visual: bool = True, allow_free_stock: bool = False,
                free_stock: FreeStockResolver | None = None,
                retriever: Retriever | None = None,
                log=None) -> MappingResult:
    """把一个方案映射到本地素材，返回补全后的 IR 与映射报告。"""
    plan.validate()
    variant = _select_variant(plan, variant_id)
    base = (copy.deepcopy(variant.ir) if variant.ir is not None
            else build_ir(variant.beats, plan.target, variant.id))
    project = {"width": plan.target.width, "height": plan.target.height,
               "fps": plan.target.fps}
    shot_length = _shot_length(plan, variant)
    slots = _make_slots(variant.beats, shot_length)

    top = max(1, int(variant.policies.get("retrievalTop", 3)))
    reuse_media = bool(variant.policies.get("reuseMedia", True))
    retrieve = retriever or _default_retriever(
        home_dir, n, weights, no_semantic, use_visual, log)

    used_windows: dict[int, list[tuple[float, float]]] = {}
    used_shots: set[int] = set()
    used_media: set[int] = set()
    warnings: list[str] = []

    for slot in slots:
        q = {
            "unitId": f"{slot.beat.id}-{slot.index + 1}",
            "text": slot.beat.script.text,
            "semanticQuery": slot.query,
            "keywords": list(slot.beat.media.keywords),
            "shotSize": slot.beat.media.shot_size,
            "duration": round(slot.duration, 3),
            "emotion": "",
        }
        try:
            candidates = retrieve(q, project, used_shots, used_media, top) or []
        except Exception as exc:  # 素材库/索引异常不应阻断整份计划
            candidates = []
            warnings.append(f"槽位 {q['unitId']} 检索失败：{exc}")
        ordered = candidates
        if not reuse_media:
            # 忠实方案尽量不重复使用同一条素材；没有替代时再放开
            ordered = [r for r in candidates
                       if r.hit.media_id not in used_media] or candidates
        for ranked in ordered:
            fit = _fit_candidate(ranked, slot.duration,
                                 used_windows)
            if fit is None:
                continue
            _apply_candidate(slot, ranked, fit, used_windows,
                             used_shots, used_media)
            break

    _fill_gaps(slots, free_stock, allow_free_stock, used_windows)

    ir = _compose_ir(base, plan, variant, slots)
    report = _build_report(plan, variant, slots, allow_free_stock,
                           free_stock is not None, warnings)
    return MappingResult(variant=variant.id, ir=ir, report=report)


# ---------------------------------------------------------------------------
# 检索与槽位
# ---------------------------------------------------------------------------

def _default_retriever(home_dir: Path | None, n: int,
                       weights: dict | None, no_semantic: bool,
                       use_visual: bool, log) -> Retriever:
    def retrieve(q: dict, project: dict, used_shots: set[int],
                 used_media: set[int], top: int) -> list[Any]:
        return rank.rank_unit(
            q, home_dir=home_dir, project=project, n=n, top=top,
            weights=weights, used_shots=used_shots,
            used_media=used_media, no_semantic=no_semantic,
            use_visual=use_visual, log=log,
        )
    return retrieve


def _select_variant(plan: ImitationPlan,
                    variant_id: str | None) -> Variant:
    if variant_id:
        hit = next((v for v in plan.variants if v.id == variant_id), None)
        if hit is None:
            ids = [v.id for v in plan.variants]
            raise ImitationError(
                f"未知方案 {variant_id!r}，可选 {ids}")
        return hit
    recommended = next((
        d.get("value") for d in plan.report.decisions
        if d.get("decision") == "recommendedVariant"
    ), None)
    return next((v for v in plan.variants if v.id == recommended),
                plan.variants[0])


def _shot_length(plan: ImitationPlan, variant: Variant) -> float:
    pacing = plan.source.get("pacing") or {}
    median = float(pacing.get("medianShot") or 0.0)
    if median <= 0:
        lengths = [float(x) for x in (pacing.get("shotLengths") or [])]
        median = sum(lengths) / len(lengths) if lengths else 2.5
    median = min(8.0, max(0.8, median))
    factor = float(variant.policies.get("shotLengthFactor", 1.0))
    return min(8.0, max(0.8, median * factor))


def _make_slots(beats: list[BeatPlan], shot_length: float) -> list[MappedSlot]:
    slots: list[MappedSlot] = []
    for beat in beats:
        shots = max(1, int(round(beat.duration / shot_length)))
        while shots > 1 and beat.duration / shots < MIN_SLOT:
            shots -= 1
        for i in range(shots):
            start = round(beat.start + beat.duration * i / shots, 3)
            end = (beat.end if i == shots - 1 else
                   round(beat.start + beat.duration * (i + 1) / shots, 3))
            if end <= start:
                end = round(start + MIN_SLOT, 3)
            slots.append(MappedSlot(
                beat=beat, order=len(slots), index=i,
                start=start, end=end,
                query=beat.media.query or beat.script.text,
            ))
    return slots


def _fit_candidate(ranked: Any, slot_dur: float,
                   used_windows: dict[int, list[tuple[float, float]]]
                   ) -> tuple[float, float] | None:
    hit = getattr(ranked, "hit", None)
    if hit is None or slot_dur <= 0 or hit.duration <= 0:
        return None
    take = min(slot_dur, hit.duration)
    if take < MIN_SLOT - 1e-6:
        return None
    if take / slot_dur < MIN_FILL_SPEED - 1e-6:
        return None
    window = _pick_window(hit.t_in, hit.t_out, take,
                          used_windows.get(hit.shot_id, []))
    if window is None:
        return None
    return window, window + take


def _pick_window(t_in: float, t_out: float, take: float,
                 occupied: list[tuple[float, float]]) -> float | None:
    """在 [t_in, t_out] 里找一段长度 take、不与 occupied 重叠的窗口。"""
    if t_out - t_in < take - 1e-6:
        return None
    center = (t_in + t_out - take) / 2
    starts = [center, t_in, t_out - take]
    starts += [t_in + k * WINDOW_STEP for k in range(
        int((t_out - t_in - take) / WINDOW_STEP) + 1)]
    for s in starts:
        if s < t_in - 1e-6 or s + take > t_out + 1e-6:
            continue
        if all(s + take <= a + 1e-3 or s >= b - 1e-3 for a, b in occupied):
            return round(s, 4)
    return None


def _apply_candidate(slot: MappedSlot, ranked: Any,
                     fit: tuple[float, float],
                     used_windows: dict[int, list[tuple[float, float]]],
                     used_shots: set[int], used_media: set[int]) -> None:
    hit = ranked.hit
    src_in, src_out = fit
    slot.kind = "clip"
    slot.path = hit.path
    slot.hit = hit
    slot.meta = dict(getattr(ranked, "meta", {}) or {})
    slot.ranked = ranked
    slot.src_in = src_in
    slot.src_out = src_out
    slot.reason = getattr(ranked, "reason", "") or "检索命中"
    used_windows.setdefault(hit.shot_id, []).append((src_in, src_out))
    used_shots.add(hit.shot_id)
    used_media.add(hit.media_id)


# ---------------------------------------------------------------------------
# 缺口降级
# ---------------------------------------------------------------------------

def _fill_gaps(slots: list[MappedSlot],
               free_stock: FreeStockResolver | None,
               allow_free_stock: bool,
               used_windows: dict[int, list[tuple[float, float]]]) -> None:
    for slot in [s for s in slots if s.kind == "pending"]:
        neighbor = _nearest_clip(slots, slot)
        if neighbor is not None and _reuse_neighbor(slot, neighbor,
                                                   used_windows):
            continue
        if free_stock is not None:
            try:
                data = free_stock(slot.query, round(slot.duration, 3))
            except Exception as exc:  # 外部素材源失败时继续走文字卡
                data = None
                slot.gap_kind = "free_stock_error"
                slot.reason = f"免费素材解析失败：{exc}；文字卡兜底"
            if _apply_free_stock(slot, data):
                continue
            if not slot.gap_kind:
                slot.gap_kind = "free_stock_unavailable"
                slot.reason = "无匹配素材，免费素材不可用：文字卡兜底"
        elif allow_free_stock:
            slot.gap_kind = "free_stock_unavailable"
            slot.reason = "无匹配素材，免费素材未配置：文字卡兜底"
        else:
            slot.gap_kind = "text_card"
            slot.reason = "无匹配素材：文字卡兜底"
        slot.kind = "text_card"


def _nearest_clip(slots: list[MappedSlot],
                  slot: MappedSlot) -> MappedSlot | None:
    for i in range(slot.order - 1, -1, -1):
        if slots[i].path and slots[i].kind != "text_card":
            return slots[i]
    for i in range(slot.order + 1, len(slots)):
        if slots[i].path and slots[i].kind != "text_card":
            return slots[i]
    return None


def _reuse_neighbor(slot: MappedSlot, neighbor: MappedSlot,
                    used_windows: dict[int, list[tuple[float, float]]]
                    ) -> bool:
    if not neighbor.path or slot.duration <= 0:
        return False
    src_in, src_out = neighbor.src_in, neighbor.src_out
    if neighbor.hit is not None:
        hit = neighbor.hit
        take = min(slot.duration, hit.duration)
        if (take >= MIN_SLOT - 1e-6
                and take / slot.duration >= MIN_FILL_SPEED - 1e-6):
            window = _pick_window(
                hit.t_in, hit.t_out, take,
                used_windows.get(hit.shot_id, []))
            if window is not None:
                src_in, src_out = window, window + take
    span = src_out - src_in
    if span <= 0:
        return False
    if span > slot.duration:
        src_out = src_in + slot.duration
        span = slot.duration
    if span / slot.duration < MIN_FILL_SPEED - 1e-6:
        return False

    slot.kind = "reuse_neighbor"
    slot.path = neighbor.path
    slot.hit = neighbor.hit
    slot.meta = dict(neighbor.meta)
    slot.ranked = neighbor.ranked
    slot.free_id = neighbor.free_id
    slot.src_in = src_in
    slot.src_out = src_out
    slot.reason = (f"无匹配素材：复用相邻节拍「{neighbor.beat.id}」"
                   f"的镜头")
    slot.gap_kind = ""
    if neighbor.hit is not None:
        used_windows.setdefault(neighbor.hit.shot_id, []).append(
            (src_in, src_out))
    return True


def _apply_free_stock(slot: MappedSlot, data: dict | None) -> bool:
    if not isinstance(data, dict) or not data.get("path"):
        return False
    slot_dur = slot.duration
    src_in = float(data.get("srcIn", data.get("t_in", 0.0)) or 0.0)
    src_out = float(data.get("srcOut", data.get("t_out",
                                                src_in + slot_dur)))
    span = src_out - src_in
    if span <= 0 or slot_dur <= 0:
        return False
    take = min(span, slot_dur)
    if take / slot_dur < MIN_FILL_SPEED - 1e-6:
        return False
    slot.kind = "free_stock"
    slot.path = str(data["path"])
    slot.src_in = src_in
    slot.src_out = src_in + take
    slot.free_id = str(data.get("shotId") or data.get("id")
                       or f"free_{slot.order + 1}")
    slot.meta = {
        k: data[k] for k in ("shotSize", "shot_size", "quality",
                             "license", "width", "height")
        if data.get(k) is not None
    }
    slot.reason = "本地无匹配素材：使用免费素材"
    slot.gap_kind = ""
    return True


# ---------------------------------------------------------------------------
# IR 与报告
# ---------------------------------------------------------------------------

def _compose_ir(base: dict, plan: ImitationPlan, variant: Variant,
                slots: list[MappedSlot]) -> dict[str, Any]:
    doc = copy.deepcopy(base)
    doc["project"]["name"] = f"imitation-{variant.id}-mapped"
    doc["project"]["fps"] = plan.target.fps
    doc["project"]["width"] = plan.target.width
    doc["project"]["height"] = plan.target.height

    media_ids: dict[str, str] = {}
    media_list: list[dict[str, Any]] = []
    clips: list[dict[str, Any]] = []
    for slot in slots:
        if not slot.path:
            continue
        mid = media_ids.get(slot.path)
        if mid is None:
            mid = f"m{len(media_ids) + 1}"
            media_ids[slot.path] = mid
            media_list.append({"id": mid, "path": slot.path})
        tl_dur = slot.duration
        src_in = round(slot.src_in, 6)
        src_out = round(slot.src_out, 6)
        span = src_out - src_in
        if span <= 0 or tl_dur <= 0:
            continue
        speed = span / tl_dur   # 保持时间线槽位精确填满
        clips.append({
            "id": f"c_{slot.order + 1:03d}",
            "media": mid, "track": "v1",
            "srcIn": src_in, "srcOut": src_out,
            "tlIn": slot.start, "speed": speed,
            "origin": _origin(slot, variant),
        })

    doc["media"] = media_list
    doc["clips"] = clips
    doc["titles"] = _text_cards(slots)
    doc["captions"] = []
    doc["overrides"] = []   # 时间线已重建，旧 override 可能指向不存在的对象
    V2Plan.from_dict(doc).validate()
    return doc


def _origin(slot: MappedSlot, variant: Variant) -> dict[str, Any]:
    if slot.hit is not None:
        shot_id = slot.hit.shot_id
    else:
        shot_id = slot.free_id
    return {
        "unit": slot.beat.id,
        "text": slot.beat.script.text,
        "role": slot.beat.role,
        "shotId": shot_id,
        "shotSize": (slot.meta.get("shot_size")
                     or slot.meta.get("shotSize")),
        "reason": slot.reason,
        "fallback": slot.kind if slot.kind != "clip" else None,
        "imitationVariant": variant.id,
    }


def _text_cards(slots: list[MappedSlot]) -> list[dict[str, Any]]:
    """只给连续的文字卡槽位生成 title；已映射槽位不再压大标题。"""
    groups: list[list[MappedSlot]] = []
    current: list[MappedSlot] = []
    for slot in slots:
        if slot.kind != "text_card":
            if current:
                groups.append(current)
                current = []
            continue
        if current and current[-1].beat.id != slot.beat.id:
            groups.append(current)
            current = []
        current.append(slot)
    if current:
        groups.append(current)

    titles = []
    for i, group in enumerate(groups):
        beat = group[0].beat
        titles.append({
            "id": f"ttl_{beat.id}_{i + 1}",
            "text": beat.script.text or beat.role,
            "tlIn": group[0].start,
            "tlOut": group[-1].end,
            "offsetY": 0.5,
            "style": dict(CARD_STYLE),
        })
    return titles


def _build_report(plan: ImitationPlan, variant: Variant,
                  slots: list[MappedSlot], allow_free_stock: bool,
                  has_free_stock: bool,
                  extra_warnings: list[str] | None = None) -> dict[str, Any]:
    by_beat: dict[str, list[MappedSlot]] = {}
    for slot in slots:
        by_beat.setdefault(slot.beat.id, []).append(slot)

    beats_rows = []
    for beat in variant.beats:
        beats_rows.append({
            "beatId": beat.id,
            "role": beat.role,
            "start": beat.start,
            "end": beat.end,
            "slots": [_slot_row(s) for s in by_beat.get(beat.id, [])],
        })

    gaps = [{
        "beatId": s.beat.id,
        "slotIndex": s.index + 1,
        "start": s.start,
        "end": s.end,
        "kind": s.gap_kind or "text_card",
        "query": s.query,
        "reason": s.reason,
    } for s in slots if s.kind == "text_card"]

    video = sum(1 for s in slots if s.path)
    mapped = sum(1 for s in slots if s.kind == "clip")
    reused = sum(1 for s in slots if s.kind == "reuse_neighbor")
    free = sum(1 for s in slots if s.kind == "free_stock")
    text_cards = sum(1 for s in slots if s.kind == "text_card")
    stats = {
        "beats": len(variant.beats),
        "slots": len(slots),
        "videoClips": video,
        "mapped": mapped,
        "reusedNeighbor": reused,
        "freeStock": free,
        "textCards": text_cards,
        "gaps": len(gaps),
        "sourceCoverage": (round(video / len(slots), 3)
                           if slots else 0.0),
    }

    warnings = list(extra_warnings or [])
    if slots and text_cards == len(slots):
        warnings.append("素材库没有可用候选，全部用文字卡兜底")
    if allow_free_stock and not has_free_stock:
        warnings.append("免费素材未配置，缺口以文字卡兜底")

    return {
        "version": "1.0",
        "kind": "imitation_mapping_report",
        "variant": {
            "id": variant.id,
            "name": variant.name,
            "policies": dict(variant.policies),
        },
        "target": {
            "duration": plan.target.duration,
            "canvas": f"{plan.target.width}x{plan.target.height}",
            "aspect": plan.target.aspect,
        },
        "stats": stats,
        "beats": beats_rows,
        "gaps": gaps,
        "warnings": warnings,
    }


def _slot_row(slot: MappedSlot) -> dict[str, Any]:
    hit = slot.hit
    shot_id = hit.shot_id if hit is not None else slot.free_id
    basename = (hit.basename if hit is not None
                else (Path(slot.path).name if slot.path else None))
    score = (round(float(getattr(slot.ranked, "total", 0.0)), 3)
             if slot.ranked is not None else None)
    span = max(0.0, slot.src_out - slot.src_in)
    has_path = bool(slot.path)
    speed = round(span / slot.duration, 4) if has_path and slot.duration > 0 else None
    return {
        "index": slot.index + 1,
        "start": slot.start,
        "end": slot.end,
        "duration": round(slot.duration, 3),
        "kind": slot.kind,
        "shotId": shot_id,
        "basename": basename,
        "path": slot.path,
        "srcIn": round(slot.src_in, 3) if has_path else None,
        "srcOut": round(slot.src_out, 3) if has_path else None,
        "speed": speed,
        "score": score,
        "reason": slot.reason,
        "query": slot.query,
        "license": slot.meta.get("license"),
    }


__all__ = [
    "MIN_SLOT", "MIN_FILL_SPEED", "Retriever", "FreeStockResolver",
    "MappedSlot", "MappingResult", "map_variant",
]
