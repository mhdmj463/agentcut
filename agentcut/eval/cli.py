"""`agentcut eval` 子命令入口。

  python -m agentcut eval prepare --limit 50
  python -m agentcut eval smoke --limit 30
  python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode fusion
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import annotate, prepare
from .cases import init_suite
from .dataset import load_queries
from .imitation import evaluate_auto, evaluate_imitation
from .quality import THRESHOLDS, evaluate_suite, gate
from .quality import print_summary as print_quality
from .quality import write_report as write_quality
from .reference import evaluate_reference
from .retrieval import MODES, evaluate, print_summary, write_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentcut eval", description="P2 视觉检索评测")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare", help="抽样镜头，生成标注模板与联系表")
    p.add_argument("--limit", type=int, default=50, help="抽样镜头数")
    p.add_argument("--home", help="素材库 home（默认工作区 .agentcut）")
    p.add_argument("--out", help="输出目录（默认 eval/annotations）")

    p = sub.add_parser("smoke", help="用现有转写生成弱标签冒烟查询")
    p.add_argument("--limit", type=int, default=30, help="查询数上限")
    p.add_argument("--home", help="素材库 home")
    p.add_argument("--out", help="输出目录（默认 eval/annotations）")

    p = sub.add_parser("annotators", help="生成标注文件（双人 A/B 或单人两轮）")
    p.add_argument("--limit", type=int, default=50, help="复制前 N 条")
    p.add_argument("--mode", choices=["dual", "single"], default="dual",
                   help="dual=双人 A/B；single=同一人两轮盲标 s1/s2")

    p = sub.add_parser("validate", help="校验标注完整性与取值范围")
    p.add_argument("--file", default="shots.A.jsonl")

    p = sub.add_parser("reset", help="清空某一轮标注重标（默认先备份）")
    p.add_argument("--file", default="shots.s2.jsonl")
    p.add_argument("--no-backup", action="store_true")

    p = sub.add_parser("agreement", help="计算双人标注一致性（κ / ICC）")
    p.add_argument("--a", default="shots.A.jsonl")
    p.add_argument("--b", default="shots.B.jsonl")
    p.add_argument("--json", action="store_true", help="打印 JSON 报告")
    p.add_argument("--out", help="把一致性报告写到该路径")
    p.add_argument("--target", type=int, default=20,
                   help="可比较镜头数目标（默认 20）")

    p = sub.add_parser("single", help="单人两轮盲标自一致性（κ / ICC）")
    p.add_argument("--s1", default="shots.s1.jsonl")
    p.add_argument("--s2", default="shots.s2.jsonl")
    p.add_argument("--json", action="store_true", help="打印 JSON 报告")
    p.add_argument("--out", help="把报告写到该路径")
    p.add_argument("--target", type=int, default=20,
                   help="两轮各自的完成镜头目标（默认 20）")

    p = sub.add_parser("retrieval", help="跑检索指标")
    p.add_argument("--queries", required=True, help="查询 JSONL")
    p.add_argument("--mode", default="fusion", choices=MODES)
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--split", help="只跑某个 split")
    p.add_argument("--home", help="素材库 home")
    p.add_argument("--out", help="报告目录（默认 eval/reports）")

    p = sub.add_parser("reference", help="参考拆解准确性")
    p.add_argument("--profile", required=True, help="ReferenceProfile JSON")
    p.add_argument("--truth", required=True, help="人工真值 JSON")
    p.add_argument("--out", help="报告文件路径")

    p = sub.add_parser("imitation", help="模仿质量")
    p.add_argument("--profile", required=True, help="ReferenceProfile JSON")
    p.add_argument("--plan", required=True, help="ImitationPlan JSON")
    p.add_argument("--variant", help="评测方案（默认推荐）")
    p.add_argument("--mapping", help="映射报告 JSON")
    p.add_argument("--human", help="人工评分 JSON")
    p.add_argument("--out", help="报告文件路径")

    p = sub.add_parser("auto", help="零基础全自动指标")
    p.add_argument("--report", required=True, help="imitation-report.json")
    p.add_argument("--profile", help="ReferenceProfile JSON（违规检查）")
    p.add_argument("--ir", help="project.ir.json（违规检查）")
    p.add_argument("--human", help="人工评分 JSON")
    p.add_argument("--out", help="报告文件路径")

    p = sub.add_parser("suite", help="批量评测 + 质量门")
    p.add_argument("--suite", required=True, help="suite 清单 JSON")
    p.add_argument("--split", help="只跑某个 split")
    p.add_argument("--strict", action="store_true",
                   help="缺失指标也判失败")
    p.add_argument("--out", help="报告目录（默认 eval/reports）")

    p = sub.add_parser("init-suite",
                       help="从参考片/Profile 生成评测集模板与基线")
    p.add_argument("references", nargs="+",
                   help="视频、ReferenceProfile JSON 或目录")
    p.add_argument("--out", required=True, help="评测集目录")
    p.add_argument("--split", help="case 的 split 标签")
    p.add_argument("--no-asr", action="store_true",
                   help="视频拆解时跳过转写")
    p.add_argument("--asr-model", default="base", help="whisper 模型大小")
    p.add_argument("--asr-lang", default=None, help="转写语言")
    p.add_argument("--concat", help="Concat 路径（视频拆解用）")
    p.add_argument("--no-baseline", action="store_true",
                   help="只生成模板，不跑首轮基线")

    p = sub.add_parser("gate", help="对已有评测报告执行质量门")
    p.add_argument("--report", required=True, help="评测报告 JSON")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--out", help="带质量门的报告输出路径")

    args = parser.parse_args(argv)
    home = Path(args.home) if getattr(args, "home", None) else None

    if args.cmd in ("reference", "imitation", "auto"):
        return _single(args)

    if args.cmd == "init-suite":
        try:
            result = init_suite(
                args.references, args.out, split=args.split,
                asr=not args.no_asr, asr_model=args.asr_model,
                language=args.asr_lang, concat_bin=args.concat,
                run_baseline=not args.no_baseline)
        except (OSError, ValueError, FileNotFoundError) as exc:
            print(f"生成失败：{exc}", file=sys.stderr)
            return 1
        print(f"生成 {len(result['cases'])} 个 case → {result['suite']}")
        baseline = result.get("baseline")
        if baseline:
            print_quality(baseline["report"])
        return 0

    if args.cmd == "suite":
        try:
            report = evaluate_suite(args.suite, split=args.split,
                                    strict=args.strict)
        except (OSError, ValueError, FileNotFoundError) as exc:
            print(f"评测失败：{exc}", file=sys.stderr)
            return 1
        print_quality(report)
        path = write_quality(report, Path(args.out) if args.out else None)
        print(f"\n报告 {path}")
        return 0 if report["gate"]["ok"] else 1

    if args.cmd == "gate":
        raw = _load(args.report)
        result = gate(raw, strict=args.strict)
        raw["gate"] = result
        _print_gate(result)
        if args.out:
            _write(raw, args.out)
            print(f"报告 {args.out}")
        return 0 if result["ok"] else 1

    if args.cmd == "prepare":
        out = Path(args.out) if args.out else None
        r = prepare.run_prepare(home, limit=args.limit, out_dir=out)
        print(f"镜头 {r['shots']} 个")
        print(f"模板 {r['shotsPath']}")
        print(f"联系表 {r['sheetPath']}")
        print("下一步：对照 rubric 填写 shots.todo.jsonl；首批建议 50 个校准 rubric。")
        return 0

    if args.cmd == "smoke":
        out = Path(args.out) if args.out else None
        r = prepare.run_smoke(home, limit=args.limit, out_dir=out)
        print(f"弱标签查询 {r['queries']} 条 → {r['path']}")
        print("注意：弱标签只验证链路，不能作为效果结论。")
        return 0

    if args.cmd == "annotators":
        if args.mode == "single":
            made = annotate.init_single(limit=args.limit)
            print("已生成单人两轮标注文件（第二轮请隔 24 小时后再标，避免记忆污染）：")
        else:
            made = annotate.init_annotators(limit=args.limit)
            print("已生成双人标注文件：")
        for name, n in made.items():
            print(f"  {name}  {n} 条")
        print("启动 `python -m agentcut serve`，打开 /annotate 开始标注。")
        return 0

    if args.cmd == "validate":
        path = annotate.resolve(args.file)
        records = annotate.load(path)
        errors = annotate.validate(records)
        p = annotate.progress(records)
        print(f"{args.file}  完成 {p['complete']}/{p['total']}")
        if errors:
            print(f"发现 {len(errors)} 个问题：")
            for e in errors[:30]:
                print(f"  - {e}")
            if len(errors) > 30:
                print(f"  … 其余 {len(errors) - 30} 条")
            return 1
        print("校验通过")
        return 0

    if args.cmd == "reset":
        r = annotate.reset(args.file, backup=not args.no_backup)
        print(f"{r['file']}  已清空 {r['records']} 条标注")
        if r["backup"]:
            print(f"原文件已备份到 {Path(r['backup']).name}")
        print("重新打开 /annotate?file=" + r["file"] + " 开始标注。")
        return 0

    if args.cmd == "agreement":
        a = annotate.resolve(args.a)
        b = annotate.resolve(args.b)
        report = annotate.agreement(a, b)
        # 判定口径与 eval/README.md 一致：κ ≥ 0.6、ICC ≥ 0.7、可比 ≥ 目标
        issues: list[str] = []
        if report["completePairs"] < args.target:
            issues.append(f"可比较镜头 {report['completePairs']}/{args.target}")
        for field, m in (report.get("fields") or {}).items():
            if "kappa" in m and m["kappa"] < 0.6:
                issues.append(f"{field} κ={m['kappa']} < 0.6")
            if "icc" in m and m["icc"] < 0.7:
                issues.append(f"{field} ICC={m['icc']} < 0.7")
        report["target"] = args.target
        report["ok"] = not issues
        report["issues"] = issues

        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0

        print(f"重叠镜头 {report['overlap']} 个；"
              f"A 完成 {report['completeA']}，B 完成 {report['completeB']}，"
              f"可比较 {report['completePairs']}/{args.target}")
        if not report["fields"]:
            print("还没有可比较的完整标注对。请让 A/B 都完成同一批镜头后再跑。")
            return 0
        for field, m in report["fields"].items():
            metric = m.get("kappa", m.get("icc"))
            name = "κ" if "kappa" in m else "ICC"
            print(f"  {field:<18} {name} {metric:.3f}  n={m['n']}")
        if issues:
            print(f"\n一致性未达标（{len(issues)} 项）：")
            for item in issues:
                print(f"  - {item}")
        else:
            print("\n一致性达标")
        return 0

    if args.cmd == "single":
        s1 = annotate.resolve(args.s1)
        s2 = annotate.resolve(args.s2)
        report = annotate.single_agreement(s1, s2, target=args.target)
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0

        print(f"模式：单人两轮盲标（自一致性）")
        print(f"第一轮完成 {report['completeS1']}/{report['target']}，"
              f"第二轮完成 {report['completeS2']}/{report['target']}，"
              f"可比 {report['pairs']}/{report['target']}，"
              f"间隔 {report['gapHours']}h")
        for field, m in (report.get("fields") or {}).items():
            metric = m.get("kappa", m.get("icc"))
            name = "κ" if "kappa" in m else "ICC"
            print(f"  {field:<18} {name} {metric:.3f}  n={m['n']}")
        if report["issues"]:
            print("\n自一致性未达标：")
            for item in report["issues"]:
                print(f"  - {item}")
        else:
            print("\n自一致性达标")
        print(f"注意：{report['caveat']}")
        return 0

    queries = load_queries(args.queries, split=args.split)
    if not queries:
        print("没有可跑的查询", file=sys.stderr)
        return 1
    report = evaluate(queries, home, mode=args.mode, k=args.k)
    print_summary(report)
    path = write_report(report, Path(args.out) if args.out else None)
    print(f"\n报告 {path}")
    return 0


# ---------------------------------------------------------------------------
# 单例评测
# ---------------------------------------------------------------------------

def _single(args) -> int:
    try:
        if args.cmd == "reference":
            doc = evaluate_reference(_load(args.profile), _load(args.truth))
        elif args.cmd == "imitation":
            doc = evaluate_imitation(
                _load(args.profile), _load(args.plan),
                mapping=_load_opt(args.mapping),
                human=_load_opt(args.human), variant=args.variant)
        else:
            doc = evaluate_auto(
                _load(args.report), profile=_load_opt(args.profile),
                ir=_load_opt(args.ir), human=_load_opt(args.human))
    except (OSError, ValueError, FileNotFoundError) as exc:
        print(f"评测失败：{exc}", file=sys.stderr)
        return 1

    doc["gate"] = gate(doc, {args.cmd: THRESHOLDS[args.cmd]})
    _print_single(doc, args.cmd)
    path = Path(args.out) if args.out else _default_report(args.cmd)
    _write(doc, path)
    print(f"\n报告 {path}")
    return 0 if doc["gate"]["ok"] else 1


def _print_single(doc: dict, kind: str) -> None:
    metrics = doc.get("metrics") or {}
    if kind == "reference":
        print(f"节拍角色召回   {_fmt(metrics.get('roleRecall'))}")
        print(f"节奏 JS 距离   {_fmt(metrics.get('pacingDistance'))}")
        print(f"景别 L1        {_fmt(metrics.get('shotSizeL1'))}")
        print(f"风格余弦       {_fmt(metrics.get('styleCosine'))}")
        print(f"低置信度占比   {_fmt(metrics.get('lowConfidenceRatio'))}")
        detail = doc.get("detail") or {}
        print(f"节拍匹配       {detail.get('matchedBeats')}/"
              f"{detail.get('truthBeats')}，角色正确 "
              f"{detail.get('roleMatches')}")
    elif kind == "imitation":
        print(f"方案           {doc.get('variant')}")
        print(f"结构对齐       {_fmt(metrics.get('structureAlignment'))}")
        print(f"角色 LCS       {_fmt(metrics.get('roleLcs'))}")
        print(f"时长相似度     {_fmt(metrics.get('durationSimilarity'))}")
        print(f"缺口率         {_fmt(metrics.get('gapRate'))}")
        print(f"人工像不像     {_fmt(metrics.get('likeness'))}")
        print(f"愿意发布       {metrics.get('wouldPublish')}")
    else:
        print(f"一键完成       {metrics.get('completed')}")
        print(f"首次出片       {_fmt(metrics.get('firstOutputSeconds'))} s")
        print(f"人工修改       {_fmt(metrics.get('manualEdits'))} 次")
        print(f"崩溃恢复       {metrics.get('crashRecovery')}")
        print(f"违规           {metrics.get('violationCount')} 项")
    _print_gate(doc.get("gate") or {})


def _print_gate(result: dict) -> None:
    print(f"\n质量门        {'通过' if result.get('ok') else '未通过'}"
          f"（skipped {len(result.get('skipped') or [])}）")
    for key, item in (result.get("metrics") or {}).items():
        if item.get("status") in ("pass", "ok"):
            continue
        print(f"  {item.get('status'):<8} {key}  value={item.get('value')} "
              f"target={item.get('target')}")


def _fmt(value) -> str:
    if isinstance(value, (int, float)):
        return f"{float(value):.3f}"
    return "—" if value is None else str(value)


def _load(path: str | Path) -> dict:
    file = Path(path)
    if not file.is_file():
        raise FileNotFoundError(f"文件不存在：{file}")
    return json.loads(file.read_text(encoding="utf-8"))


def _load_opt(path: str | None) -> dict | None:
    return _load(path) if path else None


def _write(doc: dict, path: str | Path) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def _default_report(kind: str) -> Path:
    base = Path(__file__).resolve().parents[2] / "eval" / "reports"
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return base / f"{stamp}-{kind}.json"
