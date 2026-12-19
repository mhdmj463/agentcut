"""E13-3 模仿计划回归测试。

    python scripts/test_imitation.py

覆盖：节拍骨架归一化、短目标合并、脚本/检索占位、3 方案与成本预估、
缺口估算、报告决策、模型 roundtrip/校验、CLI 与 JSON Schema。
不依赖 ASR、素材库或真实 Concat。
"""

from __future__ import annotations

import copy
import io
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.cli import main as cli_main  # noqa: E402
from agentcut.imitation import (  # noqa: E402
    ImitationError, ImitationPlan, build_imitation,
)
from agentcut.imitation.model import VARIANT_IDS  # noqa: E402
from agentcut.imitation.skeleton import MIN_BEAT  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402
from agentcut.reference.model import ReferenceProfile  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def profile_doc() -> dict:
    return {
        "version": "1.0",
        "source": {
            "kind": "local", "path": "D:/media/ref.mp4", "duration": 20.0,
            "fps": 30.0, "width": 1080, "height": 1920,
            "language": "zh", "hasAudio": True,
        },
        "structure": {
            "roleSequence": ["hook", "context", "point", "proof", "cta"],
            "beats": [
                {"id": "b1", "role": "hook", "start": 0.0, "end": 3.0,
                 "text": "为什么剪辑这么慢？", "shotIds": [0],
                 "intent": "制造好奇"},
                {"id": "b2", "role": "context", "start": 3.0, "end": 7.0,
                 "text": "先把项目背景说清楚。", "shotIds": [1],
                 "intent": "交代背景"},
                {"id": "b3", "role": "point", "start": 7.0, "end": 12.0,
                 "text": "核心是拆结构。", "shotIds": [2],
                 "intent": "给出论点"},
                {"id": "b4", "role": "proof", "start": 12.0, "end": 17.0,
                 "text": "比如这条片子。", "shotIds": [3],
                 "intent": "举例证明"},
                {"id": "b5", "role": "cta", "start": 17.0, "end": 20.0,
                 "text": "关注我。", "shotIds": [4],
                 "intent": "引导行动"},
            ],
        },
        "pacing": {
            "cutsPerMinute": 15.0, "medianShot": 2.0,
            "shotLengths": [2.0, 2.0, 3.0, 1.0, 2.0, 2.0, 2.0, 1.0, 2.0, 3.0],
            "fastestWindow": [7.0, 12.0], "silenceRatio": 0.1,
        },
        "visual": {
            "shotSizeDistribution": {"特写": 0.2, "近景": 0.3,
                                     "中景": 0.3, "全景": 0.2},
            "motion": {"static": 0.6, "handheld": 0.3, "push": 0.1},
            "palette": ["#1b1b1b", "#e8d7b8", "#c0392b"],
            "brightness": 0.52, "contrast": 0.38,
            "transitions": {"cut": 0.95, "fade": 0.05},
            "captions": {"present": True, "position": "bottom",
                         "style": "word-highlight"},
            "brollRatio": 0.35,
        },
        "audio": {
            "speechRate": 4.8, "music": True, "beatsPerMinute": 120.0,
            "loudnessLufs": -14.0, "sfxDensity": 0.2,
        },
        "script": {
            "hookPattern": "question", "medianSentenceLength": 9.0,
            "cta": "follow", "tone": "direct",
        },
        "styleEmbedding": {
            "model": "google/siglip2-base-patch16-224", "ref": None,
        },
        "confidence": {"structure": 0.8, "pacing": 0.95,
                       "visual": 0.7, "audio": 0.9},
        "constraints": {"copyright": "reference-only",
                        "reuse": "structure/style only, not content"},
    }


def load_profile(doc: dict | None = None) -> ReferenceProfile:
    profile = ReferenceProfile.from_dict(doc or profile_doc())
    profile.validate()
    return profile


def expect_error(label: str, doc: dict, needle: str = "") -> None:
    try:
        ImitationPlan.from_dict(doc).validate()
    except ImitationError as exc:
        check(label, needle in str(exc) if needle else True, str(exc))
        return
    check(label, False, "没有抛错")


