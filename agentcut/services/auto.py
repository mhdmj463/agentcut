"""E13-5 零基础一键全自动：拆解 → 计划 → 映射 → 渲染 → 自检 → 交付。

    auto(settings, "参考片.mp4", topic="手机摄影", out_dir="my-video")

默认策略（docs/p2-07 §5.2）：
  · 目标时长跟参考，上限 90 秒；画幅跟参考；字幕默认开启；
  · 素材只用本地库/指定目录，不足时文字卡兜底，不做生成式视频；
  · 音乐不接外部曲库：保留片段原声，不复制参考音频；
  · 自检失败最多自动修一次（字幕溢出），否则交付最接近版本 + 报告。

交付目录：
    out.mp4 / project.agentcut/ / reference-profile.json
    imitation-report.json / preview.mp4
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from ..adapter import StdioAdapter
from ..adapter_v2 import V2AdapterMixin
from ..eval.runtime import QualityPolicy, evaluate_runtime
from ..executor_v2 import build_v2
from ..imitation import (
    ImitationPlan, attach_captions, build_imitation, default_duration,
    map_variant, repair, run_checks,
)
from ..ir_v2 import V2Plan
from ..library import music as music_lib
from ..rank import load_weights
from ..reference import analyze_reference
from ..reference.model import ReferenceProfile
from . import library as library_service
from .config import Settings, emit

PROJECT_NAME = "project.agentcut"
PREVIEW_SECONDS = 12.0


class _V2StdioAdapter(V2AdapterMixin, StdioAdapter):
    """在 StdioAdapter 上补齐 IR v2 需要的工具。"""


def auto(settings: Settings, reference: str | Path, *,
         topic: str = "", material: str | Path | None = None,
         out_dir: str | Path | None = None,
         duration: float | None = None, aspect: str | None = None,
         fps: float | None = None, captions: bool = True,
         music: bool | None = None, music_dir: str | Path | None = None,
         variant: str | None = None,
         n: int = 8, weights: str | Path | None = None,
         no_semantic: bool = False, use_visual: bool = True,
         allow_free_stock: bool = False, retriever: Callable | None = None,
         asr: bool = True, asr_model: str = "base",
         language: str | None = None, export: bool = True,
         preview: bool = True,
         quality_mode: str | None = None,
         quality_allowlist: str | tuple[str, ...] | None = None,
         max_self_check_issues: int | None = None,
         max_render_issues: int | None = None,
         max_violations: int | None = None,
         max_elapsed_seconds: float | None = None,
         adapter_factory: Callable[[], Any] | None = None,
         log=print) -> dict:
    """一键出片；返回交付路径、自检报告与可序列化摘要。"""
    started = time.perf_counter()
    ref_path = Path(reference).expanduser()
    out = _delivery_dir(ref_path, out_dir)
    out.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    profile = _load_profile(settings, ref_path, asr=asr,
                            asr_model=asr_model, language=language, log=log)
    profile_doc = profile.to_dict()
    _write(out / "reference-profile.json", profile_doc)
    emit(log, f"交付目录 {out}")

    index_summary = None
    if material and retriever is None:
        emit(log, f"索引素材目录 {material}")
        index_summary = library_service.index(
            str(material), settings, asr=False, do_embed=False, log=log)
        emit(log, f"索引完成：新增 {index_summary['indexed']} · "
                  f"跳过 {index_summary['skipped']} · 失败 "
                  f"{index_summary['failed']}")

    target_duration = (round(float(duration), 3) if duration is not None
                       else default_duration(profile))
    use_music = bool(music_dir) and music is not False
    available = None
    if retriever is None:
        available = int(library_service.stats(settings)["shots"])

    plan = build_imitation(
        profile, topic=topic, duration=target_duration, aspect=aspect,
        fps=fps, captions=captions,
        music=(True if use_music else music),
        available_shots=available,
    )
    plan_doc = plan.to_dict()

    mapped = map_variant(
        plan, variant, home_dir=settings.library_home(), n=n,
        weights=load_weights(weights), no_semantic=no_semantic,
        use_visual=use_visual, allow_free_stock=allow_free_stock,
        retriever=retriever, log=log,
    )
    chosen = next((v for v in plan.variants if v.id == mapped.variant),
                  plan.variants[0])
    ir = attach_captions(mapped.ir, chosen.beats, plan.target,
                         caption_info=profile.visual.captions)
    music_info = None
    if use_music:
        try:
            picked = _add_music(settings, ir, plan.target.duration,
                                profile.audio.loudness_lufs, music_dir, log)
        except music_lib.MusicError as exc:
            picked = None
            warnings.append(f"音乐库不可用：{exc}")
        if picked:
            ir, music_info = picked
        else:
            warnings.append("音乐目录没有可用曲目：保留原声/静音")
    elif plan.target.music:
        warnings.append("参考有音乐但未配置本地曲库：保留原声/静音")
    V2Plan.from_dict(ir).validate()

    project_dir = out / PROJECT_NAME
    project_dir.mkdir(parents=True, exist_ok=True)

    render = _render(settings, adapter_factory, ir, out, export=export)
    warnings.extend(render["warnings"])
    output_path = _collect_output(render, out, warnings)

    check = run_checks(
        ir, plan_doc["target"], mapping_report=mapped.report,
        output=str(output_path) if output_path else None,
        loudness_target=profile.audio.loudness_lufs,
    )
    repairs: list[dict[str, Any]] = []
    if not check["ok"] and output_path and export:
        fixed, repairs = repair(ir, check)
        if any(r.get("kind") == "caption_truncate" for r in repairs):
            emit(log, "自检未通过：修复字幕后重建一次")
            ir = fixed
            V2Plan.from_dict(ir).validate()
            _reset_project(project_dir)
            render = _render(settings, adapter_factory, ir, out, export=export)
            warnings.extend(render["warnings"])
            output_path = _collect_output(render, out, warnings)
            check = run_checks(
                ir, plan_doc["target"], mapping_report=mapped.report,
                output=str(output_path) if output_path else None,
                loudness_target=profile.audio.loudness_lufs,
            )

    project_dir.mkdir(parents=True, exist_ok=True)
    _write(project_dir / "project.ir.json", ir)
    _write(project_dir / "imitation-plan.json", plan_doc)

    preview_info = None
    if preview and output_path:
        preview_info = _make_preview(output_path, out / "preview.mp4")
        if preview_info.get("warning"):
            warnings.append(preview_info["warning"])

    render_issues = list(render["issues"])
    technical_ok = bool(check["ok"] and not render_issues)
    violations = _violations(ir, profile)
    elapsed = round(time.perf_counter() - started, 3)
    policy = _quality_policy(
        settings, quality_mode, quality_allowlist, max_self_check_issues,
        max_render_issues, max_violations, max_elapsed_seconds)
    runtime_gate = evaluate_runtime(
        self_check_issues=len(check["issues"]),
        render_issues=len(render_issues),
        violations=len(violations),
        elapsed_seconds=elapsed,
        project=_project_name(ref_path),
        policy=policy,
    )
    ok = bool(technical_ok and (
        runtime_gate["ok"] or runtime_gate["mode"] != "strict"))
    auto_decisions = _auto_decisions(
        profile, plan, target_duration, material, retriever, check,
        preview_info, export, music_info, music_dir, use_music, runtime_gate)
    report = _delivery_report(
        out, profile, plan_doc, mapped, check, repairs, warnings,
        auto_decisions, render, index_summary, preview_info, music_info,
        ok=ok, technical_ok=technical_ok, violations=violations,
        elapsed=elapsed, runtime_gate=runtime_gate)
    _write(out / "imitation-report.json", report)

    summary = {
        "reference": {
            "duration": round(profile.source.duration, 3),
            "canvas": f"{profile.source.width}x{profile.source.height}",
            "beats": len(profile.structure.beats),
        },
        "target": {
            "duration": plan.target.duration,
            "canvas": f"{plan.target.width}x{plan.target.height}",
            "captions": plan.target.captions,
            "music": plan.target.music,
        },
        "variant": mapped.variant,
        "mapping": mapped.report["stats"],
        "music": music_info,
        "output": str(output_path) if output_path else None,
        "preview": preview_info,
        "checks": {
            "ok": check["ok"],
            "issues": len(check["issues"]),
            "warnings": len(check["warnings"]),
        },
        "repairs": len([r for r in repairs
                        if r.get("kind") == "caption_truncate"]),
        "violations": violations,
        "elapsedSeconds": elapsed,
        "qualityGate": runtime_gate,
        "deliveryMode": runtime_gate["deliveryMode"],
        "warnings": warnings,
        "renderIssues": render_issues,
    }
    if runtime_gate["ok"]:
        emit(log, "质量门通过：极简交付")
    else:
        emit(log, f"质量门未通过：转入人工复核（{runtime_gate['mode']}）")
    emit(log, "自检通过" if check["ok"]
         else "自检有未解决问题（已交付报告）")
    return {
        "ok": ok,
        "out": str(out),
        "deliveries": {
            "out": str(output_path) if output_path else None,
            "project": str(project_dir),
            "profile": str(out / "reference-profile.json"),
            "report": str(out / "imitation-report.json"),
            "preview": (preview_info or {}).get("path"),
        },
        "summary": summary,
        "plan": plan_doc,
        "mapping": mapped.report,
        "music": music_info,
        "checks": check,
        "repairs": repairs,
        "violations": violations,
        "elapsedSeconds": elapsed,
        "qualityGate": runtime_gate,
        "deliveryMode": runtime_gate["deliveryMode"],
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 渲染与交付
# ---------------------------------------------------------------------------

def _render(settings: Settings, adapter_factory, ir: dict, out: Path, *,
            export: bool) -> dict:
    plan = V2Plan.from_dict(ir)
    plan.validate()
    factory = adapter_factory or (lambda: _V2StdioAdapter(settings.concat_bin))
    with factory() as adapter:
        result = build_v2(adapter, plan, location=str(out),
                          name=PROJECT_NAME, export=export)
    return {
        "folder": result.folder,
        "output": result.output,
        "issues": list(result.issues),
        "warnings": list(result.warnings),
        "expectedDuration": round(result.expected_duration, 3),
    }


def _collect_output(render: dict, out: Path,
                    warnings: list[str]) -> Path | None:
    source = render.get("output")
    if not source:
        warnings.append("未导出成片（export=False）")
        return None
    src = Path(source)
    if not src.is_file() or src.stat().st_size <= 0:
        warnings.append(f"导出结果不存在或为空：{src}")
        return None
    dest = out / "out.mp4"
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    return dest


def _reset_project(project_dir: Path) -> None:
    """重建前清掉上一次的工程目录，避免 Concat 拒绝同名工程。"""
    if project_dir.is_dir():
        shutil.rmtree(project_dir, ignore_errors=True)
    project_dir.mkdir(parents=True, exist_ok=True)


def _make_preview(src: Path, dest: Path,
                  seconds: float = PREVIEW_SECONDS) -> dict:
    """截取前 10–15 秒作为样片；没有 ffmpeg 时退化为复制成片。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        proc = subprocess.run(
            [exe, "-y", "-i", str(src), "-t", str(seconds),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
             str(dest)],
            capture_output=True, timeout=180,
        )
        if proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            return {"path": str(dest), "seconds": seconds, "mode": "trim"}
        return _copy_preview(src, dest,
                             "ffmpeg 截取失败，preview.mp4 为完整成片副本")
    except Exception as exc:
        return _copy_preview(
            src, dest, f"未找到可用 ffmpeg（{exc}），preview.mp4 为完整成片副本")


