"""IR → Concat 执行器。

放置一个片段的正确姿势（E1 实测得出，见 scripts/calibrate2.py）：

    clip_add(start=tlIn)                 整段落在 tlIn，时长 = 源全长 D
    clip_trim(start, +srcIn)             ⚠️ 同时把 tl_in 右移 srcIn，并裁掉源头部
    move_clip(start=tlIn)                把位置拨回去，src_in 保持不变  ← 必需
    clip_trim(end, target - current)     把时长收到 (srcOut - srcIn)
    clip_speed(speed)                    时间线时长再除以 speed

注意：edit_apply 的 addClip 虽接受 srcIn/srcOut 字段，但会被**静默忽略**，
实测新片段仍是全长，所以不能走命令路线。

被拒绝的编辑会抛 ConcatError，执行器不吞异常：宁可整条 build 失败，
也不产出一条「看起来成功但内容是错的」时间线。
"""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass, field
from pathlib import Path

from .adapter import Adapter
from .ir import Clip, Plan
from .ir_v2 import V2Plan


@dataclass
class BuildResult:
    folder: str
    output: str | None
    expected_duration: float
    issues: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def _safe_project_name(name: str) -> str:
    cleaned = "".join(
        "-" if ch in '<>:"/\\|?*' or ord(ch) < 32 else ch for ch in name
    ).strip().strip(".")
    return cleaned[:80] or "agentcut-project"


def unique_project_name(location: str, name: str | None = None) -> str:
    """同名工程自动加 -2、-3 后缀，避免 Concat 建工程失败。"""
    base = _safe_project_name(
        name or f"agentcut-{datetime.datetime.now():%H%M%S}")
    candidate = base
    index = 2
    while (Path(location) / candidate).exists():
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def build(adapter: Adapter, plan: Plan, location: str,
          name: str | None = None, export: bool = True,
          crf: int | None = None) -> BuildResult:
    """按 IR 建工程（必要时导出），并在返回前校验时间线。"""
    project_name = unique_project_name(
        location, name or f"{plan.name}-{datetime.datetime.now():%H%M%S}")
    folder = adapter.create_project(
        location=location, name=project_name,
        fps=plan.fps, width=plan.width, height=plan.height,
    )

    # 轨道：IR 顺序 0 在最上层。bottom=True 逐条压到底，
    # 所以按声明顺序加入后，第 0 条自然落在顶层。
    track_ids: dict[str, str] = {}
    for t in plan.tracks:
        track_ids[t.id] = adapter.add_track(folder, bottom=True)

    # 素材
    media_ids: dict[str, str] = {}
    for m in plan.media:
        media_ids[m.id] = adapter.import_media(folder, m.path)

    # 片段（按 tlIn 顺序放置，避免相互挤压）
    for clip in sorted(plan.clips, key=lambda c: c.tl_in):
        _place_clip(adapter, folder, media_ids[clip.media],
                    track_ids[clip.track], clip)

    # 标题
    for title in plan.titles:
        adapter.title_add(folder, title.text, title.tl_in,
                          title.duration, title.offset_y)

    # 字幕
    if plan.captions:
        adapter.captions_add(folder, [
            {"start": c.tl_in, "end": c.tl_out, "text": c.text}
            for c in plan.captions
        ], style=plan.caption_style, offset_y=plan.caption_offset_y)

    issues = verify(adapter, folder, plan)

    # 把 IR 落到工程目录：分段导出、工程导入、事后核对都靠它；
    # Concat 自己的 concat.json 是执行态快照，不当作时间线合同。
    if isinstance(plan, V2Plan):
        ir_path = Path(folder) / "project.ir.json"
        tmp = ir_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(plan.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8")
        tmp.replace(ir_path)

    output = None
    if export:
        adapter.save(folder)
        output = adapter.export(folder, f"{folder}/out.mp4",
                                width=plan.width, height=plan.height, fps=plan.fps,
                                crf=crf)

    return BuildResult(folder=folder, output=output,
                       expected_duration=plan.duration, issues=issues)


def _place_clip(adapter: Adapter, folder: str, media_id: str,
                track_id: str, clip: Clip) -> str:
    cid = adapter.clip_add(folder, media_id, track_id, start_sec=clip.tl_in)

    if clip.src_in > 0.001:
        adapter.clip_trim(folder, cid, "start", clip.src_in)
        adapter.move_clip(folder, cid, track_id, clip.tl_in)

    target = clip.src_out - clip.src_in          # 变速前的目标时长
    current = float(Adapter.find_clip(adapter.read(folder), cid)["duration"])
    if abs(target - current) > 0.02:
        adapter.clip_trim(folder, cid, "end", target - current)

    if abs(clip.speed - 1.0) > 0.001:
        adapter.clip_speed(folder, cid, clip.speed)

    return cid


def verify(adapter: Adapter, folder: str, plan: Plan) -> list[str]:
    """把 Concat 的真实时间线和 IR 逐项对齐。返回问题列表，空表示通过。"""
    issues: list[str] = []
    summary = adapter.read(folder)
    tol = 1.5 / plan.fps

    kind_by_track = {t.id: t.kind for t in plan.tracks}
    expected = [(c, kind_by_track.get(c.track, "video")) for c in plan.clips]
    actual = [c for c in summary.get("timeline", {}).get("clips", [])
              if c.get("kind") in ("video", "audio")]
    if len(actual) != len(expected):
        issues.append(f"片段数不符：期望 {len(expected)}，实际 {len(actual)}")

    for clip, kind in sorted(expected, key=lambda x: x[0].tl_in):
        pool = [c for c in actual if c.get("kind") == kind]
        match = next((c for c in pool
                      if abs(float(c.get("start", -1)) - clip.tl_in) <= tol),
                     None)
        if match is None:
            issues.append(f"tlIn={clip.tl_in:.3f} 处找不到{kind}片段")
            continue
        got_dur = float(match.get("duration", -1))
        if abs(got_dur - clip.duration) > tol:
            issues.append(
                f"tlIn={clip.tl_in:.3f} {kind}片段时长偏差："
                f"期望 {clip.duration:.3f}，实际 {got_dur:.3f}")

    total = float(summary.get("timeline", {}).get("duration", 0))
    if abs(total - plan.duration) > tol:
        issues.append(f"总时长偏差：期望 {plan.duration:.3f}，实际 {total:.3f}")

    return issues


def folder_of(location: str, name: str) -> Path:
    return Path(location) / name