def test_target_and_skeleton() -> None:
    print("\n[1] 目标规格与节拍骨架")
    plan = build_imitation(
        load_profile(), topic="如何用手机拍出电影感", duration=15.0)
    check("目标时长 15s", abs(plan.target.duration - 15.0) < 1e-6,
          str(plan.target.duration))
    check("画幅跟参考 1080x1920",
          (plan.target.width, plan.target.height) == (1080, 1920),
          f"{plan.target.width}x{plan.target.height}")
    check("画幅标签 9:16", plan.target.aspect == "9:16", plan.target.aspect)
    roles = [b.role for b in plan.skeleton.beats]
    check("角色顺序保留",
          roles == ["hook", "context", "point", "proof", "cta"], str(roles))
    total = sum(b.duration for b in plan.skeleton.beats)
    check("总时长归一", abs(total - 15.0) < 0.05, str(total))
    check("首尾贴合目标",
          abs(plan.skeleton.beats[0].start) < 1e-6
          and abs(plan.skeleton.beats[-1].end - 15.0) < 0.05)
    check("每拍不低于最短时长",
          all(b.duration >= MIN_BEAT - 0.01 for b in plan.skeleton.beats),
          str([round(b.duration, 3) for b in plan.skeleton.beats]))
    check("speedScale=0.75", abs(plan.skeleton.speed_scale - 0.75) < 1e-3,
          str(plan.skeleton.speed_scale))

    texts = [b.script.text for b in plan.skeleton.beats]
    check("脚本全部非空", all(t.strip() for t in texts))
    check("检索需求非空",
          all(b.media.query and b.media.keywords for b in plan.skeleton.beats))
    check("景别在允许集合",
          all(b.media.shot_size in ("特写", "近景", "中景", "全景")
              for b in plan.skeleton.beats))
    check("hook 含用户主题", "如何用手机拍出电影感" in texts[0], texts[0])
    check("cta 含关注", "关注" in texts[-1], texts[-1])
    ref_texts = {b["text"] for b in profile_doc()["structure"]["beats"]}
    check("不复制参考台词", all(t not in ref_texts for t in texts), str(texts))


def test_aspect_and_errors() -> None:
    print("\n[2] 画幅换算与非法输入")
    plan = build_imitation(load_profile(), topic="x", duration=12,
                           aspect="16:9")
    check("16:9 → 1920x1080",
          (plan.target.width, plan.target.height) == (1920, 1080),
          f"{plan.target.width}x{plan.target.height}")
    check("16:9 标签", plan.target.aspect == "16:9", plan.target.aspect)

    plan = build_imitation(load_profile(), topic="x", duration=12,
                           aspect="1:1")
    check("1:1 → 1080x1080",
          (plan.target.width, plan.target.height) == (1080, 1080),
          f"{plan.target.width}x{plan.target.height}")

    plan = build_imitation(load_profile(), topic="x", duration=12,
                           aspect="1080x1350")
    check("显式尺寸 1080x1350",
          (plan.target.width, plan.target.height) == (1080, 1350),
          f"{plan.target.width}x{plan.target.height}")

    for label, kwargs in (
        ("非法画幅被拒绝", {"aspect": "abc"}),
        ("过短目标被拒绝", {"duration": 0.5}),
        ("过长目标被拒绝", {"duration": 5000}),
    ):
        try:
            build_imitation(load_profile(), topic="x", **kwargs)
        except ImitationError as exc:
            check(label, True, str(exc))
        else:
            check(label, False, "没有抛错")


def test_short_target_merges() -> None:
    print("\n[3] 短目标合并节拍")
    plan = build_imitation(load_profile(), topic="手机摄影", duration=1.2)
    check("压缩为 1 个节拍", len(plan.skeleton.beats) == 1,
          str(len(plan.skeleton.beats)))
    check("总时长 1.2s",
          abs(plan.skeleton.beats[-1].end - 1.2) < 1e-6,
          str(plan.skeleton.beats[-1].end))
    check("记录合并说明",
          any("合并" in note for note in plan.skeleton.notes),
          str(plan.skeleton.notes))


def test_variants_and_estimates() -> None:
    print("\n[4] 三方案与成本预估")
    plan = build_imitation(load_profile(), topic="手机摄影", duration=15.0)
    ids = [v.id for v in plan.variants]
    check("方案 id 齐全", ids == list(VARIANT_IDS), str(ids))
    by_id = {v.id: v for v in plan.variants}
    check("忠实保留 5 拍", by_id["faithful"].estimate.beat_count == 5,
          str(by_id["faithful"].estimate.beat_count))
    check("快速合并为 3 拍", by_id["fast"].estimate.beat_count == 3,
          str(by_id["fast"].estimate.beat_count))
    shots = [by_id[k].estimate.shots_needed for k in VARIANT_IDS]
    check("镜头数 忠实 ≥ 平衡 ≥ 快速", shots[0] >= shots[1] >= shots[2],
          str(shots))
    for v in plan.variants:
        V2Plan.from_dict(v.ir).validate()
        check(f"{v.id} IR 校验通过", True)
        check(f"{v.id} 文字卡数=节拍数",
              len(v.ir["titles"]) == len(v.beats) == v.estimate.text_cards,
              f"{len(v.ir['titles'])}/{len(v.beats)}/{v.estimate.text_cards}")
        check(f"{v.id} markers 标记节拍",
              len(v.ir["markers"]) == len(v.beats))
        check(f"{v.id} 记录文字卡降级",
              len(v.fallbacks) == len(v.beats))
        check(f"{v.id} 无素材库时缺口为 0", v.estimate.gaps == 0,
              str(v.estimate.gaps))
        check(f"{v.id} keep/change 均有理由",
              all(c.reason for c in v.keep + v.change))

    plan_lib = build_imitation(
        load_profile(), topic="手机摄影", duration=15.0, available_shots=2)
    gaps = [v.estimate.gaps for v in plan_lib.variants]
    check("素材库不足时产生缺口", all(g > 0 for g in gaps), str(gaps))
    check("标记需要外部素材",
          all(v.estimate.external_material for v in plan_lib.variants))
    check("缺口聚合写入 variant",
          all(any(g["kind"] == "library_shortfall" for g in v.gaps)
              for v in plan_lib.variants))