def _copy_preview(src: Path, dest: Path, warning: str) -> dict:
    shutil.copy2(src, dest)
    return {"path": str(dest), "seconds": None, "mode": "copy",
            "warning": warning}


# ---------------------------------------------------------------------------
# 音乐
# ---------------------------------------------------------------------------

def _add_music(settings: Settings, ir: dict, duration: float,
               target_lufs: float | None, music_dir,
               log) -> tuple[dict, dict] | None:
    cache = settings.library_home() / music_lib.CACHE_NAME
    tracks = music_lib.scan_music(music_dir, cache_path=cache, log=log)
    track = music_lib.choose_track(tracks, duration, target_lufs=target_lufs)
    if track is None:
        return None
    doc, info = music_lib.apply_music(ir, track, duration)
    info["matchScore"] = music_lib.match_score(track, target_lufs)
    emit(log, f"背景音乐 {track.name} · 响度 {track.loudness_lufs} dBFS · "
              f"音量 {info['volume']} · 循环 {info['loops']} 段")
    return doc, info


def _music_value(plan: ImitationPlan, info: dict | None,
                 music_dir, use_music: bool) -> str:
    if info:
        return "local-library"
    if use_music:
        return "unmatched"
    return "original-only" if plan.target.music else "silent"


def _music_reason(plan: ImitationPlan, info: dict | None,
                  music_dir, use_music: bool) -> str:
    if info:
        return (f"从本地曲库匹配《{info['name']}》（循环 {info['loops']} 段，"
                f"音量 {info['volume']}，匹配分 {info.get('matchScore')}）；"
                f"不复制参考音频，授权由用户确认")
    if use_music:
        return "音乐目录没有可用曲目：保留原声/静音"
    if plan.target.music:
        return "参考有音乐但未配置本地曲库：保留原声/静音"
    return "参考无音乐或未判定：交付静音/原声，不复制参考音频"


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------

