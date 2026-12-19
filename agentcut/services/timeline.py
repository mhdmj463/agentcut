"""时间线服务：构建、读取、导出、diff、锁定、局部重生成。

CLI 与 HTTP 共用。片段级改动仍落在 IR 上，服务层只做编排与序列化。
"""

from __future__ import annotations

import copy
import datetime
import json
from pathlib import Path
from typing import Any

from .. import diff as diff_mod
from .. import lock as lock_mod
from .. import rank, regen as regen_mod
from ..executor import (BuildResult, build as executor_build, verify,
                        unique_project_name)
from ..ir import Plan, PlanError
from ..ir_v2 import V2Plan, version_major
from .config import Settings, emit


def _load_plan(src: str | Path | dict[str, Any]) -> Plan:
    if isinstance(src, dict):
        doc = src
    else:
        doc = json.loads(Path(src).read_text(encoding="utf-8"))
    if version_major(doc.get("irVersion") or "1.0") == 2:
        plan = V2Plan.from_dict(doc)
    else:
        plan = Plan.from_dict(doc)
    plan.validate()
    return plan


def _load_doc(src: str | Path | dict[str, Any]) -> dict:
    if isinstance(src, dict):
        return src
    return json.loads(Path(src).read_text(encoding="utf-8"))


def _build_dict(result: BuildResult, fps: int | None = None) -> dict:
    out = {
        "folder": result.folder,
        "output": result.output,
        "expectedDuration": round(result.expected_duration, 3),
        "issues": result.issues,
        "ok": result.ok,
    }
    if fps:
        out["fps"] = fps
        out["expectedFrames"] = int(round(result.expected_duration * fps))
    return out


def preflight(settings: Settings, plan: str | Path | dict,
              location: str | None = None,
              name: str | None = None) -> dict:
    """导出前检查：IR、片段、素材、工程名与质量提示。"""
    p = _load_plan(plan)
    loc = Path(location or settings.location)
    requested = name or f"{p.name}-{datetime.datetime.now():%H%M%S}"
    resolved = unique_project_name(str(loc), requested)
    renamed = resolved != requested
    folder = loc / resolved

    missing = [
        m.path for m in p.media
        if not Path(m.path).expanduser().exists()
    ]
    checks = [
        {
            "id": "ir",
            "label": "IR 校验",
            "status": "ok",
            "detail": f"{p.name} · {p.width}x{p.height}@{p.fps} · "
                      f"{p.duration:.1f}s",
        },
        {
            "id": "clips",
            "label": "片段完整性",
            "status": "ok" if p.clips else "error",
            "detail": f"{len(p.clips)} 个片段" if p.clips else "时间线没有片段",
        },
        {
            "id": "media",
            "label": "素材可用",
            "status": "error" if missing else "ok",
            "detail": (f"缺失 {len(missing)} 个：" +
                       "、".join(Path(m).name for m in missing[:3]))
                      if missing else f"{len(p.media)} 个素材均在本地",
        },
        {
            "id": "name",
            "label": "工程名",
            "status": "warn" if renamed else "ok",
            "detail": (f"同名工程已存在，将使用 {resolved}"
                       if renamed else f"将创建 {resolved}"),
        },
        {
            "id": "quality",
            "label": "质量提示",
            "status": "info",
            "detail": "手动导出不经过自动质量门；构建后会做时间线回读校验"
                      f"（运行时质量门 {settings.quality_mode}）",
        },
    ]
    return {
        "ok": all(c["status"] != "error" for c in checks),
        "checks": checks,
        "folder": str(folder),
        "output": str(folder / "out.mp4"),
        "projectName": resolved,
        "requestedName": requested,
        "renamed": renamed,
        "width": p.width,
        "height": p.height,
        "fps": p.fps,
        "duration": round(p.duration, 3),
        "clips": len(p.clips),
        "missingMedia": missing,
    }


def build(settings: Settings, plan: str | Path | dict,
          name: str | None = None, location: str | None = None,
          export: bool = True, log=print) -> dict:
    p = _load_plan(plan)
    emit(log, f"建工程 {name or p.name}（{len(p.clips)} 片段）")
    with settings.adapter() as a:
        result = executor_build(a, p, location=location or settings.location,
                                name=name, export=export)
    emit(log, "校验通过" if result.ok else f"校验未通过：{len(result.issues)} 项")
    return _build_dict(result, p.fps)


def inspect(settings: Settings, folder: str,
            plan: str | Path | dict | None = None) -> dict:
    with settings.adapter() as a:
        summary = a.read(folder)
        issues = verify(a, folder, _load_plan(plan)) if plan is not None else []
    return {
        "folder": folder,
        "project": summary.get("project") or {},
        "timeline": summary.get("timeline") or {},
        "media": summary.get("media") or [],
        "issues": issues,
        "consistent": not issues if plan is not None else None,
    }


