"""E13-5 成片自检与质量门。

设计见 `docs/p2-07-reference-imitation.md` §5.3。自检分两层：

  · 静态检查（始终可用）：时长/画幅/帧率、时间线连续性、字幕溢出与
    越界、字幕/大标题重叠、重复镜头、素材文件与授权标记；
  · 媒体检查（成片可解码时）：黑帧比例、静帧时长、响度。

输出固定为一份可序列化的报告：

    run_checks(ir, target, mapping_report=..., output=...)

`repair` 只处理能确定性修复的问题（字幕溢出），用于「自检失败最多
自动修一次」；其余问题如实写进报告，交付最接近版本。

边界：不复制参考片的画面/音频/台词；黑色背景的文字卡成片属于合法
交付，因此黑帧检查在「全部为文字卡」时只提示不判失败。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

CHECK_VERSION = "1.0"
KIND = "auto_quality_check"

BLACK_LUMA = 0.06          # 灰度均值低于该值视为黑帧
FREEZE_DIFF = 2.0          # 相邻采样帧平均差异低于该值视为静帧
SAMPLE_STEP = 0.5          # 画面采样步长（秒）
MAX_SAMPLES = 240

CAPTION_MAX_RATIO = 0.95   # 字幕估算宽度占画面宽度的安全上限
CAPTION_HARD_RATIO = 1.15  # 超过该值判定溢出
LOW_MARGIN_RATIO = 0.03    # 字幕左右安全边距

DEFAULT_LOUDNESS = -16.0   # 参考未提供响度时的经验目标（dBFS 近似）


def run_checks(ir: dict[str, Any], target: dict[str, Any], *,
               mapping_report: dict[str, Any] | None = None,
               output: str | None = None,
               loudness_target: float | None = None) -> dict[str, Any]:
    """对一份已校验的 IR 与（可选）成片执行自检。"""
    checks: list[dict[str, Any]] = []
    checks.append(_check_format(ir, target))
    checks.append(_check_duration(ir, target))
    checks.append(_check_timeline(ir))
    checks.append(_check_captions(ir))
    checks.append(_check_duplicates(ir, mapping_report))
    checks.append(_check_media_files(ir, mapping_report))
    checks.append(_check_licenses(mapping_report))

    video = _sample_output(output) if output else None
    checks.extend(_check_video(video, ir, output))
    checks.append(_check_loudness(output, video, loudness_target))

    issues = [c["message"] for c in checks if c["severity"] == "error"]
    warnings = [c["message"] for c in checks if c["severity"] == "warning"]
    return {
        "version": CHECK_VERSION,
        "kind": KIND,
        "ok": not issues,
        "issues": issues,
        "warnings": warnings,
        "checks": checks,
        "metrics": {
            "timelineDuration": round(_timeline_duration(ir), 3),
            "videoClips": len(ir.get("clips") or []),
            "titles": len(ir.get("titles") or []),
            "captions": len(ir.get("captions") or []),
            "sampledFrames": len(video["samples"]) if video else 0,
        },
    }


def repair(ir: dict[str, Any], report: dict[str, Any]) -> tuple[dict, list]:
    """尝试一次确定性修复：只缩短溢出的字幕，不改动时间线。"""
    by_id = {c["id"]: c for c in report.get("checks") or []}
    captions_check = by_id.get("captions") or {}
    overflow = (captions_check.get("data") or {}).get("overflow") or []
    if not overflow:
        return ir, []

    doc = _copy(ir)
    style = (_caption_style(doc) or {}).get("style")
    font_size = 0.055
    if isinstance(style, dict):
        font_size = float(style.get("fontSize") or font_size)
    limit = max(4, int(CAPTION_MAX_RATIO / max(font_size, 1e-6)))

    repairs = []
    changed = 0
    for item in overflow:
        idx = int(item["index"])
        if idx >= len(doc.get("captions") or []):
            continue
        cap = doc["captions"][idx]
        text = str(cap.get("text") or "")
        if len(text) <= limit:
            continue
        cap["text"] = text[: max(1, limit - 1)].rstrip() + "…"
        changed += 1
        repairs.append({
            "kind": "caption_truncate",
            "captionIndex": idx,
            "before": text,
            "after": cap["text"],
            "reason": f"字幕估算宽度超过安全上限（上限约 {limit} 字）",
        })
    if changed:
        repairs.append({
            "kind": "recheck", "reason": "修复后重新构建并自检一次",
        })
    return doc, repairs


def estimate_caption_ratio(text: str, font_size: float) -> float:
    """估算字幕宽度占画面宽度的比例（CJK 全角、ASCII 半角）。"""
    em = sum(1.0 if ord(ch) > 127 else 0.55 for ch in str(text or ""))
    return em * float(font_size)


# ---------------------------------------------------------------------------
# 静态检查
# ---------------------------------------------------------------------------

def _check_format(ir: dict, target: dict) -> dict:
    project = ir.get("project") or {}
    errors = []
    for key, label in (("width", "宽度"), ("height", "高度")):
        want = target.get(key)
        got = project.get(key)
        if want and got and int(got) != int(want):
            errors.append(f"{label} {got} ≠ 目标 {want}")
    want_fps = target.get("fps")
    got_fps = project.get("fps")
    if want_fps and got_fps and abs(float(got_fps) - float(want_fps)) > 0.01:
        errors.append(f"帧率 {got_fps} ≠ 目标 {want_fps}")
    return _item(
        "format", not errors,
        "画幅/帧率与目标一致" if not errors
        else "画幅/帧率不一致：" + "；".join(errors),
        severity="error" if errors else "ok")


def _check_duration(ir: dict, target: dict) -> dict:
    actual = _timeline_duration(ir)
    want = float(target.get("duration") or 0.0)
    if want <= 0:
        return _item("duration", True, "目标时长未知，跳过", severity="ok")
    ratio = abs(actual - want) / want
    if ratio <= 0.2:
        severity, ok = "ok", True
    elif ratio <= 0.35:
        severity, ok = "warning", True
    else:
        severity, ok = "error", False
    return _item(
        "duration", ok,
        f"时间线 {actual:.2f}s / 目标 {want:.2f}s（偏差 {ratio:.0%}）",
        severity=severity, data={"actual": round(actual, 3),
                                 "target": want, "ratio": round(ratio, 4)})


def _check_timeline(ir: dict) -> dict:
    video_tracks = {str(t.get("id")) for t in ir.get("tracks") or []
                    if str(t.get("kind") or "video") == "video"}
    media_clips = ir.get("clips") or []
    if video_tracks:
        media_clips = [c for c in media_clips
                       if str(c.get("track")) in video_tracks]
    clips = sorted(media_clips, key=lambda c: float(c["tlIn"]))
    if not clips:
        return _item("timeline", True, "无视频片段（文字卡成片）",
                     severity="warning")
    problems = []
    if abs(float(clips[0]["tlIn"])) > 0.02:
        problems.append(f"首个片段从 {clips[0]['tlIn']}s 开始")
    for a, b in zip(clips, clips[1:]):
        end = _clip_end(a)
        if b["tlIn"] < end - 0.05:
            problems.append(
                f"片段重叠：{end:.2f}s 与 {b['tlIn']}s")
        elif b["tlIn"] > end + 0.05:
            problems.append(
                f"时间线空隙：{end:.2f}s → {b['tlIn']}s")
    return _item(
        "timeline", not problems,
        "时间线首尾连续" if not problems else "；".join(problems[:3]),
        severity="error" if problems else "ok")


def _check_captions(ir: dict) -> dict:
    captions = ir.get("captions") or []
    duration = _timeline_duration(ir)
    style = _caption_style(ir) or {}
    style_body = style.get("style")
    font_size = 0.055
    if isinstance(style_body, dict):
        font_size = float(style_body.get("fontSize") or font_size)
    offset = float(style.get("offsetY", 0.35))

    outside = []
    overflow = []
    for i, cap in enumerate(captions):
        start = float(cap.get("tlIn", 0.0))
        end = float(cap.get("tlOut", 0.0))
        if start < -0.01 or end > duration + 0.15:
            outside.append({"index": i, "start": start, "end": end})
        ratio = estimate_caption_ratio(cap.get("text") or "", font_size)
        if ratio > CAPTION_MAX_RATIO:
            overflow.append({"index": i, "ratio": round(ratio, 3)})

    overlap = _caption_title_overlap(ir, offset)
    problems = []
    severity = "ok"
    if outside:
        problems.append(f"{len(outside)} 条字幕超出时间线")
        severity = "error"
    hard = [x for x in overflow if x["ratio"] > CAPTION_HARD_RATIO]
    if hard:
        problems.append(f"{len(hard)} 条字幕明显溢出画面")
        severity = "error"
    elif overflow:
        problems.append(f"{len(overflow)} 条字幕接近/超过安全宽度")
        severity = "warning"
    if overlap:
        problems.append(f"{overlap} 处字幕与大标题重叠")
        severity = "warning" if severity == "ok" else severity
    if not captions:
        problems.append("未生成字幕")
        severity = "warning"
    return _item(
        "captions", severity != "error",
        "字幕时间与宽度正常" if not problems else "；".join(problems),
        severity=severity,
        data={"overflow": overflow, "outside": outside,
              "overlap": overlap, "fontSize": font_size})


def _caption_title_overlap(ir: dict, caption_offset: float) -> int:
    titles = ir.get("titles") or []
    captions = ir.get("captions") or []
    hits = 0
    for title in titles:
        if abs(float(title.get("offsetY", 0.35)) - caption_offset) >= 0.1:
            continue
        for cap in captions:
            if (float(cap.get("tlIn", 0)) < float(title.get("tlOut", 0))
                    and float(cap.get("tlOut", 0))
                    > float(title.get("tlIn", 0))):
                hits += 1
                break
    return hits


def _check_duplicates(ir: dict, mapping_report: dict | None) -> dict:
    rows = _slot_rows(mapping_report)
    sequence = [r.get("shotId") for r in rows
                if r.get("kind") in ("clip", "reuse_neighbor", "free_stock")
                and r.get("shotId")]
    if not sequence:
        origins = [c.get("origin") or {} for c in ir.get("clips") or []]
        sequence = [o.get("shotId") for o in origins if o.get("shotId")]
    if not sequence:
        return _item("duplicates", True, "无可用镜头序列", severity="ok")

    consecutive = sum(1 for a, b in zip(sequence, sequence[1:]) if a == b)
    unique = len(set(sequence))
    reuse = 1.0 - unique / len(sequence)
    if consecutive:
        return _item(
            "duplicates", True,
            f"{consecutive} 处连续重复镜头（复用率 {reuse:.0%}）",
            severity="warning",
            data={"consecutive": consecutive, "unique": unique,
                  "total": len(sequence), "reuse": round(reuse, 3)})
    if reuse > 0.5:
        return _item(
            "duplicates", True,
            f"镜头复用率 {reuse:.0%}，可用素材偏少",
            severity="warning",
            data={"consecutive": 0, "unique": unique,
                  "total": len(sequence), "reuse": round(reuse, 3)})
    return _item(
        "duplicates", True,
        f"镜头 {unique} 个 / 片段 {len(sequence)} 个，无明显重复",
        severity="ok",
        data={"consecutive": 0, "unique": unique,
              "total": len(sequence), "reuse": round(reuse, 3)})


def _check_media_files(ir: dict, mapping_report: dict | None) -> dict:
    missing = []
    paths = {str(m.get("path")) for m in ir.get("media") or []
             if m.get("path")}
    for row in _slot_rows(mapping_report):
        if row.get("path"):
            paths.add(str(row["path"]))
    for path in sorted(paths):
        try:
            f = Path(path)
            if not f.is_file() or f.stat().st_size <= 0:
                missing.append(path)
        except OSError:
            missing.append(path)
    if missing:
        return _item(
            "media", False,
            f"{len(missing)} 个素材文件不存在：" + "、".join(
                Path(p).name for p in missing[:3]),
            severity="error", data={"missing": missing[:10]})
    return _item("media", True, f"素材文件 {len(paths)} 个均可读", severity="ok")


def _check_licenses(mapping_report: dict | None) -> dict:
    if not mapping_report:
        return _item("licenses", True, "无映射报告，跳过授权检查",
                     severity="ok")
    unknown = []
    for row in _slot_rows(mapping_report):
        if row.get("kind") != "free_stock" or not row.get("path"):
            continue
        license_name = str(row.get("license") or "").strip().lower()
        if license_name in ("", "unknown", "n/a", "none"):
            unknown.append(row.get("basename") or row.get("path"))
    if unknown:
        return _item(
            "licenses", True,
            f"{len(unknown)} 个免费素材缺少授权标记", severity="warning",
            data={"unknown": unknown[:10]})
    return _item("licenses", True, "素材授权标记正常", severity="ok")


# ---------------------------------------------------------------------------
# 媒体检查
# ---------------------------------------------------------------------------

def _sample_output(output: str) -> dict | None:
    try:
        import cv2
    except Exception:
        return None
    cap = cv2.VideoCapture(output)
    if not cap.isOpened():
        return None
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        total = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps <= 0 or total <= 0:
            return None
        step = max(1, int(round(SAMPLE_STEP * fps)))
        samples = []
        idx = 0
        while idx < total and len(samples) < MAX_SAMPLES:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (64, 36))
            samples.append({
                "t": round(idx / fps, 3),
                "luma": round(float(small.mean()) / 255.0, 4),
                "small": small,
            })
            idx += step
        return {
            "fps": fps, "width": width, "height": height,
            "duration": round(total / fps, 3), "samples": samples,
        }
    finally:
        cap.release()


def _check_video(video: dict | None, ir: dict,
                 output: str | None) -> list[dict]:
    if not output:
        return [_item("black_frames", True, "未导出成片，跳过画面检查",
                      severity="warning"),
                _item("freeze_frames", True, "未导出成片，跳过静帧检查",
                      severity="warning")]
    if video is None:
        return [_item("black_frames", True,
                      "无法读取成片画面，跳过黑帧/静帧检查",
                      severity="warning"),
                _item("freeze_frames", True, "同上，跳过静帧检查",
                      severity="warning")]
    samples = video["samples"]
    if not samples:
        return [_item("black_frames", True, "成片采样为空", severity="warning"),
                _item("freeze_frames", True, "成片采样为空", severity="warning")]

    text_only = not (ir.get("clips") or [])
    black = [s for s in samples if s["luma"] < BLACK_LUMA]
    black_ratio = len(black) / len(samples)
    if text_only:
        black_item = _item(
            "black_frames", True,
            f"文字卡成片：暗画面占 {black_ratio:.0%}，属预期",
            severity="warning")
    elif black_ratio > 0.3:
        black_item = _item(
            "black_frames", False,
            f"黑帧占 {black_ratio:.0%}，可能有空片段",
            severity="error", data={"ratio": round(black_ratio, 3)})
    elif black_ratio > 0.05:
        black_item = _item(
            "black_frames", True,
            f"黑帧占 {black_ratio:.0%}，请确认是否为预期",
            severity="warning", data={"ratio": round(black_ratio, 3)})
    else:
        black_item = _item(
            "black_frames", True, f"黑帧占 {black_ratio:.0%}",
            severity="ok", data={"ratio": round(black_ratio, 3)})

    longest = _longest_static(samples)
    if text_only:
        freeze_item = _item(
            "freeze_frames", True,
            f"文字卡成片：最长静止 {longest:.1f}s，属预期",
            severity="warning")
    elif longest >= 12.0:
        freeze_item = _item(
            "freeze_frames", False,
            f"连续静止 {longest:.1f}s，疑似卡帧或静帧",
            severity="error", data={"longest": round(longest, 2)})
    elif longest >= 5.0:
        freeze_item = _item(
            "freeze_frames", True,
            f"最长静止 {longest:.1f}s，请确认镜头是否需要变化",
            severity="warning", data={"longest": round(longest, 2)})
    else:
        freeze_item = _item(
            "freeze_frames", True, f"最长静止 {longest:.1f}s",
            severity="ok", data={"longest": round(longest, 2)})
    return [black_item, freeze_item]


def _longest_static(samples: list[dict]) -> float:
    best = 0.0
    run_start = None
    prev = None
    for s in samples:
        if prev is not None:
            diff = float(
                abs(s["small"].astype("int16")
                    - prev["small"].astype("int16")).mean())
            static = diff < FREEZE_DIFF
        else:
            static = False
        if static:
            if run_start is None:
                run_start = prev["t"]
            best = max(best, s["t"] - run_start + SAMPLE_STEP)
        else:
            run_start = None
        prev = s
    return best


def _check_loudness(output: str | None, video: dict | None,
                    loudness_target: float | None) -> dict:
    if not output:
        return _item("loudness", True, "未导出成片，跳过响度检查",
                     severity="warning")
    try:
        from ..reference.audio import analyze_audio
        metrics = analyze_audio(output)
    except Exception:
        metrics = None
    lufs = getattr(metrics, "loudness_lufs", None) if metrics else None
    if lufs is None:
        return _item("loudness", True,
                     "成片无音轨或无法读取响度（静音交付）",
                     severity="warning")
    target = float(loudness_target if loudness_target is not None
                   else DEFAULT_LOUDNESS)
    delta = abs(float(lufs) - target)
    if delta <= 8:
        return _item("loudness", True,
                     f"响度 {lufs:.1f} dBFS（目标 {target:.1f}）",
                     severity="ok", data={"lufs": lufs, "target": target})
    if delta <= 14:
        return _item("loudness", True,
                     f"响度 {lufs:.1f} dBFS 偏离目标 {target:.1f}",
                     severity="warning", data={"lufs": lufs, "target": target})
    return _item("loudness", False,
                 f"响度 {lufs:.1f} dBFS 明显偏离目标 {target:.1f}",
                 severity="error", data={"lufs": lufs, "target": target})


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _timeline_duration(ir: dict) -> float:
    ends = []
    for clip in ir.get("clips") or []:
        ends.append(_clip_end(clip))
    ends += [float(t.get("tlOut", 0.0)) for t in ir.get("titles") or []]
    return max(ends) if ends else 0.0


def _clip_end(clip: dict) -> float:
    src_in = float(clip.get("srcIn", 0.0))
    src_out = float(clip.get("srcOut", 0.0))
    speed = float(clip.get("speed", 1.0)) or 1.0
    freezes = sum(float(f.get("duration", 0.0))
                  for f in clip.get("freezeFrames") or [])
    return float(clip.get("tlIn", 0.0)) + (src_out - src_in) / speed + freezes


def _caption_style(ir: dict) -> dict | None:
    style = ir.get("captionStyle")
    return style if isinstance(style, dict) else None


def _slot_rows(mapping_report: dict | None) -> list[dict]:
    if not mapping_report:
        return []
    rows: list[dict] = []
    for beat in mapping_report.get("beats") or []:
        rows.extend(beat.get("slots") or [])
    rows.sort(key=lambda r: float(r.get("start", 0.0)))
    return rows


def _copy(doc: dict) -> dict:
    import copy
    return copy.deepcopy(doc)


def _item(check_id: str, ok: bool, message: str, *,
          severity: str = "ok",
          data: dict | None = None) -> dict:
    return {"id": check_id, "ok": bool(ok), "severity": severity,
            "message": message, "data": data or {}}


__all__ = [
    "CHECK_VERSION", "KIND", "run_checks", "repair",
    "estimate_caption_ratio",
]