def _delivery_report(out: Path, profile: ReferenceProfile,
                     plan_doc: dict, mapped, check: dict,
                     repairs: list[dict], warnings: list[str],
                     auto_decisions: list[dict], render: dict,
                     index_summary: dict | None,
                     preview_info: dict | None,
                     music_info: dict | None, *,
                     ok: bool, technical_ok: bool,
                     violations: list[dict], elapsed: float,
                     runtime_gate: dict) -> dict:
    plan_report = plan_doc.get("report") or {}
    return {
        "version": "1.0",
        "kind": "auto_delivery_report",
        "deliveryDir": str(out),
        "ok": bool(ok),
        "technicalOk": bool(technical_ok),
        "deliveryMode": runtime_gate.get("deliveryMode"),
        "qualityGate": runtime_gate,
        "timing": {"elapsedSeconds": elapsed},
        "violations": list(violations),
        "reference": {
            "path": profile.source.path,
            "duration": round(profile.source.duration, 3),
            "canvas": f"{profile.source.width}x{profile.source.height}",
            "fps": profile.source.fps,
            "confidence": dict(profile.confidence),
        },
        "target": plan_doc.get("target") or {},
        "deliveries": {
            "out": str(out / "out.mp4"),
            "project": str(out / PROJECT_NAME),
            "profile": str(out / "reference-profile.json"),
            "report": str(out / "imitation-report.json"),
            "preview": (preview_info or {}).get("path"),
        },
        "decisions": list(plan_report.get("decisions") or []) + auto_decisions,
        "retained": list(plan_report.get("retained") or []),
        "changed": list(plan_report.get("changed") or []),
        "risks": list(plan_report.get("risks") or []),
        "notes": list(plan_report.get("notes") or []),
        "mapping": {
            "variant": mapped.variant,
            "stats": mapped.report.get("stats") or {},
            "gaps": list(mapped.report.get("gaps") or []),
            "warnings": list(mapped.report.get("warnings") or []),
        },
        "materialIndex": index_summary,
        "music": music_info,
        "render": {
            "folder": render.get("folder"),
            "issues": list(render.get("issues") or []),
            "warnings": list(render.get("warnings") or []),
        },
        "checks": check,
        "repairs": repairs,
        "warnings": warnings,
    }


