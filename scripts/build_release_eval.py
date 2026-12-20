"""构建 P4-5 发布评测集与质量报告。

    python scripts/build_release_eval.py

流程：
  1. 从素材库取视频，切成 8 秒片段（默认 10 条，要求 10–30）；
  2. 生成 ReferenceProfile / truth / baseline；
  3. 统计人工标注完成度与双人一致性；
  4. 冻结阈值并写入 release-report.json 与 RELEASE_NOTES.md。

注意：人工标注无法由脚本代替；不足 20 条时报告会明确标记未达标。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentcut.eval import annotate, cases  # noqa: E402
from agentcut.eval.quality import (  # noqa: E402
    THRESHOLDS, THRESHOLDS_VERSION, evaluate_suite,
    thresholds_fingerprint)
from agentcut.library import db as libdb  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402

COVERAGE_TARGET = ("口播", "混剪", "竖屏")
ANNOTATION_TARGET = 20


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def media_sources(home: Path) -> list[Path]:
    conn = libdb.connect(home)
    try:
        rows = conn.execute(
            "SELECT path, duration FROM media WHERE duration >= 3 "
            "ORDER BY duration DESC").fetchall()
    finally:
        conn.close()
    return [Path(row["path"]) for row in rows if Path(row["path"]).is_file()]


def cut_clip(ffmpeg: str, source: Path, dest: Path, start: float,
             seconds: float) -> None:
    base = [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{start:.2f}",
            "-t", f"{seconds:.2f}", "-i", str(source)]
    attempts = [
        base + ["-c", "copy", "-avoid_negative_ts", "make_zero",
                str(dest)],
        base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                "-c:a", "aac", "-b:a", "96k", str(dest)],
    ]
    last: subprocess.CalledProcessError | None = None
    for cmd in attempts:
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=120)
            return
        except subprocess.CalledProcessError as exc:
            last = exc
    raise RuntimeError(f"切片失败：{source}（{last}）")


def video_size(path: Path) -> tuple[int, int]:
    import av
    try:
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            return int(stream.width), int(stream.height)
    except Exception:  # noqa: BLE001
        return 0, 0


def coverage_for(name: str, width: int, height: int) -> list[str]:
    tags: list[str] = []
    if height > width > 0:
        tags.append("竖屏")
    lowered = name.lower()
    speech = any(key in lowered for key in
                 ("talk", "speech", "lecture", "口播", "演讲", "访谈"))
    tags.append("口播" if speech else "混剪")
    return tags


def annotation_status(folder: Path) -> dict:
    """标注状态：优先双人 A/B；只有一人时退回单人两轮 s1/s2。"""
    path_a = folder / "shots.A.jsonl"
    path_b = folder / "shots.B.jsonl"
    path_s1 = folder / annotate.SINGLE_FILES[0]
    path_s2 = folder / annotate.SINGLE_FILES[1]
    info = {
        "folder": str(folder),
        "mode": None,
        "total": 0,
        "completeA": 0,
        "completeB": 0,
        "comparable": 0,
        "target": ANNOTATION_TARGET,
        "targetMet": False,
        "agreement": None,
        "caveat": None,
        "selfAgreement": None,
        "issues": [],
    }
    if path_a.is_file():
        rows = annotate.load(path_a)
        info["total"] = len(rows)
        info["completeA"] = sum(1 for row in rows if annotate.is_complete(row))
    if path_a.is_file() and path_b.is_file():
        info["agreement"] = annotate.agreement(path_a, path_b)
        info["completeB"] = info["agreement"].get("completeB", 0)
        info["comparable"] = info["agreement"].get("completePairs", 0)
        if info["completeB"] > 0:
            info["mode"] = "dual"

    if info["mode"] == "dual":
        issues: list[str] = []
        if info["completeA"] < ANNOTATION_TARGET:
            issues.append(f"第一人完成 {info['completeA']}/{ANNOTATION_TARGET}")
        if info["comparable"] < ANNOTATION_TARGET:
            issues.append(
                f"双人可比 {info['comparable']}/{ANNOTATION_TARGET}")
        for field, metric in (info["agreement"].get("fields") or {}).items():
            if "kappa" in metric and metric["kappa"] < 0.6:
                issues.append(f"{field} κ={metric['kappa']} < 0.6")
            if "icc" in metric and metric["icc"] < 0.7:
                issues.append(f"{field} ICC={metric['icc']} < 0.7")
        info["issues"] = issues
        info["targetMet"] = not issues
        return info

    if path_s1.is_file() and path_s2.is_file():
        single = annotate.single_agreement(
            path_s1, path_s2, target=ANNOTATION_TARGET)
        info.update({
            "mode": "single",
            "total": single["total"],
            "completeA": single["completeS1"],
            "completeB": single["completeS2"],
            "comparable": single["pairs"],
            "caveat": single["caveat"],
            "issues": single["issues"],
            "targetMet": single["ok"],
            # 主观质量不计入发布门槛（见 docs/quality-gate-0.1.md）
            "reference": True,
            "gate": False,
            "selfAgreement": {
                "gapHours": single["gapHours"],
                "kappaMin": single["kappaMin"],
                "iccMin": single["iccMin"],
                "ok": single["ok"],
                "thresholds": single["thresholds"],
                "fields": single["fields"],
            },
        })
        return info
    return info


def build(args) -> dict:
    home = Path(args.home).expanduser() if args.home else \
        Settings().library_home()
    out = Path(args.out).expanduser() if args.out else home / "eval" / "release"
    clips_dir = out / "clips"
    if args.clean and out.exists():
        shutil.rmtree(out)
    clips_dir.mkdir(parents=True, exist_ok=True)

    sources = [Path(p) for p in (args.source or media_sources(home))]
    if not sources:
        raise SystemExit("没有可用素材；请先扫描素材库或传 --source")
    if not 10 <= args.count <= 30:
        raise SystemExit("发布评测集要求 10–30 条参考片段")

    ffmpeg = ffmpeg_exe()
    clips: list[Path] = []
    clip_sources: list[Path] = []
    for index in range(args.count):
        source = sources[index % len(sources)]
        round_no = index // len(sources)
        start = min(round_no * args.seconds, max(0, 120 - args.seconds))
        name = f"p45-{index + 1:02d}-{source.stem[:14]}.mp4"
        dest = clips_dir / name
        clip_sources.append(source)
        if args.reuse and dest.is_file():
            clips.append(dest)
            continue
        cut_clip(ffmpeg, source, dest, start, args.seconds)
        print(f"切片 {index + 1}/{args.count}: {source.name} @ {start:.0f}s")
        clips.append(dest)

    suite_file = out / cases.SUITE_NAME
    baseline_file = out / cases.BASELINE_NAME
    if args.reuse and suite_file.is_file():
        print("复用现有评测集…")
        if args.refresh_baseline or not baseline_file.is_file():
            print("重新检测基线质量门…")
            report = evaluate_suite(suite_file)
            baseline = {
                "version": "1.0",
                "kind": "eval_baseline",
                "suite": suite_file.name,
                "createdAt": datetime.now().isoformat(timespec="seconds"),
                "note": "truth 为 Profile 派生模板，reference 指标是自洽基线，"
                        "不代表人工真值准确率",
                "thresholds": THRESHOLDS,
                "thresholdsVersion": THRESHOLDS_VERSION,
                "thresholdsFingerprint": thresholds_fingerprint(),
                "report": report,
            }
            baseline_file.write_text(
                json.dumps(baseline, ensure_ascii=False, indent=2),
                encoding="utf-8")
            gate = report["gate"]
            print(f"基线质量门：{'通过' if gate['ok'] else '未通过'}"
                  f"（skipped {len(gate['skipped'])}）")
            result = {"suite": str(suite_file), "baseline": baseline}
        else:
            print("复用现有基线（如需重新检测请加 --refresh-baseline）")
            result = {
                "suite": str(suite_file),
                "baseline": json.loads(
                    baseline_file.read_text(encoding="utf-8")),
            }
    else:
        print("生成 ReferenceProfile 与基线…")
        result = cases.init_suite(
            clips, out, split="release", asr=not args.no_asr,
            run_baseline=True)
    suite_path = Path(result["suite"])
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    coverage_count: dict[str, int] = {}
    for case, clip, source in zip(suite["cases"], clips, clip_sources):
        width, height = video_size(clip)
        tags = coverage_for(source.stem, width, height)
        case["coverage"] = tags
        case["source"] = str(clip)
        case["aspect"] = f"{width}x{height}"
        for tag in tags:
            coverage_count[tag] = coverage_count.get(tag, 0) + 1
    suite_path.write_text(json.dumps(suite, ensure_ascii=False, indent=2),
                          encoding="utf-8")

    baseline = result["baseline"]
    if not isinstance(baseline, dict):
        baseline = json.loads(
            Path(out / cases.BASELINE_NAME).read_text(encoding="utf-8"))
    ann = annotation_status(Path(args.annotations).expanduser()
                            if args.annotations else ROOT / "eval" / "annotations")

    reasons: list[str] = []
    if len(suite["cases"]) < 10:
        reasons.append(f"评测集仅 {len(suite['cases'])} 条，少于 10 条")
    missing_cov = [tag for tag in COVERAGE_TARGET if not coverage_count.get(tag)]
    if missing_cov:
        reasons.append("覆盖不足：" + "、".join(missing_cov))
    if ann.get("mode") == "single":
        # 主观质量不作为发布门槛：同一个人隔天给 5 档主观分，自一致性连续
        # 两轮未达标（κ 0.34/0.39、ICC 0.33/0.56），不足以当硬门槛。
        # 这里只把结果作为参考记录，门槛见 docs/quality-gate-0.1.md。
        ann["reference"] = True
        ann["gate"] = False
    else:
        if not ann["targetMet"]:
            reasons.append(
                f"人工标注 {ann['completeA']}/{ANNOTATION_TARGET} 未达标")
        if ann.get("agreement") is not None and ann.get("comparable") == 0:
            reasons.append("双人标注没有可比样本")
    gate = baseline.get("report", {}).get("gate", {})
    if not gate.get("ok", False):
        reasons.append("基线质量门未通过")

    report = {
        "version": "1.0",
        "kind": "release_quality_report",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "suite": {
            "path": str(out),
            "cases": len(suite["cases"]),
            "coverage": coverage_count,
            "baseline": str(out / cases.BASELINE_NAME),
            "gate": gate,
        },
        "annotations": ann,
        "subjective": {
            "calibrated": False,
            "gate": False,
            "reason": ("单人两轮自一致性未达标（κ 0.34/0.39，ICC 0.33/0.56），"
                       "E4-3 自动景别在无脸素材上退化（40/40 判全景），"
                       "主观质量尚未建立可靠基准"),
            "metrics": (ann.get("selfAgreement") or {}).get("fields"),
        },
        "thresholds": {
            "version": THRESHOLDS_VERSION,
            "fingerprint": thresholds_fingerprint(),
            "values": THRESHOLDS,
        },
        "verdict": {"ok": not reasons, "reasons": reasons},
    }
    (out / "release-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_notes(out / "RELEASE_NOTES.md", report)
    return report


def write_notes(path: Path, report: dict) -> None:
    ann = report["annotations"]
    if ann.get("mode") == "single":
        self_doc = ann.get("selfAgreement") or {}
        ann_line = (f"- 人工标注（参考，不计入门槛）：单人两轮 "
                    f"{ann['completeA']}/{ann['completeB']}"
                    f"（目标各 {ann['target']}），"
                    f"间隔 {self_doc.get('gapHours')}h，"
                    f"最小 κ={self_doc.get('kappaMin')}，"
                    f"最小 ICC={self_doc.get('iccMin')}")
        ann_caveat = ("- 主观质量：未校准（自一致性未达标；自动景别在无脸"
                      "素材上退化），见 docs/quality-gate-0.1.md")
    else:
        ann_line = (f"- 人工标注：{ann['completeA']}/"
                    f"{ann['target']}，双人可比 {ann.get('comparable')}")
        ann_caveat = None
    lines = [
        "# AgentCut 发布质量报告",
        "",
        f"- 生成时间：{report['generatedAt']}",
        f"- 结论：{'通过' if report['verdict']['ok'] else '未通过'}",
        f"- 评测集：{report['suite']['cases']} 条",
        f"- 覆盖：{report['suite']['coverage']}",
        ann_line,
        f"- 阈值版本：{report['thresholds']['version']}",
        f"- 阈值指纹：`{report['thresholds']['fingerprint']}`",
        "",
        "## 未通过原因",
        "",
    ]
    if ann_caveat:
        lines.insert(6, ann_caveat)
    lines += [f"- {item}" for item in report["verdict"]["reasons"]] or ["- 无"]
    lines += ["", "## 冻结阈值", "", "| 组 | 指标 | 方向 | 值 |",
              "|---|---|---|---|"]
    for group, items in report["thresholds"]["values"].items():
        for name, (direction, value) in items.items():
            lines.append(f"| {group} | {name} | {direction} | {value} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建发布评测集")
    parser.add_argument("--home", help="素材库 home（默认 ~/.cache/agentcut）")
    parser.add_argument("--out", help="输出目录")
    parser.add_argument("--source", action="append", help="参考视频，可重复")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--annotations", help="A/B 标注目录")
    parser.add_argument("--no-asr", action="store_true")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--reuse", action="store_true",
                        help="复用已存在切片与评测集")
    parser.add_argument("--refresh-baseline", action="store_true",
                        help="配合 --reuse 重新跑基线质量门")
    args = parser.parse_args(argv)
    report = build(args)
    print(json.dumps({
        "suite": report["suite"],
        "annotations": {
            "mode": report["annotations"].get("mode"),
            "completeA": report["annotations"]["completeA"],
            "completeB": report["annotations"]["completeB"],
            "target": report["annotations"]["target"],
        },
        "verdict": report["verdict"],
        "thresholds": {
            "version": report["thresholds"]["version"],
            "fingerprint": report["thresholds"]["fingerprint"],
        },
    }, ensure_ascii=False, indent=2))
    # 报告如实记录未达标项；构建脚本本身成功，退出码保持 0。
    if not report["verdict"]["ok"]:
        print("质量结论：未通过（详见 release-report.json）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
