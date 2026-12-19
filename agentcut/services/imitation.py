"""模仿计划服务：CLI 与 HTTP 共用的薄封装。

读取 ReferenceProfile JSON → 生成模仿计划与 3 个 IR v2 骨架，
写出 `<name>.imitation.json`、`<name>.report.json` 与 `<name>.ir/*.ir.json`。
"""

from __future__ import annotations

import json
from pathlib import Path

from ..imitation import ImitationPlan, build_imitation, map_variant
from ..rank import load_weights
from ..reference.model import ReferenceProfile
from . import library as library_service
from .config import Settings


def build(settings: Settings, profile_path: str | Path, *,
          topic: str = "", duration: float | None = None,
          aspect: str | None = None, fps: float | None = None,
          captions: bool = True, music: bool | None = None,
          use_library: bool = False, out: str | Path | None = None,
          ir_dir: str | Path | None = None) -> dict:
    raw = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    profile = ReferenceProfile.from_dict(raw)
    profile.validate()

    available = None
    if use_library:
        available = int(library_service.stats(settings)["shots"])

    plan = build_imitation(
        profile, topic=topic, duration=duration, aspect=aspect, fps=fps,
        captions=captions, music=music, available_shots=available,
    )
    doc = plan.to_dict()

    out_path = (Path(out) if out else
                Path(profile_path).with_suffix(".imitation.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    report_path = out_path.with_name(out_path.stem + ".report.json")
    report_path.write_text(json.dumps(
        _report_doc(plan), ensure_ascii=False, indent=2), encoding="utf-8")

    folder = (Path(ir_dir) if ir_dir else
              out_path.parent / (out_path.stem + ".ir"))
    folder.mkdir(parents=True, exist_ok=True)
    ir_paths: dict[str, str] = {}
    for variant in plan.variants:
        if variant.ir is None:
            continue
        p = folder / f"{variant.id}.ir.json"
        p.write_text(json.dumps(variant.ir, ensure_ascii=False, indent=2),
                     encoding="utf-8")
        ir_paths[variant.id] = str(p)

    return {
        "plan": doc,
        "out": str(out_path),
        "reportPath": str(report_path),
        "irDir": str(folder),
        "irPaths": ir_paths,
        "summary": {
            "targetDuration": plan.target.duration,
            "canvas": f"{plan.target.width}x{plan.target.height}",
            "variants": [{
                "id": v.id,
                "name": v.name,
                "beatCount": v.estimate.beat_count,
                "shotsNeeded": v.estimate.shots_needed,
                "textCards": v.estimate.text_cards,
                "gaps": v.estimate.gaps,
                "renderSeconds": v.estimate.render_seconds,
            } for v in plan.variants],
        },
    }


def _report_doc(plan: ImitationPlan) -> dict:
    doc = plan.to_dict()
    variants = doc["variants"]
    return {
        "version": "1.0",
        "kind": "imitation_report",
        "target": {
            "topic": plan.target.topic,
            "duration": plan.target.duration,
            "canvas": f"{plan.target.width}x{plan.target.height}",
            "aspect": plan.target.aspect,
        },
        "report": doc["report"],
        "variants": [{
            "id": v["id"],
            "name": v["name"],
            "estimate": v["estimate"],
            "keep": v["keep"],
            "change": v["change"],
            "gaps": v["gaps"],
        } for v in variants],
        "constraints": dict(plan.constraints),
    }


def map_plan(settings: Settings, plan_path: str | Path, *,
             variant_id: str | None = None, n: int = 8,
             weights: str | Path | None = None, no_semantic: bool = False,
             allow_free_stock: bool = False, retriever=None,
             out: str | Path | None = None,
             report: str | Path | None = None, log=print) -> dict:
    """把模仿计划的一个方案映射到本地素材，写出 IR 与映射报告。"""
    raw = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    plan = ImitationPlan.from_dict(raw)
    plan.validate()
    result = map_variant(
        plan, variant_id, home_dir=settings.library_home(), n=n,
        weights=load_weights(weights), no_semantic=no_semantic,
        allow_free_stock=allow_free_stock, retriever=retriever, log=log,
    )

    base = Path(plan_path)
    out_path = (Path(out) if out else
                base.with_name(f"{base.stem}.mapped.{result.variant}.ir.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result.ir, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    if report:
        report_path = Path(report)
    else:
        name = out_path.name
        if name.endswith(".ir.json"):
            name = name[:-len(".ir.json")] + ".report.json"
        else:
            name = out_path.stem + ".report.json"
        report_path = out_path.with_name(name)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result.report["sourcePlan"] = str(base)
    result.report["irPath"] = str(out_path)
    report_path.write_text(
        json.dumps(result.report, ensure_ascii=False, indent=2),
        encoding="utf-8")

    return {
        "variant": result.variant,
        "ir": result.ir,
        "report": result.report,
        "out": str(out_path),
        "reportPath": str(report_path),
    }


__all__ = ["build", "map_plan"]