def test_report() -> None:
    print("\n[5] 保留/改变、风险与决策")
    plan = build_imitation(load_profile(), topic="手机摄影", duration=40.0)
    report = plan.report
    check("保留清单非空", bool(report.retained))
    check("改变清单非空", bool(report.changed))
    decisions = {d["decision"]: d for d in report.decisions}
    for key in ("targetDuration", "canvas", "recommendedVariant",
                "scriptStrategy", "mediaStrategy", "captionStyle"):
        check(f"决策包含 {key}", key in decisions)
    check("长目标提示延长风险",
          any(r["kind"] == "duration_extension" for r in report.risks),
          str([r["kind"] for r in report.risks]))
    check("说明只输出骨架",
          any("E13-3" in n and "骨架" in n for n in report.notes))
    check("约束仍为 reference-only",
          plan.constraints["copyright"] == "reference-only")

    doc = profile_doc()
    doc["confidence"]["structure"] = 0.3
    low = build_imitation(load_profile(doc), topic="手机摄影", duration=15.0)
    check("低结构置信度提示风险",
          any(r["kind"] == "low_confidence" and r["field"] == "structure"
              for r in low.report.risks))
    low_dec = {d["decision"]: d for d in low.report.decisions}
    check("低置信度推荐平衡方案",
          low_dec["recommendedVariant"]["value"] == "balanced",
          str(low_dec["recommendedVariant"]))

    short = build_imitation(load_profile(), topic="手机摄影", duration=5.0)
    check("短节拍提示文案溢出",
          any(r["kind"] == "script_overflow" for r in short.report.risks),
          str([r["kind"] for r in short.report.risks]))


def test_roundtrip_and_validation() -> None:
    print("\n[6] 模型 roundtrip 与校验")
    plan = build_imitation(load_profile(), topic="手机摄影", duration=15.0)
    doc = plan.to_dict()
    restored = ImitationPlan.from_dict(doc)
    restored.validate()
    check("roundtrip 一致", restored.to_dict() == doc)

    expect_error("未知版本被拒绝",
                 _mutate(doc, version="2.0"), "version")
    expect_error("目标时长为 0 被拒绝",
                 _mutate(doc, target_duration=0), "duration")
    expect_error("节拍重叠被拒绝",
                 _mutate(doc, overlap=True), "空隙")
    expect_error("空方案列表被拒绝",
                 _mutate(doc, variants=[]), "variants")
    expect_error("非法 IR 被拒绝",
                 _mutate(doc, bad_ir=True), "irVersion")
    expect_error("缺少约束被拒绝",
                 _mutate(doc, constraints={"copyright": ""}),
                 "constraints.copyright")


def test_cli_and_schema() -> None:
    print("\n[7] CLI 与 JSON Schema")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile_path = base / "ref.reference.json"
        profile_path.write_text(
            json.dumps(profile_doc(), ensure_ascii=False, indent=2),
            encoding="utf-8")
        out = base / "plan.json"
        ir_dir = base / "ir"
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main([
                "imitate", str(profile_path), "--topic", "手机摄影",
                "--duration", "12", "--out", str(out),
                "--ir-dir", str(ir_dir),
            ])
        check("CLI 返回 0", code == 0, str(code))
        check("写出模仿计划", out.exists())
        check("写出独立报告",
              (base / "plan.report.json").exists())
        ir_files = sorted(ir_dir.glob("*.ir.json"))
        check("写出 3 个 IR", len(ir_files) == 3, str(len(ir_files)))
        doc = json.loads(out.read_text(encoding="utf-8"))
        check("计划 kind 正确", doc["kind"] == "imitation_plan")
        for path in ir_files:
            V2Plan.from_dict(
                json.loads(path.read_text(encoding="utf-8"))).validate()
        check("CLI 打印方案摘要", "方案" in buf.getvalue())

    schema_path = ROOT / "schema" / "imitation-plan.v1.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    check("schema 可解析", "beat" in schema.get("$defs", {}))
    for key in ("target", "skeleton", "variants", "report"):
        check(f"schema required 含 {key}", key in schema.get("required", []))


def _mutate(doc: dict, version: str | None = None,
            target_duration: float | None = None, overlap: bool = False,
            variants=None, bad_ir: bool = False,
            constraints: dict | None = None) -> dict:
    out = copy.deepcopy(doc)
    if version is not None:
        out["version"] = version
    if target_duration is not None:
        out["target"]["duration"] = target_duration
    if overlap:
        beats = out["skeleton"]["beats"]
        beats[1]["start"] = beats[0]["start"]
    if variants is not None:
        out["variants"] = variants
    if bad_ir:
        out["variants"][0]["ir"]["irVersion"] = "9.0"
    if constraints is not None:
        out["constraints"] = constraints
    return out


def main() -> None:
    test_target_and_skeleton()
    test_aspect_and_errors()
    test_short_target_merges()
    test_variants_and_estimates()
    test_report()
    test_roundtrip_and_validation()
    test_cli_and_schema()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