def export(settings: Settings, folder: str, output: str | None = None,
           width: int | None = None, height: int | None = None,
           fps: int | None = None, log=print) -> dict:
    """加载已有工程并导出。画幅/帧率缺省时读工程自身设置。"""
    with settings.adapter() as a:
        summary = a.read(folder)
        project = summary.get("project") or {}
        w = int(width or project.get("width") or 1920)
        h = int(height or project.get("height") or 1080)
        f = int(fps or project.get("fps") or 30)
        out = output or str(Path(folder) / "out.mp4")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        emit(log, f"导出 {folder} → {out}（{w}x{h}@{f}）", progress=0.0)

        def on_progress(st: dict) -> None:
            frac = st.get("fraction")
            stage = st.get("stage") or st.get("state") or ""
            if isinstance(frac, (int, float)):
                emit(log, f"导出 {stage} {frac:.0%}", progress=float(frac))
            else:
                emit(log, f"导出 {stage}")

        file = a.export(folder, out, width=w, height=h, fps=f,
                        progress=on_progress)
    emit(log, f"导出完成 {file}", progress=1.0)
    return {"folder": folder, "output": file,
            "width": w, "height": h, "fps": f}


def diff(a: str | Path | dict, b: str | Path | dict,
         reject: set[int] | None = None) -> dict:
    report = diff_mod.compute(_load_doc(a), _load_doc(b))
    if reject:
        diff_mod.apply_decisions(report, reject)
    return report


def merge_diff(base: str | Path | dict, next_plan: str | Path | dict,
               reject: set[int]) -> dict:
    """逐条接受/拒绝后的合并 IR。reject 为空即全部接受。"""
    doc, report = diff_mod.merge_choices(
        _load_doc(base), _load_doc(next_plan), reject)
    Plan.from_dict(doc).validate()
    return {"plan": doc, "report": report}


def load_plan(path: str, validate: bool = True) -> dict:
    doc = _load_doc(path)
    if validate:
        Plan.from_dict(doc).validate()
    return doc


def save_plan(doc: dict, path: str | Path) -> dict:
    Plan.from_dict(doc).validate()
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return {"path": str(out)}


def proxy(settings: Settings, plan: str | Path | dict, width: int = 480,
          fps: int = 15, crf: int = 30, name: str | None = None,
          location: str | None = None, log=print) -> dict:
    """低码率预览片：只用于时间线显示，正式导出仍走原分辨率。"""
    doc = _load_doc(plan)
    source = _load_plan(doc)
    width = max(160, min(int(width), source.width))
    height = int(round(source.height * width / max(1, source.width)))
    height += height % 2
    scaled = copy.deepcopy(doc)
    scaled.setdefault("project", {})
    scaled["project"].update({"width": width, "height": height,
                              "fps": int(fps)})
    proxy_plan = Plan.from_dict(scaled)
    proxy_plan.validate()

    proxy_name = name or (
        f"{proxy_plan.name}-proxy-{datetime.datetime.now():%H%M%S}")
    emit(log, f"生成预览 {width}x{height}@{fps}（{proxy_name}）", progress=0.0)
    with settings.adapter() as a:
        result = executor_build(
            a, proxy_plan, location=location or settings.location,
            name=proxy_name, export=True, crf=crf)
    return {**_build_dict(result, proxy_plan.fps),
            "width": width, "height": height, "fps": proxy_plan.fps,
            "duration": round(proxy_plan.duration, 3)}


def list_projects(settings: Settings, root: str | None = None,
                  limit: int = 100) -> dict:
    base = Path(root or settings.location)
    items = []
    if base.is_dir():
        for d in base.iterdir():
            if not d.is_dir() or not (d / "concat.json").is_file():
                continue
            out = d / "out.mp4"
            items.append({
                "name": d.name,
                "folder": str(d),
                "modifiedAt": d.stat().st_mtime,
                "hasOutput": out.is_file(),
                "outputSize": out.stat().st_size if out.is_file() else 0,
            })
    items.sort(key=lambda x: x["modifiedAt"], reverse=True)
    return {"root": str(base), "projects": items[:limit]}


def lock(plan: str | Path | dict, units: set[int], unlock: bool = False,
         out: str | Path | None = None) -> dict:
    doc = _load_doc(plan)
    changed = lock_mod.set_locked(doc, units, locked=not unlock)
    if changed:
        target = out or (plan if isinstance(plan, (str, Path)) else None)
        if target is None:
            raise ValueError("没有可写出的路径：请提供 out")
        out_path = lock_mod.save(doc, target)
    else:
        out_path = None
    return {
        "units": sorted(changed),
        "locked": not unlock,
        "out": str(out_path) if out_path else None,
        "document": doc,
    }


def regen(base: str | Path | dict, query_plan: str | Path | dict,
          units: list[int], out: str | Path | None = None,
          report_path: str | Path | None = None,
          settings: Settings | None = None,
          weights: str | Path | None = None, n: int = 12,
          no_semantic: bool = False, force: bool = False,
          shot_id: int | None = None) -> dict:
    settings = settings or Settings()
    doc = _load_doc(base)
    qp = _load_doc(query_plan)
    weights_doc = rank.load_weights(weights)
    reports = []
    for unit in units:
        doc, rep = regen_mod.regen(
            doc, qp, unit, home_dir=settings.library_home(),
            no_semantic=no_semantic, weights=weights_doc, n=n, force=force,
            shot_id=shot_id,
        )
        reports.append(rep)
    result = {"reports": reports, "document": doc, "out": None}
    if out:
        result["out"] = str(lock_mod.save(doc, out))
    if report_path:
        p = Path(report_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(reports, ensure_ascii=False, indent=2),
                     encoding="utf-8")
        result["reportPath"] = str(p)
    return result


__all__ = [
    "build", "inspect", "export", "diff", "lock", "regen",
    "PlanError",
]