def _auto_decisions(profile: ReferenceProfile, plan: ImitationPlan,
                    target_duration: float, material, retriever,
                    check: dict, preview_info: dict | None,
                    export: bool, music_info: dict | None = None,
                    music_dir=None, use_music: bool = False,
                    runtime_gate: dict | None = None) -> list[dict]:
    capped = target_duration < float(profile.source.duration) - 0.05
    decisions = [
        {
            "decision": "autoDuration", "value": target_duration,
            "reason": (f"参考 {profile.source.duration:.1f}s 超过 90s 上限，"
                       f"按 90s 出片" if capped
                       else f"默认跟参考时长 {target_duration:.1f}s"),
        },
        {
            "decision": "materialSource",
            "value": ("directory" if material else
                      ("material-library" if retriever is None else "injected")),
            "reason": ("先索引指定素材目录，再按本地库检索"
                       if material else "只用本地素材库，不足时文字卡兜底"),
        },
        {
            "decision": "music",
            "value": _music_value(plan, music_info, music_dir, use_music),
            "reason": _music_reason(plan, music_info, music_dir, use_music),
        },
        {
            "decision": "selfCheck",
            "value": "pass" if check["ok"] else "delivered-with-issues",
            "reason": (f"自检通过（{len(check['warnings'])} 条提示）"
                       if check["ok"] else
                       f"自检有 {len(check['issues'])} 项未解决，已交付报告"),
        },
        {
            "decision": "preview",
            "value": (preview_info or {}).get("seconds", PREVIEW_SECONDS),
            "reason": ("截取成片前段作为样片" if preview_info
                       and preview_info.get("mode") == "trim"
                       else "无 ffmpeg 或未导出，样片退化为完整副本"),
        },
        {
            "decision": "qualityGate",
            "value": (runtime_gate or {}).get("deliveryMode", "minimal"),
            "reason": _gate_reason(runtime_gate),
        },
        {
            "decision": "export",
            "value": bool(export),
            "reason": "一键出片默认导出成片" if export else "仅建工程不导出",
        },
    ]
    return decisions


