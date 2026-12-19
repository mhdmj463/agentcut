"""E13-6 质量门与批量评测（拆解 / 模仿 / 全自动）。

阈值取自 `docs/p2-07-reference-imitation.md` §8：

| 组 | 指标 | 目标 |
|---|---|---|
| reference | roleRecall | ≥ 0.8 |
| reference | pacingDistance | ≤ 0.2 |
| reference | shotSizeL1 | ≤ 0.15 |
| reference | styleCosine | ≥ 0.75 |
| reference | lowConfidenceRatio | ≤ 0.2 |
| imitation | structureAlignment | ≥ 0.7 |
| imitation | likeness | ≥ 3.5 |
| imitation | wouldPublish | ≥ 0.6 |
| imitation | gapRate | ≤ 0.15 |
| auto | completionRate | ≥ 0.9 |
| auto | firstOutputSeconds | 记录 |
| auto | manualEdits | ≤ 3 |
| auto | crashRecovery | = 1.0 |
| auto | violationRate | = 0 |

缺失的指标记为 skipped，不参与通过/失败；`strict=True` 时缺失即失败。
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .imitation import evaluate_auto, evaluate_imitation
from .metrics import bootstrap_ci
from .reference import evaluate_reference

THRESHOLDS: dict[str, dict[str, tuple[str, float | None]]] = {
    "reference": {
        "roleRecall": ("min", 0.8),
        "pacingDistance": ("max", 0.2),
        "shotSizeL1": ("max", 0.15),
        "styleCosine": ("min", 0.75),
        "lowConfidenceRatio": ("max", 0.2),
    },
    "imitation": {
        "structureAlignment": ("min", 0.7),
        "likeness": ("min", 3.5),
        "wouldPublish": ("min", 0.6),
        "gapRate": ("max", 0.15),
    },
    "auto": {
        "completionRate": ("min", 0.9),
        "firstOutputSeconds": ("record", None),
        "manualEdits": ("max", 3),
        "crashRecovery": ("min", 1.0),
        "violationRate": ("max", 0.0),
    },
}

# P4-5 冻结版本：改动阈值必须同时升级版本号并更新发布说明。
THRESHOLDS_VERSION = "2026.12-p4.5"


def thresholds_fingerprint() -> str:
    """阈值的稳定指纹，用于报告与发布说明对齐。"""
    payload = json.dumps(
        {"version": THRESHOLDS_VERSION, "thresholds": THRESHOLDS},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def gate(report: dict[str, Any], thresholds: dict | None = None,
         *, strict: bool = False) -> dict[str, Any]:
    """按阈值判定评测报告是否可通过。"""
    specs = thresholds or THRESHOLDS
    metrics: dict[str, dict] = {}
    ok = True
    skipped: list[str] = []

    for group, items in specs.items():
        for metric, (op, target) in items.items():
            key = f"{group}.{metric}"
            value = _metric_value(report, group, metric)
            if op == "record":
                metrics[key] = {
                    "value": value, "target": None, "status": "record",
                    "pass": True,
                }
                if value is None:
                    skipped.append(key)
                continue
            if value is None:
                status = "skipped"
                passed = not strict
                skipped.append(key)
            else:
                passed = _compare(float(value), op, float(target))
                status = "pass" if passed else "fail"
            metrics[key] = {
                "value": value, "target": target, "op": op,
                "status": status, "pass": passed,
            }
            if not passed:
                ok = False

    return {"ok": ok, "strict": strict, "metrics": metrics,
            "skipped": skipped}


def evaluate_suite(suite_path: str | Path, *,
                   split: str | None = None,
                   thresholds: dict | None = None,
                   strict: bool = False) -> dict[str, Any]:
    """跑一份 suite 清单，聚合三组指标并附加质量门。"""
    path = Path(suite_path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("kind") not in (None, "imitation_eval_suite"):
        raise ValueError(f"{path} 不是 imitation_eval_suite")
    base = path.parent
    cases = [c for c in (raw.get("cases") or [])
             if not split or c.get("split") in (None, split)]
    if not cases:
        raise ValueError(f"{path} 没有可评测的 case")

    ref_values: dict[str, list[float]] = defaultdict(list)
    imit_values: dict[str, list[float]] = defaultdict(list)
    auto_values: dict[str, list[float]] = defaultdict(list)
    violation_count = 0
    per_case: list[dict] = []

    for case in cases:
        cid = str(case.get("id") or f"case_{len(per_case) + 1}")
        profile = _load_optional(base, case.get("profile"))
        truth = _load_optional(base, case.get("truth"))
        plan = _load_optional(base, case.get("plan"))
        mapping = _load_optional(base, case.get("mapping"))
        auto_report = _load_optional(base, case.get("autoReport")
                                     or case.get("auto"))
        human = _load_optional(base, case.get("human"))
        ir = _load_optional(base, case.get("ir"))

        row: dict[str, Any] = {"id": cid, "split": case.get("split")}
        if profile and truth:
            ref = evaluate_reference(profile, truth)
            row["reference"] = ref["metrics"]
            _collect(ref_values, ref["metrics"])
        if profile and plan:
            mapping_doc = mapping
            variant = case.get("variant")
            if auto_report:
                auto_mapping = auto_report.get("mapping") or {}
                if mapping_doc is None:
                    mapping_doc = auto_mapping or None
                variant = variant or auto_mapping.get("variant")
            imit = evaluate_imitation(
                profile, plan, mapping=mapping_doc, human=human,
                variant=variant)
            row["imitation"] = imit["metrics"]
            _collect(imit_values, imit["metrics"])
        if auto_report:
            auto = evaluate_auto(auto_report, profile=profile, ir=ir,
                                 human=human)
            row["auto"] = auto["metrics"]
            _collect(auto_values, auto["metrics"])
            violation_count += int(auto["metrics"].get("violationCount") or 0)
        per_case.append(row)

    report: dict[str, Any] = {
        "version": "1.0",
        "kind": "imitation_eval_report",
        "suite": str(path),
        "split": split,
        "cases": len(cases),
        "reference": _aggregate_group(ref_values),
        "imitation": _aggregate_group(imit_values),
        "auto": _aggregate_auto(auto_values, violation_count, len(cases)),
        "perCase": per_case,
        "thresholds": {
            "version": THRESHOLDS_VERSION,
            "fingerprint": thresholds_fingerprint(),
        },
    }
    report["gate"] = gate(report, thresholds, strict=strict)
    return report


def write_report(report: dict, out_dir: str | Path | None = None) -> Path:
    base = Path(out_dir) if out_dir else (
        Path(__file__).resolve().parents[2] / "eval" / "reports")
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = base / f"{stamp}-imitation-eval.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def print_summary(report: dict) -> None:
    print(f"评测 case {report['cases']} 个")
    _print_group("拆解", report.get("reference") or {})
    _print_group("模仿", report.get("imitation") or {})
    auto = report.get("auto") or {}
    if auto:
        print("全自动")
        for key in ("completionRate", "firstOutputSeconds", "manualEdits",
                    "crashRecovery", "violationRate"):
            item = auto.get(key)
            if isinstance(item, dict) and item.get("mean") is not None:
                ci = item.get("ci95") or [None, None]
                extra = (f"  p90={item['p90']}"
                         if item.get("p90") is not None else "")
                print(f"  {key:<20} {item['mean']:.3f} "
                      f"[{ci[0]:.3f}, {ci[1]:.3f}]{extra}")
        if auto.get("violationCount") is not None:
            print(f"  {'violationCount':<20} {auto['violationCount']}")
    g = report.get("gate") or {}
    print(f"\n质量门 {'通过' if g.get('ok') else '未通过'}"
          f"（skipped {len(g.get('skipped') or [])}）")
    for key, item in (g.get("metrics") or {}).items():
        if item["status"] in ("fail", "skipped"):
            print(f"  {item['status']:<8} {key}  value={item.get('value')} "
                  f"target={item.get('target')}")


# ---------------------------------------------------------------------------
# 聚合
# ---------------------------------------------------------------------------

def _aggregate_group(values: dict[str, list[float]]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for key, items in values.items():
        if not items:
            continue
        mean = sum(items) / len(items)
        lo, hi = bootstrap_ci(items)
        out[key] = {"mean": round(mean, 4),
                    "ci95": [round(lo, 4), round(hi, 4)],
                    "n": len(items)}
    return out


def _aggregate_auto(values: dict[str, list[float]], violations: int,
                    cases: int) -> dict[str, Any]:
    out = _aggregate_group(values)
    out["violationCount"] = violations
    out["cases"] = cases
    first = values.get("firstOutputSeconds") or []
    if first:
        ordered = sorted(first)
        idx = min(len(ordered) - 1, int(round(0.9 * (len(ordered) - 1))))
        out["firstOutputSeconds"]["p90"] = round(ordered[idx], 3)
    return out


def _collect(target: dict[str, list[float]],
             metrics: dict[str, Any]) -> None:
    for key, value in metrics.items():
        if isinstance(value, bool):
            target[key].append(1.0 if value else 0.0)
        elif isinstance(value, (int, float)):
            target[key].append(float(value))


def _metric_value(report: dict, group: str, metric: str) -> float | None:
    group_doc = report.get(group) or {}
    item = group_doc.get(metric)
    if isinstance(item, dict):
        item = item.get("mean")
    elif item is None:
        item = (report.get("metrics") or {}).get(metric)
    if isinstance(item, bool):
        return 1.0 if item else 0.0
    if isinstance(item, (int, float)):
        return float(item)
    return None


def _compare(value: float, op: str, target: float) -> bool:
    if op == "min":
        return value >= target - 1e-9
    if op == "max":
        return value <= target + 1e-9
    return True


def _load_optional(base: Path, value: Any) -> dict | None:
    if value is None or isinstance(value, dict):
        return value
    file = Path(value)
    if not file.is_absolute():
        file = base / file
    if not file.is_file():
        raise FileNotFoundError(f"评测输入不存在：{file}")
    return json.loads(file.read_text(encoding="utf-8"))


def _print_group(title: str, group: dict) -> None:
    if not group:
        return
    print(title)
    for key, item in group.items():
        if not isinstance(item, dict) or item.get("mean") is None:
            continue
        ci = item.get("ci95") or [None, None]
        print(f"  {key:<20} {item['mean']:.3f} "
              f"[{ci[0]:.3f}, {ci[1]:.3f}]  n={item.get('n')}")


__all__ = [
    "THRESHOLDS", "THRESHOLDS_VERSION", "thresholds_fingerprint",
    "gate", "evaluate_suite", "write_report", "print_summary",
]
