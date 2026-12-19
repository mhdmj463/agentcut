"""E13-8 评测集初始化：从参考片/Profile 生成可复现的 suite。

输入可以是一个目录、单个视频或已拆解的 ReferenceProfile JSON。产出：

    <out>/
    ├─ suite.json                 # imitation_eval_suite 清单
    ├─ profiles/<id>.reference.json
    ├─ truth/<id>.truth.json      # 由 profile 派生，需人工复核
    ├─ human/<id>.human.json      # 空评分模板
    └─ baseline.json              # 首轮 reference 指标 + 阈值快照

注意：truth 模板直接取 profile 的节拍/镜头长度/景别，只能作为
**自洽基线**，不能当作人工真值。人工修订并补齐 human 后，再跑
`eval suite` 才是有意义的评测。

视频输入会调用 E13-1 的 `analyze_reference`；JSON 输入直接复用已有
Profile，适合没有 ASR 模型或需要快速搭集的场景。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from ..reference import analyze_reference
from ..reference.model import ReferenceProfile
from .quality import (THRESHOLDS, THRESHOLDS_VERSION, evaluate_suite,
                      thresholds_fingerprint)

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
SUITE_NAME = "suite.json"
BASELINE_NAME = "baseline.json"


def init_suite(references: str | Path | Iterable[str | Path],
               out_dir: str | Path, *, split: str | None = None,
               asr: bool = True, asr_model: str = "base",
               language: str | None = None, concat_bin: str | None = None,
               run_baseline: bool = True,
               log=print) -> dict[str, Any]:
    """生成评测集骨架；返回 suite 路径、case 列表与基线。"""
    out = Path(out_dir).expanduser()
    refs = _expand(references)
    if not refs:
        raise ValueError("没有找到参考视频或 Profile JSON")

    for sub in ("profiles", "truth", "human"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    cases: list[dict] = []
    used: set[str] = set()
    for ref in refs:
        case_id = _unique_id(_safe_id(ref), used)
        profile_doc, source_kind = _profile_for(
            ref, asr=asr, asr_model=asr_model, language=language,
            concat_bin=concat_bin, log=log)
        profile_path = out / "profiles" / f"{case_id}.reference.json"
        truth_path = out / "truth" / f"{case_id}.truth.json"
        human_path = out / "human" / f"{case_id}.human.json"
        _write(profile_path, profile_doc)
        _write(truth_path, truth_template(profile_doc, source=ref.name))
        _write(human_path, human_template())
        cases.append({
            "id": case_id,
            "split": split,
            "profile": _rel(profile_path, out),
            "truth": _rel(truth_path, out),
            "human": _rel(human_path, out),
            "sourceKind": source_kind,
        })
        log(f"生成 case {case_id}（{source_kind}）")
    suite = {
        "version": "1.0",
        "kind": "imitation_eval_suite",
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "cases": cases,
        "instructions": {
            "truth": "模板由 ReferenceProfile 派生，只用于自洽基线；"
                     "请人工修订节拍角色、镜头长度与景别分布",
            "human": "填写 likeness(1–5) / wouldPublish / manualEdits / "
                     "crashRecovery；保持 null 表示未评分",
            "artifacts": "跑完 auto 后，把 plan/mapping/ir/autoReport "
                         "填进 case 即可评测模仿与全自动指标",
        },
    }
    suite_path = out / SUITE_NAME
    _write(suite_path, suite)

    baseline = None
    if run_baseline:
        report = evaluate_suite(suite_path)
        baseline = {
            "version": "1.0",
            "kind": "eval_baseline",
            "suite": suite_path.name,
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "note": "truth 为 Profile 派生模板，reference 指标是自洽基线，"
                    "不代表人工真值准确率",
            "thresholds": THRESHOLDS,
            "thresholdsVersion": THRESHOLDS_VERSION,
            "thresholdsFingerprint": thresholds_fingerprint(),
            "report": report,
        }
        _write(out / BASELINE_NAME, baseline)
        log(f"首轮基线：{'通过' if report['gate']['ok'] else '未通过'}"
            f"（skipped {len(report['gate']['skipped'])}）")

    return {
        "suite": str(suite_path),
        "cases": cases,
        "baseline": baseline,
    }


def truth_template(profile: dict, *, source: str = "") -> dict:
    structure = profile.get("structure") or {}
    pacing = profile.get("pacing") or {}
    visual = profile.get("visual") or {}
    beats = [{
        "start": b.get("start"), "end": b.get("end"),
        "role": b.get("role"),
    } for b in structure.get("beats") or []]
    return {
        "version": "1.0",
        "kind": "reference_truth",
        "generatedFrom": source or "ReferenceProfile",
        "reviewRequired": True,
        "note": "由 ReferenceProfile 派生，请人工复核后再作为真值",
        "beats": beats,
        "shotLengths": list(pacing.get("shotLengths") or []),
        "shotSizeDistribution": dict(
            visual.get("shotSizeDistribution") or {}),
    }


def human_template() -> dict:
    return {
        "reviewRequired": True,
        "likeness": None,
        "wouldPublish": None,
        "manualEdits": None,
        "crashRecovery": None,
    }


def _profile_for(ref: Path, *, asr: bool, asr_model: str,
                 language: str | None, concat_bin: str | None,
                 log) -> tuple[dict, str]:
    if ref.suffix.lower() == ".json":
        doc = json.loads(ref.read_text(encoding="utf-8"))
        ReferenceProfile.from_dict(doc).validate()
        return doc, "profile"
    if ref.suffix.lower() not in VIDEO_EXTS:
        raise ValueError(f"不支持的输入：{ref.name}")
    profile = analyze_reference(
        str(ref), use_asr=asr, asr_model=asr_model,
        language=language, concat_bin=concat_bin, log=log)
    return profile.to_dict(), "video"


def _expand(references: str | Path | Iterable[str | Path]) -> list[Path]:
    if isinstance(references, (str, Path)):
        items = [Path(references)]
    else:
        items = [Path(p) for p in references]
    out: list[Path] = []
    for item in items:
        if item.is_dir():
            files = sorted(
                f for f in item.iterdir()
                if f.is_file() and not f.name.startswith(".")
                and (f.suffix.lower() == ".json"
                     or f.suffix.lower() in VIDEO_EXTS))
            out.extend(files)
        elif item.is_file():
            out.append(item)
        else:
            raise FileNotFoundError(f"参考输入不存在：{item}")
    return out


def _safe_id(path: Path) -> str:
    stem = path.name
    for suffix in (".reference.json",):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    else:
        if stem.lower().endswith(".json"):
            stem = stem[: -len(".json")]
        else:
            stem = path.stem
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", stem).strip("-_")
    return cleaned or "case"


def _unique_id(base: str, used: set[str]) -> str:
    candidate = base
    i = 2
    while candidate in used:
        candidate = f"{base}-{i}"
        i += 1
    used.add(candidate)
    return candidate


def _rel(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix()


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                    encoding="utf-8")


__all__ = [
    "VIDEO_EXTS", "SUITE_NAME", "BASELINE_NAME",
    "init_suite", "truth_template", "human_template",
]