def _gate_reason(runtime_gate: dict | None) -> str:
    if not runtime_gate:
        return "未执行运行时质量门"
    if runtime_gate.get("ok"):
        if runtime_gate.get("mode") == "allowlist":
            return runtime_gate.get("skippedReason") or "项目在白名单内"
        if runtime_gate.get("mode") == "off":
            return "质量门已关闭"
        return "自检、渲染与违规检查均达标，允许极简交付"
    reasons = runtime_gate.get("reasonsText") or []
    return ("未达标：" + "；".join(reasons[:4])
            if reasons else "未达标，转入人工复核")


# ---------------------------------------------------------------------------
# 违规检查
# ---------------------------------------------------------------------------

def _violations(ir: dict, profile: ReferenceProfile) -> list[dict]:
    """IR 中复用参考源文件/参考原句时记为违规，供 E13-6 质量门统计。"""
    ref = _resolve_path(profile.source.path)
    out: list[dict] = []
    for media in ir.get("media") or []:
        path = _resolve_path(media.get("path"))
        if ref and path == ref:
            out.append({"kind": "reference_media",
                        "path": media.get("path")})
    ref_texts = {_norm_text(b.text) for b in profile.structure.beats
                 if b.text}
    for cap in ir.get("captions") or []:
        text = _norm_text(cap.get("text"))
        if text and len(text) >= 4 and text in ref_texts:
            out.append({"kind": "reference_line",
                        "text": cap.get("text")})
    seen = set()
    unique = []
    for item in out:
        key = (item.get("kind"), item.get("path") or item.get("text"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _resolve_path(path) -> str | None:
    if not path:
        return None
    try:
        return str(Path(path).expanduser().resolve()).lower()
    except OSError:
        return str(path).lower()


def _norm_text(text) -> str:
    return "".join(ch for ch in str(text or "") if ch.isalnum())


# ---------------------------------------------------------------------------
# 输入
# ---------------------------------------------------------------------------

def _load_profile(settings: Settings, reference: Path, *, asr: bool,
                  asr_model: str, language: str | None, log) -> ReferenceProfile:
    if reference.suffix.lower() == ".json":
        raw = json.loads(reference.read_text(encoding="utf-8"))
        profile = ReferenceProfile.from_dict(raw)
        profile.validate()
        log(f"读取已拆解的参考片：{reference}")
        return profile
    return analyze_reference(
        str(reference), use_asr=asr, asr_model=asr_model,
        language=language, concat_bin=settings.concat_bin, log=log,
    )


def _quality_policy(settings: Settings, mode: str | None,
                    allowlist: str | tuple[str, ...] | None,
                    max_check: int | None, max_render: int | None,
                    max_viol: int | None,
                    max_elapsed: float | None) -> QualityPolicy:
    policy = settings.quality_policy()
    if mode:
        policy.mode = mode
    if allowlist is not None:
        if isinstance(allowlist, str):
            policy.allowlist = tuple(
                item.strip() for item in allowlist.split(",")
                if item.strip())
        else:
            policy.allowlist = tuple(allowlist)
    if max_check is not None:
        policy.max_self_check_issues = int(max_check)
    if max_render is not None:
        policy.max_render_issues = int(max_render)
    if max_viol is not None:
        policy.max_violations = int(max_viol)
    if max_elapsed is not None:
        policy.max_elapsed_seconds = float(max_elapsed)
    return policy.normalized()


def _project_name(reference: Path) -> str:
    stem = reference.stem
    if stem.endswith(".reference"):
        stem = stem[: -len(".reference")]
    return stem


def _delivery_dir(reference: Path, out_dir: str | Path | None) -> Path:
    if out_dir:
        return Path(out_dir).expanduser()
    stem = reference.stem
    if stem.endswith(".reference"):
        stem = stem[: -len(".reference")]
    return reference.resolve().parent / f"{stem}-auto"


def _write(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                    encoding="utf-8")


__all__ = ["auto", "PREVIEW_SECONDS", "PROJECT_NAME"]
