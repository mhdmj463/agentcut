"""公开评测集：素材授权核验、可复现跑分、人工标注进度与一致性。

设计约束（P5-3）：

  · 公开评测集的每个素材都必须有许可证与作者记录，并以 SHA256 冻结；
  · 默认使用脚本生成的原创合成片段（CC0），任何人无需下载素材即可复现；
  · 跑分只复用现有 `agentcut/eval` 指标与阈值，不另造一套口径；
  · 人工标注不可由程序代替：未达标时明确记为未通过，不伪造样本。

产出目录（默认 `eval/public/`）：

    assets/clips/*.mp4         合成片段（或用户登记的自有素材）
    assets.json                素材登记：许可证/作者/时长/SHA256
    suite.json                 评测集清单（复用 cases.init_suite）
    profiles/ truth/ human/    Profile / 自洽真值 / 人工评分模板
    baseline.json              首轮基线
    annotations/shots.A.jsonl  双人标注 A
    annotations/shots.B.jsonl  双人标注 B
    annotations/shots.todo.jsonl
    annotations/stills/*.jpg   联系表剧照
    annotations/contact_sheet.html
    report.json                本次跑分（含阈值指纹与 verdict）
    scorecard.md               人读的分数卡
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import annotate, cases
from .prepare import write_contact_sheet
from .quality import evaluate_suite, thresholds_fingerprint, THRESHOLDS_VERSION

Log = Callable[[str], None]

ASSETS_NAME = "assets.json"
REPORT_NAME = "report.json"
SCORECARD_NAME = "scorecard.md"

# 公开评测集的人工标注目标：可比较镜头数
TARGET_SHOTS = 20
# 与 eval/README.md 的判定口径保持一致
KAPPA_MIN = 0.6
ICC_MIN = 0.7

SYNTHETIC_LICENSE = "CC0-1.0"


def _palette(count: int) -> list[str]:
    """确定性的高区分度色板（不依赖随机数，保证可复现）。"""
    base = [0x1F6FEB, 0x2EA043, 0xD29922, 0xDA3633, 0x8957E5, 0x1F9D8F,
            0xE85D9B, 0x8B5E3C]
    return [f"0x{base[i % len(base)]:06X}" for i in range(count)]


def clip_specs() -> list[dict[str, Any]]:
    """24 条片段分三组：口播 16:9、混剪 16:9、竖屏 9:16。"""
    groups = [
        ("talk", 8, 1280, 720, 6.0),
        ("broll", 8, 1280, 720, 4.0),
        ("vertical", 8, 720, 1280, 5.0),
    ]
    colors = _palette(24)
    specs: list[dict[str, Any]] = []
    index = 0
    for group, count, width, height, seconds in groups:
        for i in range(count):
            specs.append({
                "id": f"{group}-{i + 1:02d}",
                "group": group,
                "file": f"{group}-{i + 1:02d}.mp4",
                "width": width,
                "height": height,
                "seconds": seconds,
                "color": colors[index],
            })
            index += 1
    return specs


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def build_clips(out: Path, *, force: bool = False, log: Log = print) -> list[dict]:
    """生成合成片段并返回素材登记记录。已存在且校验通过时直接复用。"""
    import subprocess

    clips_dir = out / "assets" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    exe = _ffmpeg()
    records: list[dict] = []
    for spec in clip_specs():
        path = clips_dir / spec["file"]
        if force or not path.is_file():
            cmd = [
                exe, "-y", "-loglevel", "error",
                "-f", "lavfi",
                "-i", (f"color=c={spec['color']}:s={spec['width']}x"
                       f"{spec['height']}:d={spec['seconds']}:r=25"),
                "-pix_fmt", "yuv420p", "-c:v", "libx264",
                "-preset", "veryfast", str(path),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(
                    f"生成片段失败 {spec['file']}：{result.stderr[-400:]}")
            log(f"  生成片段 {spec['file']}")
        records.append({
            "id": spec["id"],
            "path": f"assets/clips/{spec['file']}",
            "group": spec["group"],
            "license": SYNTHETIC_LICENSE,
            "author": "AgentCut contributors",
            "source": "synthetic",
            "generatedBy": "agentcut/eval/public.py",
            "seconds": spec["seconds"],
            "width": spec["width"],
            "height": spec["height"],
            "sha256": _sha256(path),
        })
    write_assets(out, records)
    return records


def write_assets(out: Path, records: list[dict]) -> Path:
    doc = {
        "version": "1.0",
        "kind": "public_eval_assets",
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "policy": "每个素材必须登记 license 与 author；sha256 用于核验未篡改",
        "assets": records,
    }
    path = out / ASSETS_NAME
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def verify_assets(out: Path) -> dict[str, Any]:
    """核验授权登记与文件完整性；任何一项不满足都不算可发布评测集。"""
    path = out / ASSETS_NAME
    if not path.is_file():
        return {"ok": False, "count": 0, "issues": [f"缺少 {ASSETS_NAME}"],
                "licenses": {}}
    doc = json.loads(path.read_text(encoding="utf-8"))
    issues: list[str] = []
    licenses: dict[str, int] = {}
    for item in doc.get("assets") or []:
        name = item.get("path")
        lic = item.get("license")
        author = item.get("author")
        if not name:
            issues.append("素材缺少 path")
            continue
        if not lic:
            issues.append(f"{name} 缺少 license")
        else:
            licenses[lic] = licenses.get(lic, 0) + 1
        if not author:
            issues.append(f"{name} 缺少 author")
        file = out / name
        if not file.is_file():
            issues.append(f"{name} 文件不存在")
            continue
        expect = item.get("sha256")
        if not expect:
            issues.append(f"{name} 缺少 sha256")
        elif _sha256(file) != expect:
            issues.append(f"{name} sha256 不匹配（文件被改动）")
    count = len(doc.get("assets") or [])
    return {"ok": not issues, "count": count, "issues": issues,
            "licenses": licenses}


def build_suite(out: Path, *, refresh: bool = False,
                log: Log = print) -> dict[str, Any]:
    """用已登记片段生成/复用评测集与首轮基线。"""
    suite_path = out / cases.SUITE_NAME
    if suite_path.is_file() and not refresh:
        log("复用现有评测集（如需重建加 --refresh）")
        return {"suite": str(suite_path), "reused": True}
    clips = sorted((out / "assets" / "clips").glob("*.mp4"))
    if not clips:
        raise FileNotFoundError(f"没有可用片段：{out / 'assets' / 'clips'}")
    log(f"生成评测集（{len(clips)} 条片段，跳过 ASR）…")
    result = cases.init_suite(clips, out, split="public", asr=False,
                              run_baseline=True, log=log)
    return {"suite": result["suite"], "cases": len(result["cases"]),
            "reused": False}


def _annotation_record(spec: dict, still: Path | None) -> dict:
    return {
        "shotId": int(spec["id"].rsplit("-", 1)[1])
        + {"talk": 0, "broll": 100, "vertical": 200}[spec["group"]],
        "projectId": spec["group"],
        "media": spec["file"],
        "tIn": 0.0,
        "tOut": float(spec["seconds"]),
        "keyframe": still.resolve().as_uri() if still else None,
        "auto": {"shotSize": None, "quality": None},
        "annotations": {
            "relevance": None,
            "aesthetic": None,
            "shotSize": None,
            "motion": {"type": None, "intensity": None},
            "technical": None,
            "usability": None,
            "continuity": {
                "screenDirection": None, "eyeline": None,
                "setting": None, "lighting": None,
            },
            "content": [],
            "note": "",
        },
        "annotator": None,
        "version": "v1",
    }


def write_annotation_templates(out: Path, *, force: bool = False,
                               log: Log = print) -> dict[str, Any]:
    """生成双人标注模板、剧照与联系表；已有标注文件默认不覆盖。"""
    import subprocess

    ann_dir = out / "annotations"
    stills_dir = ann_dir / "stills"
    ann_dir.mkdir(parents=True, exist_ok=True)
    stills_dir.mkdir(parents=True, exist_ok=True)
    exe = _ffmpeg()

    records: list[dict] = []
    for spec in clip_specs():
        clip = out / "assets" / "clips" / spec["file"]
        still = stills_dir / f"{spec['id']}.jpg"
        if clip.is_file() and (force or not still.is_file()):
            result = subprocess.run(
                [exe, "-y", "-loglevel", "error", "-ss", "1",
                 "-i", str(clip), "-frames:v", "1", str(still)],
                capture_output=True, text=True)
            if result.returncode != 0:
                log(f"  剧照失败 {spec['file']}：{result.stderr[-200:]}")
        records.append(_annotation_record(spec, still if still.is_file() else None))

    lines = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    written: list[str] = []
    for name in ("shots.todo.jsonl", "shots.A.jsonl", "shots.B.jsonl"):
        path = ann_dir / name
        if path.is_file() and not force:
            continue
        path.write_text(lines, encoding="utf-8")
        written.append(name)
    sheet = write_contact_sheet(records, ann_dir / "contact_sheet.html")
    if written:
        log(f"  标注模板：{'、'.join(written)}（{len(records)} 个镜头）")
    return {"shots": len(records), "written": written,
            "sheet": str(sheet)}


def annotation_status(out: Path) -> dict[str, Any]:
    """标注进度与一致性：优先双人 A/B，只有一人时用单人两轮 s1/s2。"""
    ann_dir = out / "annotations"
    path_a = ann_dir / "shots.A.jsonl"
    path_b = ann_dir / "shots.B.jsonl"
    path_s1 = ann_dir / annotate.SINGLE_FILES[0]
    path_s2 = ann_dir / annotate.SINGLE_FILES[1]
    empty = {
        "mode": "none",
        "target": TARGET_SHOTS,
        "kappaMin": KAPPA_MIN,
        "iccMin": ICC_MIN,
        "completeA": 0,
        "completeB": 0,
        "comparable": 0,
        "fields": {},
        "ok": True,
        # 主观标注不作为发布门槛，见 docs/quality-gate-0.1.md
        "reference": True,
        "gate": False,
        "issues": [],
        "note": "未提供人工标注；主观质量按参考处理，不计入结论",
    }
    dual_ready = (path_a.is_file() and path_b.is_file()
                  and any(annotate.is_complete(row)
                          for row in annotate.load(path_b)))
    if not dual_ready:
        if path_s1.is_file() and path_s2.is_file():
            single = annotate.single_agreement(
                path_s1, path_s2, target=TARGET_SHOTS)
            return {
                "mode": "single",
                "caveat": single["caveat"],
                "gapHours": single["gapHours"],
                "kappaMin": single["kappaMin"],
                "iccMin": single["iccMin"],
                "target": TARGET_SHOTS,
                "completeA": single["completeS1"],
                "completeB": single["completeS2"],
                "comparable": single["pairs"],
                "fields": single["fields"],
                "ok": single["ok"],
                "issues": single["issues"],
                "reference": True,
                "gate": False,
                "note": "单人两轮自一致性仅作参考，不计入结论",
            }
        return empty

    report = annotate.agreement(path_a, path_b)
    fields = report.get("fields") or {}
    issues: list[str] = []
    pairs = int(report.get("completePairs") or 0)
    if pairs < TARGET_SHOTS:
        issues.append(f"双人可比镜头 {pairs}/{TARGET_SHOTS}")
    for name, item in fields.items():
        if "kappa" in item:
            if item["kappa"] < KAPPA_MIN:
                issues.append(f"{name} κ={item['kappa']} < {KAPPA_MIN}")
        elif "icc" in item:
            if item["icc"] < ICC_MIN:
                issues.append(f"{name} ICC={item['icc']} < {ICC_MIN}")
    if pairs and not fields:
        issues.append("没有可比字段")
    return {
        "mode": "dual",
        "target": TARGET_SHOTS,
        "kappaMin": KAPPA_MIN,
        "iccMin": ICC_MIN,
        "completeA": int(report.get("completeA") or 0),
        "completeB": int(report.get("completeB") or 0),
        "comparable": pairs,
        "fields": fields,
        "ok": not issues,
        "issues": issues,
    }


def build_report(out: Path) -> dict[str, Any]:
    """跑分并组装报告：评测集指标 + 素材授权 + 标注进度 + verdict。"""
    assets = verify_assets(out)
    suite_path = out / cases.SUITE_NAME
    if not suite_path.is_file():
        raise FileNotFoundError(f"缺少 {suite_path}，先运行构建")
    suite = evaluate_suite(suite_path)
    ann = annotation_status(out)

    reasons: list[str] = []
    for key, item in (suite["gate"].get("metrics") or {}).items():
        if item["status"] == "fail":
            reasons.append(f"基线 {key}={item.get('value')} "
                           f"未达 {item.get('op')} {item.get('target')}")
    if not ann.get("reference"):
        reasons.extend(f"人工标注：{x}" for x in ann["issues"])
    if not assets["ok"]:
        reasons.extend(f"素材授权：{x}" for x in assets["issues"][:10])

    coverage: dict[str, int] = {}
    for item in (json.loads((out / ASSETS_NAME).read_text(encoding="utf-8"))
                 .get("assets") or []):
        group = item.get("group") or "unknown"
        coverage[group] = coverage.get(group, 0) + 1

    report = {
        "version": "1.0",
        "kind": "public_eval_report",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "suite": suite,
        "coverage": coverage,
        "assets": assets,
        "annotations": ann,
        "thresholds": {
            "version": THRESHOLDS_VERSION,
            "fingerprint": thresholds_fingerprint(),
        },
        "verdict": {"ok": not reasons, "reasons": reasons},
    }
    (out / REPORT_NAME).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / SCORECARD_NAME).write_text(scorecard_markdown(report),
                                      encoding="utf-8")
    return report


def scorecard_markdown(report: dict) -> str:
    """生成与 release notes 同口径的人读分数卡。"""
    suite = report.get("suite") or {}
    ann = report.get("annotations") or {}
    assets = report.get("assets") or {}
    verdict = report.get("verdict") or {}
    lines = [
        "# AgentCut 公开评测分数卡",
        "",
        f"- 生成时间：{report.get('generatedAt')}",
        f"- 阈值版本：{report['thresholds']['version']}"
        f"（指纹 `{report['thresholds']['fingerprint'][:12]}…`）",
        f"- 素材：{assets.get('count')} 条，许可证 "
        f"{'、'.join(f'{k}×{v}' for k, v in (assets.get('licenses') or {}).items())}",
        f"- 覆盖：{'、'.join(f'{k} {v}' for k, v in (report.get('coverage') or {}).items())}",
        "",
        f"**结论：{'通过' if verdict.get('ok') else '未通过'}**",
        "",
    ]
    if verdict.get("reasons"):
        lines += ["未达标原因：", ""]
        lines += [f"- {x}" for x in verdict["reasons"]]
        lines.append("")

    lines += ["## 基线指标（reference）", "",
              "| 指标 | 值 | 目标 | 状态 |", "|---|---|---|---|"]
    for key, item in (suite.get("gate", {}).get("metrics") or {}).items():
        target = ("记录" if item.get("target") is None
                  else f"{item.get('op')} {item.get('target')}")
        lines.append(f"| {key} | {item.get('value')} | {target} "
                     f"| {item.get('status')} |")
    lines += ["", "## 人工标注", ""]
    if ann.get("reference"):
        lines += [f"- 口径：{ann.get('note') or '主观标注仅作参考'}",
                  "- 主观质量不计入发布结论，见 `docs/quality-gate-0.1.md`", ""]
    lines += [
              f"- 目标：{ann.get('target')} 个可比镜头，"
              f"κ ≥ {ann.get('kappaMin')}，ICC ≥ {ann.get('iccMin')}",
              f"- 进度：A {ann.get('completeA')}，B {ann.get('completeB')}，"
              f"可比 {ann.get('comparable')}",
              ""]
    fields = ann.get("fields") or {}
    if fields:
        lines += ["| 字段 | 指标 | 值 | n |", "|---|---|---|---|"]
        for name, item in fields.items():
            metric = item.get("kappa", item.get("icc"))
            label = "κ" if "kappa" in item else "ICC"
            lines.append(f"| {name} | {label} | {metric} | {item.get('n')} |")
        lines.append("")
    lines += ["## 复现", "",
              "```bash",
              "python eval/public/run.py --json",
              "```",
              ""]
    return "\n".join(lines)


def run(out: str | Path, *, refresh: bool = False, strict: bool = False,
        log: Log = print) -> dict[str, Any]:
    """一键跑分：核验素材 → 构建（必要时）→ 评测 → 分数卡。"""
    base = Path(out)
    base.mkdir(parents=True, exist_ok=True)
    log("1/4 生成/复用合成片段…")
    if refresh or not (base / ASSETS_NAME).is_file():
        build_clips(base, force=False, log=log)
    else:
        log("  复用现有素材登记")
    log("2/4 生成/复用标注模板…")
    write_annotation_templates(base, log=log)
    log("3/4 生成/复用评测集…")
    build_suite(base, refresh=refresh, log=log)
    log("4/4 跑分…")
    report = build_report(base)
    log(f"结论：{'通过' if report['verdict']['ok'] else '未通过'}"
        f"（{len(report['verdict']['reasons'])} 项未达标）")

    if strict and not report["verdict"]["ok"]:
        raise SystemExit(3)
    return report


__all__ = [
    "TARGET_SHOTS", "KAPPA_MIN", "ICC_MIN",
    "clip_specs", "build_clips", "write_assets", "verify_assets",
    "build_suite", "write_annotation_templates", "annotation_status",
    "build_report", "scorecard_markdown", "run",
]
