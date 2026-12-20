"""大工程分段导出：切段计划、IR 切片、断点缓存、无损拼接。

动机：Concat 一次只导出整条时间线，几十分钟的工程中途失败就得从头再来，
也没有「这一段已经渲完」的记录。这里把时间线按安全切点切成若干段，逐段
导出并落盘缓存，最后无损拼接成片：

  · 切点优先落在镜头边界，并避开跨切点的标题/字幕，以及转场占用区间，
    避免语义或转场效果被切开；
  · 每段产物与「IR 哈希 + 切段方案 + 编码参数」绑定，IR 没变就复用，
    失败后重试只补没完成的段（失败可续）；
  · 拼接用 PyAV 的 concat 解复用器做流拷贝，不二次编码，画质无损。

保守回退：IR 里出现变速曲线、关键帧、冻结帧或 overrides 时不分段，
直接整段导出——这些特性一改就牵动整段语义，宁可慢也不要切错。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
from dataclasses import dataclass, replace
from pathlib import Path

from .ir import EPS
from .ir_v2 import V2Plan

MIN_SEGMENT = 0.5          # 单段最短时长（秒），避免切出碎片
CACHE_DIRNAME = ".export-cache"
MANIFEST = "manifest.json"


@dataclass(frozen=True)
class Segment:
    index: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def can_segment(plan: V2Plan) -> tuple[bool, str]:
    """判断这份 IR 能不能安全切段。返回 (可否, 原因)。

    转场本身允许分段：切点会被推离转场区间（见 `_safe_cut`），
    转场完整留在某一段内，段与段之间仍是硬切。
    """
    if plan.overrides:
        return False, "IR 含 overrides，按整段导出"
    for i, c in enumerate(plan.clips):
        if c.speed_curve:
            return False, f"片段 {c.id or i} 有变速曲线，按整段导出"
        if c.keyframes:
            return False, f"片段 {c.id or i} 有关键帧，按整段导出"
        if c.freeze_frames:
            return False, f"片段 {c.id or i} 有冻结帧，按整段导出"
    return True, ""


def _transition_windows(plan: V2Plan) -> list[tuple[float, float]]:
    """所有转场占用的时间区间：入场贴着片段头，出场贴着片段尾。"""
    windows: list[tuple[float, float]] = []
    for c in plan.clips:
        pairs = ((c.transition_in, c.tl_in, 1),
                 (c.transition_out, c.tl_out, -1))
        for trans, edge, direction in pairs:
            if not trans:
                continue
            try:
                dur = float(trans.get("duration") or 0.0)
            except (TypeError, ValueError):
                continue
            if dur <= 0:
                continue
            if direction > 0:
                windows.append((edge, edge + dur))
            else:
                windows.append((edge - dur, edge))
    return windows


def _safe_cut(plan: V2Plan, lo: float, target: float, total: float) -> float:
    """在 (lo, target] 里选一个不切断标题/字幕/转场的切点，优先镜头边界。"""
    bounds = [c.tl_in for c in plan.clips] + [c.tl_out for c in plan.clips]
    candidates = [b for b in bounds if lo + MIN_SEGMENT <= b <= target + EPS]
    cut = max(candidates) if candidates else target

    # 切点落在标题/字幕/转场内部时往后推，直到不跨界（最多 8 次防止死循环）
    items = [*plan.titles, *plan.captions]
    windows = _transition_windows(plan)
    for _ in range(8):
        pushes = [it.tl_out for it in items if it.tl_in < cut < it.tl_out]
        pushes += [end for start, end in windows if start < cut < end]
        if not pushes:
            break
        cut = min(max(pushes), total)
    return min(max(cut, lo + MIN_SEGMENT), total)


def plan_segments(plan: V2Plan, limit: float) -> list[Segment]:
    """按 limit 秒切段；limit<=0 或总时长不超限时返回单段。"""
    total = plan.duration
    if total <= 0:
        return []
    if limit <= 0 or total <= limit + EPS:
        return [Segment(0, 0.0, total)]

    segs: list[Segment] = []
    start = 0.0
    while total - start > limit + EPS:
        cut = _safe_cut(plan, start, start + limit, total)
        if cut - start < MIN_SEGMENT:          # 兜底：切点退化就硬切
            cut = min(start + limit, total)
        segs.append(Segment(len(segs), start, cut))
        start = cut
    segs.append(Segment(len(segs), start, total))
    return segs


def slice_plan(plan: V2Plan, seg: Segment) -> V2Plan:
    """把 IR 裁到 [start, end) 并平移到 0 起点。

    前提：切点不落在标题/字幕内部（plan_segments 已保证）。
    跨切点的片段按时长比例换算源入出点，变速片段的源偏移按 speed 折算。
    """
    start, end = seg.start, seg.end
    if end - start <= EPS:
        raise ValueError(f"切段时长必须为正：{start}..{end}")

    clips = []
    for c in plan.clips:
        a, b = c.tl_in, c.tl_out
        if b <= start + EPS or a >= end - EPS:
            continue
        lo, hi = max(a, start), min(b, end)
        if hi - lo <= EPS:
            continue
        nc = replace(
            c,
            tl_in=lo - start,
            src_in=c.src_in + (lo - a) * c.speed,
            src_out=c.src_in + (hi - a) * c.speed,
        )
        if lo > a + EPS:
            nc.fade_in = 0.0
            nc.transition_in = None
        if hi < b - EPS:
            nc.fade_out = 0.0
            nc.transition_out = None
        clips.append(nc)

    titles = []
    for t in plan.titles:
        lo, hi = max(t.tl_in, start), min(t.tl_out, end)
        if hi - lo <= EPS:
            continue
        titles.append(replace(t, tl_in=lo - start, tl_out=hi - start))

    captions = []
    for c in plan.captions:
        lo, hi = max(c.tl_in, start), min(c.tl_out, end)
        if hi - lo <= EPS:
            continue
        captions.append(replace(c, tl_in=lo - start, tl_out=hi - start))

    media_ids = {c.media for c in clips}
    track_ids = {c.track for c in clips}
    track_ids |= {t.track for t in titles if t.track}
    track_ids |= {c.track for c in captions if c.track}
    media = [m for m in plan.media if m.id in media_ids]
    tracks = [t for t in plan.tracks if t.id in track_ids]
    if not tracks and plan.tracks:
        tracks = plan.tracks[:1]

    sub = replace(plan, media=media, tracks=tracks, clips=clips,
                  titles=titles, captions=captions, markers=[], overrides=[])
    if not sub.clips:
        raise ValueError(f"切段 {start:.2f}..{end:.2f} 内没有任何片段")
    sub.validate()
    return sub


def plan_from_concat(doc: dict) -> V2Plan | None:
    """把 Concat 工程（concat.json）转成 IR v2，供没有 project.ir.json 的老工程分段。

    只映射视频/音频片段。出现文本/字幕片段时返回 None：那类片段的结构没有
    一一对应的 IR 字段，宁可不分段也不要切出丢字幕的半成品。
    """
    timelines = doc.get("timelines") or []
    tl = next((t for t in timelines
               if t.get("id") == doc.get("activeTimelineId")), None)
    if tl is None and timelines:
        tl = timelines[0]
    if tl is None:
        return None
    raw_clips = tl.get("clips") or []
    if any(str(c.get("kind", "")).lower() in ("text", "caption", "subtitle")
           for c in raw_clips):
        return None

    video = doc.get("video") or {}
    media = [{
        "id": m["id"], "path": m.get("path", ""),
        "duration": m.get("duration"),
        "width": m.get("width"), "height": m.get("height"),
        "fps": m.get("frameRate"), "hasAudio": m.get("hasAudio"),
    } for m in (doc.get("media") or []) if m.get("id") and m.get("path")]
    tracks = [{
        "id": t["id"], "kind": "video",
        "muted": bool(t.get("muted", False)),
        "hidden": not bool(t.get("visible", True)),
    } for t in (tl.get("tracks") or doc.get("tracks") or [])]
    clips = []
    for c in raw_clips:
        try:
            speed = float(c.get("speed") or 1.0)
            dur = float(c.get("duration") or 0.0)
            src = float(c.get("sourceStart") or 0.0)
            start = float(c.get("start") or 0.0)
        except (TypeError, ValueError):
            return None
        if dur <= EPS:
            continue
        clips.append({
            "id": c.get("id"), "media": c.get("mediaId"),
            "track": c.get("trackId"),
            "tlIn": start, "srcIn": src, "srcOut": src + dur * speed,
            "speed": speed,
            "fadeIn": float(c.get("fadeIn") or 0.0),
            "fadeOut": float(c.get("fadeOut") or 0.0),
        })
    if not clips or not media or not tracks:
        return None
    raw = {
        "irVersion": "2.0",
        "project": {
            "name": doc.get("name") or "concat",
            "fps": int(video.get("rateNum") or 30),
            "width": int(video.get("width") or 1920),
            "height": int(video.get("height") or 1080),
        },
        "media": media, "tracks": tracks, "clips": clips,
    }
    try:
        plan = V2Plan.from_dict(raw)
        plan.validate()
    except (ValueError, KeyError, TypeError):
        return None
    return plan


def _canonical(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))

def cache_key(plan: V2Plan, segments: list[Segment],
              encode: dict) -> str:
    """IR + 切段方案 + 编码参数 的短哈希，变化即视为新缓存。"""
    payload = _canonical({
        "ir": plan.to_dict(),
        "segments": [[round(s.start, 6), round(s.end, 6)] for s in segments],
        "encode": encode,
    })
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class PartCache:
    """分段产物缓存：manifest 记录每段状态，文件按段号命名。"""

    def __init__(self, folder: str | Path, key: str):
        self.root = Path(folder) / CACHE_DIRNAME
        self.dir = self.root / key
        self.manifest_path = self.dir / MANIFEST
        # 并行渲染时多个 worker 会同时写 manifest，用可重入锁串行化
        self._lock = threading.RLock()
        self.data: dict = {"version": 1, "key": key, "segments": []}
        if self.manifest_path.is_file():
            try:
                self.data = json.loads(
                    self.manifest_path.read_text(encoding="utf-8"))
                if self.data.get("key") != key:
                    self.data = {"version": 1, "key": key, "segments": []}
            except (ValueError, OSError):
                self.data = {"version": 1, "key": key, "segments": []}

    def part_path(self, index: int, segments: list[Segment]) -> Path:
        seg = segments[index]
        self.dir.mkdir(parents=True, exist_ok=True)
        return self.dir / f"part-{index:03d}-{seg.start:.2f}-{seg.end:.2f}.mp4"

    def build_dir(self, index: int) -> Path:
        return self.dir / f"build-{index:03d}"

    def _entry(self, index: int) -> dict | None:
        for e in self.data.get("segments", []):
            if e.get("index") == index:
                return e
        return None

    def is_done(self, index: int, segments: list[Segment]) -> bool:
        e = self._entry(index)
        if not e or e.get("status") != "done":
            return False
        p = self.part_path(index, segments)
        return p.is_file() and p.stat().st_size == e.get("size")

    def mark_done(self, index: int, path: Path, segments: list[Segment]) -> None:
        p = Path(path)
        sha = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                sha.update(chunk)
        entry = {
            "index": index, "status": "done", "file": p.name,
            "size": p.stat().st_size, "sha256": sha.hexdigest(),
            "start": segments[index].start, "end": segments[index].end,
        }
        with self._lock:
            segs = [e for e in self.data.get("segments", [])
                    if e.get("index") != index]
            segs.append(entry)
            segs.sort(key=lambda e: e["index"])
            self.data["segments"] = segs
            self.save()

    def mark_failed(self, index: int, error: str) -> None:
        with self._lock:
            segs = [e for e in self.data.get("segments", [])
                    if e.get("index") != index]
            segs.append({"index": index, "status": "failed",
                         "error": str(error)[:400]})
            segs.sort(key=lambda e: e["index"])
            self.data["segments"] = segs
            self.save()

    def save(self) -> None:
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.manifest_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(self.manifest_path)

    def clear(self) -> None:
        """成功后清掉整份缓存；失败时保留以便续传。"""
        shutil.rmtree(self.root, ignore_errors=True)


def concat_parts(paths: list[str | Path], output: str | Path,
                 log=None) -> str:
    """用 concat 解复用器 + 流拷贝拼接分段，不重新编码。

    段必须来自同一套编码参数（同一份 IR、同一组输出设置），
    否则流拷贝会拼出坏文件——缓存键里已经包含编码参数来保证这点。
    """
    import av

    items = [Path(p) for p in paths]
    if not items:
        raise ValueError("没有可拼接的分段")
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if len(items) == 1:
        shutil.copyfile(items[0], out_path)
        return str(out_path)

    list_file = out_path.with_suffix(".concat.txt")
    lines = []
    for p in items:
        escaped = str(p.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        with av.open(str(list_file), format="concat",
                     options={"safe": "0"}) as src:
            with av.open(str(out_path), "w", format="mp4",
                         options={"movflags": "faststart"}) as dst:
                mapping = {}
                for s in src.streams:
                    mapping[s.index] = dst.add_stream(template=s)
                for packet in src.demux():
                    if packet.dts is None:
                        continue
                    packet.stream = mapping[packet.stream.index]
                    dst.mux(packet)
    finally:
        list_file.unlink(missing_ok=True)
    if log:
        log(f"拼接 {len(items)} 段 → {out_path.name}")
    return str(out_path)
