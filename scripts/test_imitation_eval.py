"""E13-6 评测与质量门回归测试。

    python scripts/test_imitation_eval.py

覆盖：拆解准确性（角色召回/节奏 JS/景别 L1/低置信度）、模仿结构对齐与
缺口、全自动完成率/出片耗时/人工修改/违规、suite 聚合、质量门与 CLI。
不依赖真实 Concat、ASR 或素材库。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.eval.cli import main as eval_main  # noqa: E402
from agentcut.eval.cases import init_suite, truth_template  # noqa: E402
from agentcut.eval.imitation import (  # noqa: E402
    dtw_similarity, evaluate_auto, evaluate_imitation, lcs_ratio,
)
from agentcut.eval.quality import (  # noqa: E402
    evaluate_suite, gate, write_report,
)
from agentcut.eval.reference import evaluate_reference  # noqa: E402
from agentcut.imitation import (  # noqa: E402
    attach_captions, build_imitation, map_variant,
)
from scripts.test_imitation import load_profile  # noqa: E402
from scripts.test_imitation_auto import FileRetriever  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def profile_doc() -> dict:
    return load_profile().to_dict()


def truth_doc(profile: dict | None = None) -> dict:
    profile = profile or profile_doc()
    return {
        "version": "1.0",
        "kind": "reference_truth",
        "beats": copy.deepcopy(profile["structure"]["beats"]),
        "shotLengths": list(profile["pacing"]["shotLengths"]),
        "shotSizeDistribution": dict(
            profile["visual"]["shotSizeDistribution"]),
        "styleVector": [0.1, 0.2, 0.3],
    }


def make_plan(profile: dict, tmp: Path, *, duration: float = 15.0):
    ref = load_profile(profile)
    plan = build_imitation(ref, topic="手机摄影", duration=duration)
    mapped = map_variant(plan, retriever=FileRetriever(tmp / "clips"))
    return plan, mapped


def test_reference() -> None:
    print("\n[1] 拆解准确性指标")
    profile = profile_doc()
    truth = truth_doc(profile)
    result = evaluate_reference(profile, truth)
    m = result["metrics"]
    check("角色召回 1.0", m["roleRecall"] == 1.0, str(m))
    check("节奏距离 0", m["pacingDistance"] == 0.0, str(m))
    check("景别 L1=0", m["shotSizeL1"] == 0.0, str(m))
    check("低置信度占比 0", m["lowConfidenceRatio"] == 0.0, str(m))
    check("无风格向量时为 None", m["styleCosine"] is None, str(m))
    check("质量门通过（未测项跳过）", gate(result)["ok"], str(gate(result)))
    check("跳过风格余弦",
          "reference.styleCosine" in gate(result)["skipped"])
    check("strict 模式缺失即失败", not gate(result, strict=True)["ok"])

    bad = copy.deepcopy(truth)
    bad["beats"][0]["role"] = "cta"
    bad["shotLengths"] = [6.0, 1.0]
    bad["shotSizeDistribution"] = {"全景": 1.0}
    bad_profile = copy.deepcopy(profile)
    bad_profile["confidence"] = {k: 0.3
                                 for k in bad_profile["confidence"]}
    broken = evaluate_reference(bad_profile, bad)
    bm = broken["metrics"]
    check("角色召回下降", bm["roleRecall"] < 1.0, str(bm))
    check("节奏距离变大", bm["pacingDistance"] > 0.2, str(bm))
    check("景别 L1 变大", bm["shotSizeL1"] > 0.15, str(bm))
    check("低置信度占比 1", bm["lowConfidenceRatio"] == 1.0, str(bm))
    check("质量门未通过", not gate(broken)["ok"], str(gate(broken)))


def test_imitation() -> None:
    print("\n[2] 模仿质量指标")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile = profile_doc()
        plan, mapped = make_plan(profile, base)
        human = {"likeness": 4.2, "wouldPublish": True}
        result = evaluate_imitation(
            profile, plan.to_dict(), mapping=mapped.report, human=human)
        m = result["metrics"]
        check("默认评测推荐方案", result["variant"] == "faithful",
              result["variant"])
        check("结构对齐 >=0.7", m["structureAlignment"] >= 0.7, str(m))
        check("角色 LCS=1", m["roleLcs"] == 1.0, str(m))
        check("时长相似度 >=0.9", m["durationSimilarity"] >= 0.9, str(m))
        check("缺口率 0", m["gapRate"] == 0.0, str(m))
        check("人工像不像 4.2", m["likeness"] == 4.2, str(m))
        check("愿意发布", m["wouldPublish"] is True, str(m))
        check("质量门通过", gate(result)["ok"], str(gate(result)))

        fast = evaluate_imitation(profile, plan.to_dict(),
                                  mapping=mapped.report, variant="fast")
        check("fast 方案节拍更少",
              fast["detail"]["variantBeats"]
              < fast["detail"]["sourceBeats"], str(fast["detail"]))
        check("fast 角色 LCS <1", fast["metrics"]["roleLcs"] < 1.0,
              str(fast["metrics"]))

        no_map = evaluate_imitation(profile, plan.to_dict())
        check("无映射时缺口率 None", no_map["metrics"]["gapRate"] is None)


def test_auto() -> None:
    print("\n[3] 零基础全自动指标")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile = profile_doc()
        plan, mapped = make_plan(profile, base)
        ir = attach_captions(
            mapped.ir, plan.variants[0].beats, plan.target)
        report = {
            "ok": True,
            "checks": {"ok": True},
            "render": {"issues": []},
            "timing": {"elapsedSeconds": 12.5},
            "violations": [],
        }
        human = {"manualEdits": 1, "crashRecovery": True}
        result = evaluate_auto(report, profile=profile, ir=ir, human=human)
        m = result["metrics"]
        check("一键完成", m["completed"] is True, str(m))
        check("完成率 1", m["completionRate"] == 1.0, str(m))
        check("首次出片 12.5s", m["firstOutputSeconds"] == 12.5, str(m))
        check("人工修改 1 次", m["manualEdits"] == 1, str(m))
        check("崩溃恢复", m["crashRecovery"] is True, str(m))
        check("无违规", m["violationRate"] == 0.0, str(m))
        check("质量门通过", gate(result)["ok"], str(gate(result)))

        copied = copy.deepcopy(ir)
        copied["media"][0]["path"] = profile["source"]["path"]
        bad = evaluate_auto(report, profile=profile, ir=copied)
        check("复用参考画面被判违规",
              bad["metrics"]["violationRate"] == 1.0, str(bad["metrics"]))
        kinds = {v["kind"] for v in bad["detail"]["violations"]}
        check("违规类型为 reference_media",
              "reference_media" in kinds, str(kinds))

        line_ir = copy.deepcopy(ir)
        line_ir["captions"][0]["text"] = profile["structure"]["beats"][0]["text"]
        line_bad = evaluate_auto(report, profile=profile, ir=line_ir)
        check("复制参考台词被判违规",
              any(v["kind"] == "reference_line"
                  for v in line_bad["detail"]["violations"]),
              str(line_bad["detail"]["violations"]))


def test_lcs_dtw() -> None:
    print("\n[4] 序列对齐工具")
    check("完全相同 LCS=1", lcs_ratio(["a", "b"], ["a", "b"]) == 1.0)
    check("子序列 LCS=0.5", lcs_ratio(["a", "b"], ["a"]) == 0.5)
    check("DTW 相同=1", abs(dtw_similarity([1, 2], [1, 2]) - 1.0) < 1e-9)
    check("DTW 不同<1", dtw_similarity([1, 9], [9, 1]) < 1.0)


def _dump(path: Path, doc: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def _write_suite(base: Path, *, broken: bool = False) -> dict:
    profile = profile_doc()
    plan, mapped = make_plan(profile, base)
    ir = attach_captions(mapped.ir, plan.variants[0].beats, plan.target)
    truth = truth_doc(profile)
    human = {"likeness": 4.2, "wouldPublish": True,
             "manualEdits": 1, "crashRecovery": True}
    auto_report = {
        "ok": True, "checks": {"ok": True}, "render": {"issues": []},
        "timing": {"elapsedSeconds": 12.5}, "violations": [],
        "mapping": {"variant": "faithful",
                    "stats": mapped.report.get("stats") or {},
                    "gaps": mapped.report.get("gaps") or [],
                    "warnings": []},
    }
    if broken:
        truth["beats"][0]["role"] = "cta"
        truth["shotLengths"] = [6.0, 1.0]
        human["likeness"] = 2.0
        auto_report["ok"] = False
        auto_report["violations"] = [{"kind": "reference_media",
                                      "path": "D:/media/ref.mp4"}]

    files = {
        "profile": _dump(base / "profile.json", profile),
        "truth": _dump(base / "truth.json", truth),
        "plan": _dump(base / "plan.json", plan.to_dict()),
        "mapping": _dump(base / "mapping.json", mapped.report),
        "ir": _dump(base / "ir.json", ir),
        "human": _dump(base / "human.json", human),
        "auto": _dump(base / "auto.json", auto_report),
    }
    suite = {
        "version": "1.0",
        "kind": "imitation_eval_suite",
        "cases": [{
            "id": "case-1",
            "split": "test",
            "profile": files["profile"].name,
            "truth": files["truth"].name,
            "plan": files["plan"].name,
            "mapping": files["mapping"].name,
            "ir": files["ir"].name,
            "human": files["human"].name,
            "autoReport": files["auto"].name,
        }],
    }
    return suite


def test_suite() -> None:
    print("\n[5] suite 聚合与质量门")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        suite_path = _dump(base / "suite.json", _write_suite(base))
        report = evaluate_suite(suite_path)
        check("case 数 1", report["cases"] == 1, str(report["cases"]))
        check("拆解角色召回聚合",
              report["reference"]["roleRecall"]["mean"] == 1.0,
              str(report["reference"]))
        check("模仿结构对齐聚合",
              report["imitation"]["structureAlignment"]["mean"] >= 0.7,
              str(report["imitation"]))
        check("完成率聚合",
              report["auto"]["completionRate"]["mean"] == 1.0,
              str(report["auto"]))
        check("首次出片 p90",
              report["auto"]["firstOutputSeconds"]["p90"] == 12.5,
              str(report["auto"]["firstOutputSeconds"]))
        check("质量门通过", report["gate"]["ok"], str(report["gate"]))

        path = write_report(report, base / "reports")
        check("报告已写出", path.is_file())

        auto_map_suite = json.loads(suite_path.read_text(encoding="utf-8"))
        del auto_map_suite["cases"][0]["mapping"]
        suite2 = _dump(base / "suite-auto-map.json", auto_map_suite)
        report2 = evaluate_suite(suite2)
        check("suite 可从 auto 报告取映射统计",
              report2["imitation"]["gapRate"]["mean"] == 0.0,
              str(report2["imitation"]))

        broken_base = base / "broken"
        broken_suite = _dump(
            broken_base / "suite.json", _write_suite(broken_base, broken=True))
        broken = evaluate_suite(broken_suite)
        check("坏 case 质量门未通过", not broken["gate"]["ok"],
              str(broken["gate"]))
        failures = {k for k, v in broken["gate"]["metrics"].items()
                    if v["status"] == "fail"}
        check("节奏距离失败", "reference.pacingDistance" in failures,
              str(failures))
        check("人工评分失败", "imitation.likeness" in failures,
              str(failures))
        check("完成率失败", "auto.completionRate" in failures,
              str(failures))
        check("违规率失败", "auto.violationRate" in failures,
              str(failures))


def test_init_suite() -> None:
    print("\n[7] 评测集初始化")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        refs = base / "refs"
        refs.mkdir()
        profile = profile_doc()
        _dump(refs / "alpha.reference.json", profile)
        _dump(refs / "beta.reference.json", profile)

        result = init_suite(refs, base / "cases", split="baseline")
        check("生成 2 个 case", len(result["cases"]) == 2,
              str(result["cases"]))
        suite_path = Path(result["suite"])
        check("suite 写出", suite_path.is_file())
        check("profile 写出",
              (base / "cases" / "profiles" / "alpha.reference.json").is_file())
        truth = json.loads(
            (base / "cases" / "truth" / "alpha.truth.json")
            .read_text(encoding="utf-8"))
        check("truth 标记待复核", truth.get("reviewRequired") is True)
        expected_beats = [{"start": b["start"], "end": b["end"],
                           "role": b["role"]}
                          for b in profile["structure"]["beats"]]
        check("truth 节拍来自 profile",
              truth["beats"] == expected_beats, str(truth["beats"]))
        human = json.loads(
            (base / "cases" / "human" / "alpha.human.json")
            .read_text(encoding="utf-8"))
        check("human 为空模板",
              human["likeness"] is None and human["wouldPublish"] is None)

        report = evaluate_suite(suite_path)
        check("基线自洽：角色召回 1",
              report["reference"]["roleRecall"]["mean"] == 1.0,
              str(report["reference"]))
        check("基线质量门通过", report["gate"]["ok"], str(report["gate"]))
        baseline = json.loads(
            (base / "cases" / "baseline.json").read_text(encoding="utf-8"))
        check("基线含阈值快照",
              baseline["thresholds"]["reference"]["roleRecall"][0] == "min",
              str(baseline.get("thresholds")))
        check("基线报告含 2 case",
              baseline["report"]["cases"] == 2,
              str(baseline["report"].get("cases")))

        _dump(refs / "alpha.json", profile)
        dup = init_suite([refs / "alpha.reference.json",
                          refs / "alpha.json"], base / "dup",
                         run_baseline=False)
        ids = [c["id"] for c in dup["cases"]]
        check("重名自动加后缀", ids == ["alpha", "alpha-2"], str(ids))

        bad = base / "bad.txt"
        bad.write_text("x", encoding="utf-8")
        try:
            init_suite(bad, base / "bad", run_baseline=False)
            raised = False
        except ValueError:
            raised = True
        check("不支持的输入报错", raised)

        cli_out = base / "cli-cases"
        code = eval_main(["init-suite", str(refs / "alpha.reference.json"),
                          "--out", str(cli_out), "--no-baseline"])
        check("init-suite CLI 返回 0", code == 0, str(code))
        check("CLI suite 写出", (cli_out / "suite.json").is_file())


def test_cli() -> None:
    print("\n[8] CLI reference / suite / gate")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile = _dump(base / "profile.json", profile_doc())
        truth = _dump(base / "truth.json", truth_doc())
        out = base / "reference-report.json"
        code = eval_main(["reference", "--profile", str(profile),
                          "--truth", str(truth), "--out", str(out)])
        check("reference CLI 返回 0", code == 0, str(code))
        check("单例报告写出", out.is_file())
        doc = json.loads(out.read_text(encoding="utf-8"))
        check("单例报告含质量门", "gate" in doc and doc["gate"]["ok"])

        suite_base = base / "suite"
        suite_path = _dump(suite_base / "suite.json",
                           _write_suite(suite_base))
        reports = base / "reports"
        code = eval_main(["suite", "--suite", str(suite_path),
                          "--out", str(reports)])
        check("suite CLI 返回 0", code == 0, str(code))
        check("suite 报告写出", any(reports.glob("*-imitation-eval.json")))

        gate_out = base / "gated.json"
        code = eval_main(["gate", "--report", str(out),
                          "--out", str(gate_out)])
        check("gate CLI 返回 0", code == 0, str(code))
        check("gate 报告写出", gate_out.is_file())


def main() -> None:
    test_reference()
    test_imitation()
    test_auto()
    test_lcs_dtw()
    test_suite()
    test_init_suite()
    test_cli()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
