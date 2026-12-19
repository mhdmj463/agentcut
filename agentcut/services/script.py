"""脚本驱动服务：解析、检索意图、重排、装配。"""

from __future__ import annotations

import json
from pathlib import Path

from .. import assemble as assemble_mod
from .. import query as query_mod
from .. import rank as rank_mod
from .. import script as script_mod
from ..ir import Plan
from .config import Settings


def parse_script(path: str | Path | None = None, text: str | None = None,
                 out: str | Path | None = None) -> dict:
    if text is not None:
        doc = script_mod.parse_text(text, source="<inline>")
    elif path is not None:
        doc = script_mod.parse_file(path)
    else:
        raise ValueError("需要 path 或 text")
    if out:
        script_mod.dump_units(doc, out)
        doc["out"] = str(Path(out))
    return doc


def build_query(units: str | Path | dict, project: dict | None = None,
                max_candidates: int = 8,
                out: str | Path | None = None) -> dict:
    units_doc = (units if isinstance(units, dict)
                 else script_mod.load_units(units))
    doc = query_mod.build(units_doc, project=project,
                          max_candidates=max_candidates)
    if out:
        query_mod.dump(doc, out)
        doc["out"] = str(Path(out))
    return doc


def rank_plan(plan: str | Path | dict, settings: Settings, n: int = 8,
              top: int = 3, weights: str | Path | None = None,
              no_semantic: bool = False, out: str | Path | None = None) -> dict:
    doc = _load(plan)
    project = doc.get("project") or {}
    weights_doc = rank_mod.load_weights(weights)
    home = settings.library_home()
    units = []
    for q in doc.get("units", []):
        ranked = rank_mod.rank_unit(
            q, home_dir=home, project=project, n=n, top=top,
            weights=weights_doc, no_semantic=no_semantic,
        )
        units.append({
            "unitId": q.get("unitId"),
            "query": q,
            "candidates": [r.to_dict() for r in ranked],
        })
    report = {"project": project, "units": units}
    if out:
        p = Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                     encoding="utf-8")
        report["out"] = str(p)
    return report


def assemble(plan: str | Path | dict, settings: Settings,
             name: str = "script-cut", n: int = 12,
             weights: str | Path | None = None, no_semantic: bool = False,
             captions: bool = True, caption_style: str = "lecture",
             out: str | Path | None = None,
             report: str | Path | None = None, log=None) -> dict:
    doc = _load(plan)
    plan_doc, report_doc = assemble_mod.assemble(
        doc, home_dir=settings.library_home(), name=name,
        no_semantic=no_semantic, weights=rank_mod.load_weights(weights),
        n=n, with_captions=captions, caption_style=caption_style, log=log,
    )
    # 装配产物必须过一遍 IR 校验，HTTP 与 CLI 都不例外
    Plan.from_dict(plan_doc).validate()
    result = {"plan": plan_doc, "report": report_doc,
              "duration": report_doc.get("duration"),
              "out": None, "reportPath": None}
    if out:
        p = Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2),
                     encoding="utf-8")
        result["out"] = str(p)
    if report or out:
        rp = Path(report) if report else Path(out).with_suffix(".report.json")
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report_doc, ensure_ascii=False, indent=2),
                      encoding="utf-8")
        result["reportPath"] = str(rp)
    return result


def _load(src: str | Path | dict) -> dict:
    if isinstance(src, dict):
        return src
    return json.loads(Path(src).read_text(encoding="utf-8"))


__all__ = ["parse_script", "build_query", "rank_plan", "assemble"]
