"""AgentCut 命令行入口。

    python -m agentcut doctor
    python -m agentcut probe <素材文件>
    python -m agentcut build examples/demo.json [--location DIR] [--name NAME]
    python -m agentcut inspect <工程文件夹>
    python -m agentcut segment <素材文件>
    python -m agentcut cutlist <素材文件>
    python -m agentcut cut <素材文件> --style lecture
    python -m agentcut reference <参考视频> [--no-asr]
    python -m agentcut imitate <profile.json> --topic "主题" [--map]
    python -m agentcut map <plan.imitation.json> [--variant faithful]
    python -m agentcut auto <参考视频> --topic "主题" [--material DIR] [--out DIR]
    python -m agentcut serve [--host 127.0.0.1] [--port 8765]

编排逻辑都在 agentcut/services/，CLI 只负责参数与打印。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .adapter import ConcatError
from .assemble import AssemblyError
from .imitation import ImitationError
from .ir import PlanError
from .reference import ReferenceProfileError
from .services import cut as cut_service
from .services import auto as auto_service
from .services import imitation as imitation_service
from .services import library as library_service
from .services import models as models_service
from .services import project as project_service
from .services import reference as reference_service
from .services import script as script_service
from .services import timeline as timeline_service
from .services.config import DEFAULT_CONCAT, DEFAULT_LOCATION, Settings
from .regen import LockedConflict, RegenError


def _settings(args) -> Settings:
    return Settings(
        concat_bin=getattr(args, "concat", None) or DEFAULT_CONCAT,
        home=Path(args.home) if getattr(args, "home", None) else None,
        location=getattr(args, "location", None) or DEFAULT_LOCATION,
    )


# ---------------------------------------------------------------- 基础

def cmd_doctor(args) -> int:
    info = library_service.doctor(_settings(args))
    print(f"Concat      {info['concat']}  (API {info['apiVersion']})")
    print(f"MCP 模式    {info['mcpMode']}")
    print(f"可写目录    {info['writesUnder']}")
    print(f"工具数量    {info['tools']}")
    print(f"可执行文件  {info['binary']}")
    return 0


def cmd_probe(args) -> int:
    info = library_service.probe(_settings(args), args.file)
    v = info.get("video") or {}
    print(f"文件        {info.get('path')}")
    print(f"类型        {info.get('kind')}")
    print(f"时长        {info.get('duration')} s")
    if v:
        print(f"画面        {v.get('width')}x{v.get('height')} @ "
              f"{v.get('frameRate')} fps ({v.get('frameRateFraction')}) · {v.get('codec')}")
    audio = info.get("audioTracks") or []
    print(f"音频轨      {len(audio)} " +
          (f"({audio[0].get('codec')} {audio[0].get('sampleRate')}Hz)" if audio else ""))
    return 0


def cmd_build(args) -> int:
    result = timeline_service.build(
        _settings(args), args.plan, name=args.name,
        location=args.location, export=not args.no_export,
    )
    print(f"工程        {result['folder']}")
    print(f"期望时长    {result['expectedDuration']:.3f} s "
          f"({result.get('expectedFrames', 0)} 帧 @ {result.get('fps', 30)}fps)")
    if result["output"]:
        print(f"成片        {result['output']}")
    if result["issues"]:
        print("\n校验未通过：")
        for i in result["issues"]:
            print(f"  ✗ {i}")
        return 1
    print("\n校验通过：片段位置、数量、总时长均与 IR 一致")
    return 0


def cmd_inspect(args) -> int:
    info = timeline_service.inspect(_settings(args), args.folder, plan=args.plan)
    tl = info["timeline"]
    print(f"时间线      {tl.get('name')}  {tl.get('duration')} s  "
          f"{len(tl.get('clips', []))} 个片段")
    for c in sorted(tl.get("clips", []),
                    key=lambda c: (c.get("track", ""), c.get("start", 0))):
        print(f"  {c.get('id'):>4} {c.get('kind'):<6} {c.get('track'):<4} "
              f"tl[{c.get('start')}..{c.get('end')}] dur={c.get('duration')} "
              f"speed={c.get('speed', 1)}")
    if args.plan:
        if info["issues"]:
            print("\n与 IR 不一致：")
            for i in info["issues"]:
                print(f"  ✗ {i}")
            return 1
        print("\n与 IR 一致")
    return 0


# ---------------------------------------------------------------- 素材库

def cmd_library(args) -> int:
    s = library_service.stats(_settings(args))
    print(f"素材库 home : {s['home']}")
    print(f"数据库      : {s['db']}")
    print(f"素材数      : {s['media']}")
    print(f"镜头数      : {s['shots']}")
    print(f"总素材时长  : {s['mediaSeconds']:.1f} s")
    return 0


def cmd_index(args) -> int:
    report = library_service.index(
        args.dir, _settings(args), threshold=args.threshold,
        min_len=args.min_len, reindex=args.reindex, asr=not args.no_asr,
        asr_model=args.asr_model, asr_lang=args.asr_lang,
        do_embed=not args.no_embed,
    )
    print(f"扫描目录    : {report['source']}")
    print(f"素材库 home : {report['home']}")
    print(f"\n扫描 {report['scanned']} 个文件：索引 {report['indexed']}，"
          f"跳过 {report['skipped']}，失败 {len(report['failed'])}")
    for f in report["failed"]:
        print(f"  ✗ {f}")
    return 1 if report["failed"] else 0


def cmd_search(args) -> int:
    sizes = [s.strip() for s in (args.shot_size or "").replace("，", ",").split(",")
             if s.strip()]
    medias = [int(m) for m in (args.media or "").replace("，", ",").split(",")
              if m.strip().isdigit()]
    report = library_service.search_hits(
        args.query or "", _settings(args), n=args.n,
        semantic=not args.no_semantic, mode=args.mode,
        shot_sizes=sizes, media_ids=medias,
        has_face=True if args.faces else None)
    hits = report["hits"]
    if sizes or medias or args.faces:
        parts = []
        if sizes:
            parts.append("景别 " + "/".join(sizes))
        if medias:
            parts.append("素材 " + ",".join(str(m) for m in medias))
        if args.faces:
            parts.append("仅含人脸")
        print(f"过滤：{'；'.join(parts)}")
    if not hits:
        print("无匹配镜头（尝试不带 query 列出全部：python -m agentcut search '' --n 20）")
        return 0
    print(f"找到 {len(hits)} 个匹配镜头（{report['mode']}）：\n")
    if report.get("degraded"):
        for d in report["degraded"]:
            print(f"  ⚠ {d}")
        print()
    for i, h in enumerate(hits):
        print(f"[{i}] {h['basename']}")
        print(f"    t=[{h['tIn']:.2f}..{h['tOut']:.2f}]  时长 {h['duration']:.2f}s  "
              f"相似度 {h['score']:.3f}")
        if h.get("scores"):
            detail = "  ".join(f"{k}={v:.3f}" for k, v in h["scores"].items())
            print(f"    分路: {detail}")
        if h["transcript"]:
            print(f"    转写: {h['transcript'][:80]}")
        if h["keyframe"]:
            print(f"    关键帧: {h['keyframe']}")
        print()
    return 0


def cmd_cards(args) -> int:
    report = library_service.cards(_settings(args), refresh=args.refresh)
    print(f"镜头 {report['total']} 个，景别分布：")
    for r in report["sizes"]:
        print(f"  {r['shotSize']:<4} {r['count']:>3} 个  平均画质 {r['avgQuality']:.2f}")
    facets = library_service.facets(_settings(args))
    if facets["media"]:
        print("\n素材（search --media 用这里的 id）：")
        for m in facets["media"]:
            print(f"  [{m['mediaId']:>3}] {m['basename']}  {m['shotCount']} 个镜头")
    if facets["total"]:
        print(f"\n检测到人脸的镜头：{facets['faces']}/{facets['total']}"
              "（search --faces 只保留这些）")
    return 0


def cmd_visual(args) -> int:
    report = library_service.visual_index(
        _settings(args), force=args.force, media_id=args.media_id)
    print(f"模型        {report['model']}")
    if report.get("error"):
        print(f"未建立索引  {report['error']}")
        return 1
    print(f"镜头        {report['shots']}")
    print(f"帧          {report['frames']}")
    if report.get("skipped"):
        print(f"状态        {report['skipped']}")
    return 0


def cmd_embed(args) -> int:
    report = library_service.embed_library(_settings(args))
    if report.get("error"):
        print(f"文本嵌入未完成  {report['error']}")
        return 1
    print(f"素材        {report['media']}")
    print(f"镜头        {report['shots']}")
    if not report["shots"]:
        print("状态        已是最新")
    return 0


def cmd_eval(args) -> int:
    from .eval.cli import main as eval_main
    return eval_main(args.rest)


# ---------------------------------------------------------------- E4 脚本驱动

def cmd_script(args) -> int:
    doc = script_service.parse_script(path=args.file, out=args.out)
    units = doc["units"]
    print(f"共 {len(units)} 个语义单元（来源 {doc['source']}）\n")
    for u in units:
        print(f"[{u['id']:>2}] {u['text']}")
        print(f"     主体={u['subject'] or '-'}  动作={u['action'] or '-'}  "
              f"场景={u['scene'] or '-'}  时间={u['time'] or '-'}  "
              f"地点={u['place'] or '-'}  情绪={u['emotion'] or '-'}")
    miss = doc["stats"]["missing"]
    miss_text = "，".join(f"{k} {v}" for k, v in miss.items() if v)
    print("\n抽取缺口：" + (miss_text or "无"))
    if doc.get("out"):
        print(f"\n已写出 {doc['out']}")
    return 0


def cmd_query(args) -> int:
    doc = script_service.build_query(
        args.units, max_candidates=args.max_candidates, out=args.out)
    print(f"共 {len(doc['units'])} 条检索意图（画幅 {doc['project']['aspect']}）\n")
    for u in doc["units"]:
        print(f"[{u['unitId']:>2}] {u['shotSize']} · {u['duration']}s · "
              f"{u['emotion'] or '-'}  {u['semanticQuery']}")
        print(f"     关键词 {' / '.join(u['keywords']) or '-'}")
        print(f"     依据 {u['reason']}")
    if doc.get("out"):
        print(f"\n已写出 {doc['out']}")
    return 0


def cmd_rank(args) -> int:
    report = script_service.rank_plan(
        args.plan, _settings(args), n=args.n, top=args.top,
        weights=args.weights, no_semantic=args.no_semantic, out=args.json)
    for u in report["units"]:
        q = u["query"]
        ranked = u["candidates"]
        print(f"[{q['unitId']:>2}] {q['text']}")
        print(f"     想要 {q['shotSize']} · {q['duration']}s · {q['semanticQuery']}")
        if not ranked:
            print("     ⚠ 无候选（素材库为空或授权不可用）")
        for i, r in enumerate(ranked):
            print(f"     {i + 1}. {r['basename']} "
                  f"[{r['tIn']:.2f}..{r['tOut']:.2f}] "
                  f"{r['duration']:.2f}s → {r['total']:.3f}")
            print(f"        {r['reason']}")
        print()
    if report.get("out"):
        print(f"已写出 {report['out']}")
    return 0


def cmd_assemble(args) -> int:
    try:
        result = script_service.assemble(
            args.plan, _settings(args), name=args.name or
            f"script-cut-{Path(args.plan).stem}", n=args.n,
            weights=args.weights, no_semantic=args.no_semantic,
            captions=not args.no_captions, caption_style=args.caption_style,
            out=args.out, report=args.report,
        )
    except AssemblyError as e:
        print(f"装配失败：{e}", file=sys.stderr)
        return 2

    plan = result["plan"]
    report = result["report"]
    print(f"工程 {Path(args.out).stem}：{report['stats']['units']} 个单元 → "
          f"{len(plan['clips'])} 个片段，总时长 {report['duration']:.2f}s")
    print(f"匹配 {report['stats']['matched']}，降级 {report['stats']['degraded']}，"
          f"复用镜头 {report['stats']['reused']}")
    if report["warnings"]:
        print(f"\n提示 {len(report['warnings'])} 条：")
        for w in report["warnings"][:10]:
            print(f"  · 单元 {w['unitId']} [{w['kind']}] {w['detail']}")
    for u in report["units"]:
        flag = "降级" if u["degraded"] else "    "
        print(f"  [{u['unitId']:>2}] {flag} {u['basename']} "
              f"[{u['srcIn']:.2f}..{u['srcOut']:.2f}] → tl {u['tlIn']:.2f}")
    print(f"\nIR   {result['out']}\n报告 {result['reportPath']}")
    return 0


def cmd_diff(args) -> int:
    rejects = {int(x) for x in (args.reject or "").split(",") if x.strip()}
    try:
        report = timeline_service.diff(args.a, args.b, rejects)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    changes = report["changes"]
    if not changes:
        print("两份 IR 没有内容改动"
              + (f"（{report['shifted']} 段仅时间码顺延）"
                 if report["shifted"] else ""))
    else:
        labels = {"replace": "换素材", "trim": "调入出点", "speed": "变速",
                  "add": "新增", "remove": "移除"}
        for c in changes:
            print(f"[{c['id']}] {labels.get(c['kind'], c['kind'])} · "
                  f"单元 {c['unitId'] if c['unitId'] is not None else '-'} · "
                  f"{c['decision']}")
            print(f"    台词：{c['text']}")
            print(f"    改动：{c['reason']}")
        if report["shifted"]:
            print(f"另有 {report['shifted']} 段仅时间码顺延，未计为内容改动")
    print(f"\n共 {report['summary']['changes']} 条内容改动："
          f"{report['summary']['byKind']}")
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(f"已写出 {out}")
    return 0


def cmd_lock(args) -> int:
    units = {int(x) for x in args.units.split(",") if x.strip()}
    result = timeline_service.lock(
        args.plan, units, unlock=args.unlock, out=args.out or args.plan)
    if not result["units"]:
        print(f"未找到单元 {sorted(units)} 对应的片段", file=sys.stderr)
        return 1
    action = "解锁" if args.unlock else "锁定"
    print(f"已{action}单元 {result['units']} → {result['out']}")
    return 0


def cmd_regen(args) -> int:
    units = [int(x) for x in args.unit.split(",") if x.strip()]
    try:
        result = timeline_service.regen(
            args.base, args.query, units, out=args.out,
            report_path=args.report, settings=_settings(args),
            weights=args.weights, n=args.n, no_semantic=args.no_semantic,
            force=args.force,
        )
    except LockedConflict as e:
        print(f"冲突：{e}", file=sys.stderr)
        if e.suggestion:
            s = e.suggestion
            print(f"  建议候选：{s.hit.basename} "
                  f"[{s.hit.t_in:.2f}..{s.hit.t_out:.2f}] "
                  f"{s.hit.duration:.2f}s 总分 {s.total:.3f}", file=sys.stderr)
        print("如需强制覆盖，加 --force", file=sys.stderr)
        return 4
    except RegenError as e:
        print(f"重生成失败：{e}", file=sys.stderr)
        return 3

    for rep in result["reports"]:
        print(f"单元 {rep['unit']} → {rep['basename']} "
              f"[{rep['after']['srcIn']}..{rep['after']['srcOut']}] "
              f"speed={rep['after']['speed']} 槽位 {rep['slot']['duration']}s")
        if rep["stretched"]:
            print(f"  · 候选偏短，已降速到 {rep['after']['speed']}x 保持时间码")
    print(f"已写出 {result['out']}（其他区间时间码未变）")
    if result.get("reportPath"):
        print(f"报告 {result['reportPath']}")
    return 0


# ---------------------------------------------------------------- E3 粗剪

def _cut_kwargs(args) -> dict:
    return {
        "style": args.style,
        "reindex": args.reindex,
        "asr_model": args.asr_model,
        "asr_lang": args.asr_lang,
        "min_silence": args.min_silence,
        "use_fillers": not args.no_filler,
        "use_repetition": not args.no_repeat,
        "keep_ids": {s.strip() for s in (args.keep or "").split(",") if s.strip()}
        or None,
        "captions": not getattr(args, "no_captions", False),
    }


def _print_cutlist(a: dict) -> None:
    print(f"删除 {len(a['cuts'])} 段，共 {a['removedSeconds']:.2f}s"
          f"（占语音 {a['cutRatio']:.0%}）")
    for c in a["cuts"]:
        print(f"  {c['id']:<4} [{c['tIn']:6.2f}..{c['tOut']:6.2f}] "
              f"{c['duration']:5.2f}s  {c['kind']:<10} "
              f"置信度 {c['confidence']:.2f}  {c['reason']}")
    print(f"保留 {len(a['keeps'])} 段，成片预计 {a['outDuration']:.2f}s")


def _dump_cut_json(path: str, analysis: dict) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(analysis, ensure_ascii=False, indent=2),
                   encoding="utf-8")


def cmd_segment(args) -> int:
    analysis = cut_service.analyze(args.media, _settings(args), **_cut_kwargs(args))
    if not analysis.segments:
        print("未识别到语音（素材可能没有旁白）")
        return 1
    doc = cut_service.analysis_dict(analysis)
    print(f"共 {len(doc['segments'])} 句，语音跨度 "
          f"{doc['speechSeconds']:.2f}s\n")
    for i, s in enumerate(doc["segments"], 1):
        print(f"[{i:>2}] [{s['tIn']:7.2f}..{s['tOut']:7.2f}] "
              f"({s['tOut'] - s['tIn']:4.1f}s)  {s['text']}")
    return 0


def cmd_cutlist(args) -> int:
    analysis = cut_service.analyze(args.media, _settings(args), **_cut_kwargs(args))
    if not analysis.words:
        print("未识别到语音（素材可能没有旁白）")
        return 1
    doc = cut_service.analysis_dict(analysis)
    print(f"素材 {doc['duration']:.2f}s，语音跨度 "
          f"{doc['speechSeconds']:.2f}s\n")
    _print_cutlist(doc)
    if args.json:
        _dump_cut_json(args.json, doc)
        print(f"\n已写出 {args.json}")
    return 0


def cmd_cut(args) -> int:
    try:
        result = cut_service.run(
            args.media, _settings(args), **_cut_kwargs(args),
            max_remove=args.max_remove, force=args.force,
            name=args.name, location=args.location,
            export=not args.no_export,
        )
    except cut_service.CutAborted as e:
        if e.analysis:
            print(f"素材 {e.analysis['duration']:.2f}s，语音跨度 "
                  f"{e.analysis['speechSeconds']:.2f}s")
            _print_cutlist(e.analysis)
            if args.json:
                _dump_cut_json(args.json, e.analysis)
        print(f"\n{e}，疑似检测有误。"
              f"用 --keep 恢复指定区间，或 --force 强制执行。")
        return 4
    except cut_service.NoSpeechError:
        print("未识别到语音（素材可能没有旁白）")
        return 1

    analysis = result["analysis"]
    build = result["build"]
    print(f"素材 {analysis['duration']:.2f}s，语音跨度 "
          f"{analysis['speechSeconds']:.2f}s")
    _print_cutlist(analysis)
    if args.json:
        _dump_cut_json(args.json, analysis)

    print(f"\n工程        {build['folder']}")
    print(f"成片时长    {build['expectedDuration']:.3f} s "
          f"({build.get('expectedFrames', 0)} 帧 @ {build.get('fps', 30)}fps)")
    print(f"字幕        {len(analysis['plan'].get('captions', []))} 条")
    if build["output"]:
        print(f"成片        {build['output']}")
    if build["issues"]:
        print("\n校验未通过：")
        for i in build["issues"]:
            print(f"  ✗ {i}")
        return 1
    print("\n校验通过：片段数量、位置、总时长与 IR 一致")
    return 0


# ---------------------------------------------------------------- 服务

def cmd_reference(args) -> int:
    doc = reference_service.analyze(
        _settings(args), args.file,
        use_asr=not args.no_asr, asr_model=args.asr_model,
        language=args.asr_lang, log=print,
    )
    src = doc["source"]
    pacing = doc["pacing"]
    visual = doc["visual"]
    audio = doc["audio"]
    print(f"\n参考视频    {src['width']}x{src['height']} · "
          f"{src['duration']:.2f}s · {len(doc['structure']['beats'])} 个节拍")
    print(f"结构        {' → '.join(doc['structure']['roleSequence'])}")
    print(f"节奏        {pacing['cutsPerMinute']} 切/分 · "
          f"中位镜头 {pacing['medianShot']}s · 静音 {pacing['silenceRatio']:.0%}")
    print(f"视觉        景别 {visual['shotSizeDistribution']} · "
          f"调色板 {' '.join(visual['palette']) or '—'}")
    print(f"音频        语速 {audio['speechRate'] or '—'} 字/秒 · "
          f"响度 {audio['loudnessLufs'] or '—'} dBFS · "
          f"音乐 {audio['music']}")

    out = Path(args.out) if args.out else Path(args.file).with_suffix(".reference.json")
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\nReferenceProfile 已写出 {out}")
    return 0


def _print_mapping(result: dict) -> None:
    stats = result["report"]["stats"]
    print(f"\n素材映射    方案 {result['variant']} · 节拍 {stats['beats']} · "
          f"槽位 {stats['slots']} · 视频片段 {stats['videoClips']} · "
          f"命中 {stats['mapped']} · 相邻复用 {stats['reusedNeighbor']} · "
          f"免费素材 {stats['freeStock']} · 文字卡 {stats['textCards']} · "
          f"覆盖率 {stats['sourceCoverage']:.0%}")
    gaps = result["report"].get("gaps") or []
    if gaps:
        print(f"缺口 {len(gaps)} 处：")
        for g in gaps[:8]:
            print(f"  · {g['beatId']} 槽 {g['slotIndex']} "
                  f"[{g['start']:.2f}..{g['end']:.2f}] {g['kind']} "
                  f"{g['reason']}")
    for warning in result["report"].get("warnings") or []:
        print(f"  ⚠ {warning}")
    print(f"映射 IR     {result['out']}")
    print(f"映射报告    {result['reportPath']}")


def cmd_imitate(args) -> int:
    result = imitation_service.build(
        _settings(args), args.profile, topic=args.topic or "",
        duration=args.duration, aspect=args.aspect, fps=args.fps,
        captions=not args.no_captions, use_library=args.library,
        out=args.out, ir_dir=args.ir_dir,
    )
    plan = result["plan"]
    summary = result["summary"]
    print(f"目标         {summary['canvas']} · "
          f"{summary['targetDuration']:.2f}s · 主题 "
          f"{plan['target']['topic'] or '（未填）'}")
    print(f"节拍         {' → '.join(b['role'] for b in plan['skeleton']['beats'])}")
    print("\n方案：")
    for v in summary["variants"]:
        print(f"  {v['name']:<3} {v['id']:<9} 节拍 {v['beatCount']} · "
              f"镜头约 {v['shotsNeeded']} · 文字卡 {v['textCards']} · "
              f"缺口 {v['gaps']} · 渲染约 {v['renderSeconds']}s")
    decisions = {d["decision"]: d for d in plan["report"]["decisions"]}
    rec = decisions.get("recommendedVariant")
    if rec:
        print(f"\n推荐方案     {rec['value']}（{rec['reason']}）")
    risks = plan["report"]["risks"]
    if risks:
        print(f"\n风险 {len(risks)} 条：")
        for r in risks[:6]:
            print(f"  · [{r['kind']}] {r['reason']}")
    print(f"\n计划         {result['out']}")
    print(f"报告         {result['reportPath']}")
    print(f"IR 骨架      {result['irDir']}")
    for vid, path in result["irPaths"].items():
        print(f"  {vid:<9} {path}")
    if getattr(args, "map", False):
        mapped = imitation_service.map_plan(
            _settings(args), result["out"], variant_id=args.variant,
            n=args.n, weights=args.weights, no_semantic=args.no_semantic,
            allow_free_stock=args.allow_free_stock, log=print)
        _print_mapping(mapped)
    return 0


def cmd_map(args) -> int:
    result = imitation_service.map_plan(
        _settings(args), args.plan, variant_id=args.variant,
        n=args.n, weights=args.weights, no_semantic=args.no_semantic,
        allow_free_stock=args.allow_free_stock, out=args.out,
        report=args.report, log=print)
    _print_mapping(result)
    return 0


def _print_auto_checks(check: dict) -> None:
    for item in check.get("checks") or []:
        if item["severity"] == "ok":
            continue
        mark = "✗" if item["severity"] == "error" else "⚠"
        print(f"  {mark} {item['message']}")


def cmd_auto(args) -> int:
    music = None
    if getattr(args, "music_on", False):
        music = True
    elif getattr(args, "music_off", False):
        music = False
    settings = _settings(args)
    # 未显式传 --music-dir 时，用「模型管理」里保存的音乐目录。
    music_dir = args.music_dir
    if not music_dir:
        configured = models_service.music_dir(settings)
        if configured.is_dir():
            music_dir = str(configured)
    result = auto_service.auto(
        settings, args.reference, topic=args.topic or "",
        material=args.material, out_dir=args.out_dir,
        duration=args.duration, aspect=args.aspect, fps=args.fps,
        captions=not args.no_captions, music=music,
        music_dir=music_dir,
        variant=args.variant, n=args.n, weights=args.weights,
        no_semantic=args.no_semantic, allow_free_stock=args.allow_free_stock,
        asr=not args.no_asr, asr_model=args.asr_model,
        language=args.asr_lang, export=not args.no_export,
        preview=not args.no_preview,
        quality_mode=args.quality_mode,
        quality_allowlist=args.quality_allowlist,
        max_self_check_issues=args.max_check_issues,
        max_render_issues=args.max_render_issues,
        max_violations=args.max_violations,
        max_elapsed_seconds=args.max_elapsed,
        log=print,
    )
    ref = result["summary"]["reference"]
    target = result["summary"]["target"]
    stats = result["summary"]["mapping"]
    print(f"\n参考        {ref['canvas']} · {ref['duration']:.2f}s · "
          f"{ref['beats']} 个节拍")
    print(f"目标        {target['canvas']} · {target['duration']:.2f}s · "
          f"字幕 {'开' if target['captions'] else '关'} · 方案 "
          f"{result['summary']['variant']}")
    print(f"素材映射    槽位 {stats['slots']} · 命中 {stats['mapped']} · "
          f"相邻复用 {stats['reusedNeighbor']} · 免费素材 "
          f"{stats['freeStock']} · 文字卡 {stats['textCards']} · 覆盖率 "
          f"{stats['sourceCoverage']:.0%}")
    music = result.get("music")
    if music:
        print(f"背景音乐    {music['name']} · 音量 {music['volume']} · "
              f"循环 {music['loops']} 段 · 匹配分 {music.get('matchScore')}")
    elif args.music_dir:
        print("背景音乐    未匹配到可用曲目（保留原声/静音）")
    deliveries = result["deliveries"]
    if deliveries.get("out"):
        print(f"成片        {deliveries['out']}")
    if deliveries.get("preview"):
        print(f"样片        {deliveries['preview']}")
    print(f"工程        {deliveries['project']}")
    print(f"参考拆解    {deliveries['profile']}")
    print(f"交付报告    {deliveries['report']}")
    check = result["checks"]
    print(f"\n自检        {'通过' if check['ok'] else '未完全通过'} · "
          f"问题 {len(check['issues'])} · 提示 {len(check['warnings'])}")
    _print_auto_checks(check)
    gate = result.get("qualityGate") or {}
    mode = gate.get("deliveryMode")
    print(f"交付模式    {'极简交付' if mode == 'minimal' else '人工复核'}"
          f"（质量门 {gate.get('mode')}）")
    for reason in gate.get("reasonsText") or []:
        print(f"  ⚠ {reason}")
    if result["repairs"]:
        print(f"自动修复    {len(result['repairs'])} 项（已重建一次）")
    if not result["ok"]:
        print("\n交付最接近版本，问题已写入 imitation-report.json")
        return 1
    return 0


def _read_json_file(path: str | None) -> dict | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _print_project(info: dict) -> None:
    s = info.get("summary") or {}
    print(f"项目        {info.get('package')}")
    print(f"画幅        {s.get('width')}x{s.get('height')} @ {s.get('fps')}fps")
    print(f"时长        {s.get('duration')} s · 片段 {s.get('clips')} · "
          f"轨道 {s.get('tracks')} · 素材 {s.get('media')}")
    if s.get("quality"):
        print(f"质量        {'极简交付' if s['quality'] == 'minimal' else '人工复核'}")


def cmd_project(args) -> int:
    home = _settings(args).library_home()
    action = args.action

    if action == "new":
        parent = args.parent or args.package or _settings(args).location
        info = project_service.new_project(
            parent, name=args.name or "未命名项目",
            timeline=_read_json_file(args.timeline),
            width=args.width, height=args.height, fps=args.fps, home=home)
    elif action == "open":
        if not args.package:
            print("需要项目包路径：project open <包>", file=sys.stderr)
            return 2
        info = project_service.open_project(args.package, home=home)
    elif action == "save":
        if not args.package or not args.timeline:
            print("需要项目包与 --timeline", file=sys.stderr)
            return 2
        doc = _read_json_file(args.timeline)
        info = project_service.save_project(
            args.package, doc, ui=_read_json_file(args.ui),
            snapshot=args.snapshot)
    elif action == "save-as":
        if not args.package or not args.target_dir:
            print("需要项目包与 --target-dir", file=sys.stderr)
            return 2
        info = project_service.save_as(
            args.package, args.target_dir, name=args.name, home=home)
    elif action == "snapshot":
        if not args.package:
            print("需要项目包路径", file=sys.stderr)
            return 2
        info = project_service.snapshot_current(args.package)
        print(f"快照        {info['path']}")
        if info.get("pruned"):
            print(f"已清理      {', '.join(info['pruned'])}")
        return 0
    elif action == "recent":
        data = project_service.load_recent(home, limit=args.limit)
        if not data["items"]:
            print("暂无最近项目")
            return 0
        for item in data["items"]:
            mark = "（路径失效）" if item.get("missing") else ""
            print(f"{item.get('name')}  {item.get('width')}x{item.get('height')}  "
                  f"{item.get('duration')}s  {item.get('openedAt')}{mark}")
            print(f"  {item.get('package')}")
        return 0
    elif action == "status":
        if not args.package:
            print("需要项目包路径", file=sys.stderr)
            return 2
        info = project_service.status(args.package)
        print(f"上次正常退出 {info.get('lastCleanExitAt') or '无'}")
        print(f"需要恢复     {'是' if info.get('needsRecovery') else '否'}")
        for snap in info["snapshots"]:
            print(f"  快照 {snap['name']}  {snap['savedAt']}")
        return 0
    elif action == "recover":
        if not args.package:
            print("需要项目包路径", file=sys.stderr)
            return 2
        info = project_service.recover_project(
            args.package, snapshot=args.snapshot, target_dir=args.target_dir,
            home=home)
        print(f"已恢复为    {info['package']}")
        print(f"来源快照    {info['recoveredFrom']['snapshot']}")
        _print_project(info)
        return 0
    elif action == "relink":
        if not args.package or not args.map:
            print("需要项目包与至少一个 --map ID=路径", file=sys.stderr)
            return 2
        mapping = {}
        for pair in args.map:
            key, sep, value = pair.partition("=")
            if not sep or not key or not value:
                print(f"无效映射：{pair}（格式 ID=路径）", file=sys.stderr)
                return 2
            mapping[key] = value
        info = project_service.relink_media(args.package, mapping)
        print(f"已重链 {len(info['changed'])} 个素材：")
        for c in info["changed"]:
            print(f"  {c['id']}: {c['from']} → {c['to']}")
        if info["missingMedia"]:
            print(f"仍缺失 {len(info['missingMedia'])} 个")
        return 0
    elif action == "import":
        if not args.package:
            print("需要 Concat 工程目录或 project.ir.json", file=sys.stderr)
            return 2
        info = project_service.import_project(
            args.package, name=args.name, parent=args.parent, home=home)
        print(f"已导入为    {info['package']}")
        print(f"来源        {info['importedFrom']['ir']}")
        _print_project(info)
        return 0
    elif action == "close":
        if not args.package:
            print("需要项目包路径", file=sys.stderr)
            return 2
        project = project_service.close_project(args.package)
        print(f"已标记正常退出：{project['lastCleanExitAt']}")
        return 0
    else:
        print(f"未知动作：{action}", file=sys.stderr)
        return 2

    _print_project(info)
    if action == "open":
        if info.get("migrated"):
            print("已迁移      旧 IR → v2")
        if info.get("recovery", {}).get("needsRecovery"):
            print("检测到未正常退出，可用 project recover 恢复快照")
        if info["missingMedia"]:
            print(f"缺失素材    {len(info['missingMedia'])} 个：")
            for m in info["missingMedia"]:
                print(f"  {m['id']}  {m['path']}")
    return 0


def cmd_plugin(args) -> int:
    from . import plugins

    if args.action == "list":
        items = plugins.discover()
        if not items:
            print("还没有插件。可参考 examples/plugins/，或放到 "
                  "$AGENTCUT_HOME/plugins/<id>/")
            return 0
        for item in items:
            state = "ok" if item["valid"] else "invalid"
            print(f"{item['id']:<24} {state:<8} "
                  f"{(item.get('name') or ''):<12} "
                  f"{item.get('version') or ''}")
            for issue in item.get("issues") or []:
                print(f"  ! {issue}")
        return 0

    if not (args.name and args.ir and args.out):
        print("run 需要 --name、--ir、--out", file=sys.stderr)
        return 2
    try:
        result = plugins.run(args.name, args.ir, args.out,
                            timeout=args.timeout)
    except plugins.PluginError as exc:
        print(f"插件失败：{exc}", file=sys.stderr)
        return 4
    changed = "有" if result["changed"] else "无"
    print(f"已写出 {result['out']}（内容{changed}变化）")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .server.app import create_app

    settings = Settings(
        concat_bin=args.concat or DEFAULT_CONCAT,
        home=Path(args.home) if args.home else None,
        location=args.location or DEFAULT_LOCATION,
    )
    app = create_app(settings=settings, web_dir=args.web_dir,
                     token=args.token)
    print(f"AgentCut 服务 http://{args.host}:{args.port}  "
          f"（素材库 {settings.library_home()}）")
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)
    return 0


def _utf8_stdio() -> None:
    """把标准输出/错误切到 UTF-8。

    冻结后的 sidecar（PyInstaller）不认 PYTHONIOENCODING，非中文 Windows
    上 stdout 是 cp1252，打印中文会抛 UnicodeEncodeError 直接崩掉；
    统一改成 UTF-8 + backslashreplace，任何 locale 下都能启动。
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8",
                               errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    parser = argparse.ArgumentParser(prog="agentcut", description="Agent 驱动的剪辑工具")
    parser.add_argument("--concat", help="concat 可执行文件路径")
    parser.add_argument("--home", help="素材库 home 目录（默认工作区下 .agentcut）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="检查 Concat / MCP 连接状态")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("probe", help="探测素材文件")
    p.add_argument("file")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("build", help="按 IR 生成工程与成片")
    p.add_argument("plan")
    p.add_argument("--location", default=DEFAULT_LOCATION)
    p.add_argument("--name")
    p.add_argument("--no-export", action="store_true")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("inspect", help="查看工程时间线")
    p.add_argument("folder")
    p.add_argument("--plan", help="给出 IR 则同时做一致性校验")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("library", help="查看素材库统计")
    p.set_defaults(func=cmd_library)

    p = sub.add_parser("index", help="扫描目录并建立素材索引")
    p.add_argument("dir")
    p.add_argument("--threshold", type=float, default=27.0, help="镜头切分阈值（越小越敏感）")
    p.add_argument("--min-len", type=int, default=15, help="最短镜头帧数")
    p.add_argument("--reindex", action="store_true", help="重新索引已存在的素材")
    p.add_argument("--no-asr", action="store_true", help="跳过语音转写")
    p.add_argument("--no-embed", action="store_true", help="跳过语义嵌入生成")
    p.add_argument("--asr-model", default="base", help="whisper 模型大小：tiny/base/small/medium")
    p.add_argument("--asr-lang", default=None, help="转写语言（如 zh / en，默认自动）")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("search", help="在素材库中检索镜头")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--n", type=int, default=10, help="返回数量")
    p.add_argument("--no-semantic", action="store_true", help="只做关键词匹配，不做语义检索")
    p.add_argument("--mode", default="auto",
                   choices=["auto", "keyword", "text", "visual", "fusion"],
                   help="检索模式：auto 有视觉索引则融合，否则文本+关键词")
    p.add_argument("--shot-size", default="",
                   help="景别过滤，逗号分隔：特写,近景,中景,全景")
    p.add_argument("--media", default="",
                   help="素材过滤，逗号分隔的素材 id（见 cards 命令）")
    p.add_argument("--faces", action="store_true", help="只保留检测到人脸的镜头")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("script", help="解析脚本文本，抽取出句级要素")
    p.add_argument("file", help="脚本文本文件（UTF-8）")
    p.add_argument("--out", help="把 script_units.json 写到该路径")
    p.set_defaults(func=cmd_script)

    p = sub.add_parser("query", help="把语义单元转成结构化检索意图")
    p.add_argument("units", help="script_units.json")
    p.add_argument("--out", help="把 query_plan.json 写到该路径")
    p.add_argument("--max-candidates", type=int, default=8,
                   help="每个单元召回候选数（默认 8）")
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("cards", help="计算/查看镜头可用性元数据")
    p.add_argument("--refresh", action="store_true", help="强制重算全部关键帧")
    p.set_defaults(func=cmd_cards)

    p = sub.add_parser("visual", help="为镜头建立 SigLIP2 视觉向量")
    p.add_argument("--force", action="store_true", help="重算已有向量")
    p.add_argument("--media-id", type=int, help="只处理某个素材")
    p.set_defaults(func=cmd_visual)

    p = sub.add_parser("embed", help="补齐缺失的 BGE 文本向量")
    p.set_defaults(func=cmd_embed)

    p = sub.add_parser("eval", help="评测：检索 / 拆解 / 模仿 / 全自动 / 质量门")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("rank", help="按约束重排检索候选")
    p.add_argument("plan", help="query_plan.json")
    p.add_argument("--n", type=int, default=8, help="每单元召回数")
    p.add_argument("--top", type=int, default=3, help="每单元展示候选数")
    p.add_argument("--weights", help="权重 JSON（缺字段会报错）")
    p.add_argument("--no-semantic", action="store_true", help="只用关键词召回")
    p.add_argument("--json", help="把完整打分明细写到该路径")
    p.set_defaults(func=cmd_rank)

    p = sub.add_parser("lock", help="锁定/解锁片段，自动流程不再覆盖")
    p.add_argument("plan", help="IR JSON")
    p.add_argument("units", help="单元号，逗号分隔")
    p.add_argument("--unlock", action="store_true", help="解锁而不是锁定")
    p.add_argument("--out", help="写出到新文件（默认原地修改）")
    p.set_defaults(func=cmd_lock)

    p = sub.add_parser("regen", help="按单元局部重生成，其他区间时间码不变")
    p.add_argument("base", help="现有 IR JSON")
    p.add_argument("--query", required=True, help="query_plan.json")
    p.add_argument("--unit", required=True, help="单元号，逗号分隔")
    p.add_argument("--out", required=True, help="输出 IR 路径")
    p.add_argument("--report", help="重生成报告路径")
    p.add_argument("--force", action="store_true", help="允许覆盖锁定片段")
    p.add_argument("--no-semantic", action="store_true", help="只用关键词召回")
    p.add_argument("--weights", help="权重 JSON")
    p.add_argument("--n", type=int, default=12, help="召回数")
    p.set_defaults(func=cmd_regen)

    p = sub.add_parser("diff", help="比较两份 IR，解释改了哪些片段")
    p.add_argument("a", help="旧 IR")
    p.add_argument("b", help="新 IR")
    p.add_argument("--reject", help="拒绝的改动 id，逗号分隔")
    p.add_argument("--json", help="把 diff 报告写到该路径")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("assemble", help="按脚本装配时间线（产出 IR + 装配报告）")
    p.add_argument("plan", help="query_plan.json")
    p.add_argument("--out", required=True, help="输出 IR JSON 路径")
    p.add_argument("--report", help="装配报告路径（默认与 IR 同名 .report.json）")
    p.add_argument("--name", help="工程名")
    p.add_argument("--n", type=int, default=12, help="每单元召回数")
    p.add_argument("--weights", help="权重 JSON")
    p.add_argument("--no-semantic", action="store_true", help="只用关键词召回")
    p.add_argument("--no-captions", action="store_true", help="不生成字幕")
    p.add_argument("--caption-style", default="lecture",
                   choices=["lecture", "vlog"], help="字幕样式预设")
    p.set_defaults(func=cmd_assemble)

    def add_cut_args(p) -> None:
        p.add_argument("media", help="待处理的口播素材文件")
        p.add_argument("--style", default="lecture",
                       choices=["lecture", "vlog"], help="剪辑风格预设")
        p.add_argument("--reindex", action="store_true", help="强制重新转写")
        p.add_argument("--asr-model", default="base", help="whisper 模型大小")
        p.add_argument("--asr-lang", default=None, help="转写语言（如 zh / en）")
        p.add_argument("--min-silence", type=float, default=None,
                       help="停顿判定阈值（秒，默认随 style）")
        p.add_argument("--no-filler", action="store_true", help="不删语气词")
        p.add_argument("--no-repeat", action="store_true", help="不删重复")
        p.add_argument("--keep", default="",
                       help="要保留的 cut id，逗号分隔（误删恢复）")

    p = sub.add_parser("segment", help="按语义停顿重新断句并预览")
    add_cut_args(p)
    p.set_defaults(func=cmd_segment)

    p = sub.add_parser("cutlist", help="输出建议删除区间（带理由与置信度）")
    add_cut_args(p)
    p.add_argument("--json", help="把 cut list 与 IR 写到该 JSON 文件")
    p.set_defaults(func=cmd_cutlist)

    p = sub.add_parser("cut", help="口播粗剪：转写 → cut list → 粗剪 → 字幕 → 导出")
    add_cut_args(p)
    p.add_argument("--location", default=DEFAULT_LOCATION)
    p.add_argument("--name")
    p.add_argument("--no-captions", action="store_true", help="不生成字幕")
    p.add_argument("--no-export", action="store_true", help="只建工程，不导出")
    p.add_argument("--max-remove", type=float, default=0.4,
                   help="删除比例上限（超过则中止，默认 0.4）")
    p.add_argument("--force", action="store_true", help="忽略删除比例上限")
    p.add_argument("--json", help="把 cut list 与 IR 写到该 JSON 文件")
    p.set_defaults(func=cmd_cut)

    p = sub.add_parser("reference", help="拆解参考视频，产出 ReferenceProfile")
    p.add_argument("file", help="本地参考视频文件")
    p.add_argument("--out", help="profile JSON 输出路径（默认 <视频名>.reference.json）")
    p.add_argument("--no-asr", action="store_true", help="跳过转写，只做节奏/视觉")
    p.add_argument("--asr-model", default="base", help="whisper 模型大小")
    p.add_argument("--asr-lang", default=None, help="转写语言（如 zh / en）")
    p.set_defaults(func=cmd_reference)

    p = sub.add_parser("imitate", help="按参考片生成模仿计划与 IR v2 骨架")
    p.add_argument("profile", help="ReferenceProfile JSON")
    p.add_argument("--topic", default="", help="用户主题（一句话）")
    p.add_argument("--duration", type=float, help="目标时长（秒，默认跟参考）")
    p.add_argument("--aspect", help="目标画幅：9:16 / 16:9 / 1:1 / 1080x1920")
    p.add_argument("--fps", type=float, help="目标帧率（默认跟参考）")
    p.add_argument("--out", help="模仿计划 JSON 输出路径")
    p.add_argument("--ir-dir", help="三个方案的 IR v2 输出目录")
    p.add_argument("--library", action="store_true",
                   help="用当前素材库镜头数估算缺口")
    p.add_argument("--no-captions", action="store_true", help="关闭字幕")
    p.add_argument("--map", action="store_true",
                   help="同时把推荐/指定方案映射到本地素材")
    p.add_argument("--variant", help="映射方案：faithful / balanced / fast")
    p.add_argument("--n", type=int, default=8, help="每槽召回数")
    p.add_argument("--weights", help="重排权重 JSON")
    p.add_argument("--no-semantic", action="store_true",
                   help="只用关键词召回")
    p.add_argument("--allow-free-stock", action="store_true",
                   help="允许免费素材兜底（未配置时报告缺口）")
    p.set_defaults(func=cmd_imitate)

    p = sub.add_parser("map", help="把模仿计划的节拍映射到本地素材")
    p.add_argument("plan", help="模仿计划 JSON")
    p.add_argument("--variant", help="方案：faithful / balanced / fast（默认推荐）")
    p.add_argument("--out", help="映射后的 IR 路径")
    p.add_argument("--report", help="映射报告路径")
    p.add_argument("--n", type=int, default=8, help="每槽召回数")
    p.add_argument("--weights", help="重排权重 JSON")
    p.add_argument("--no-semantic", action="store_true", help="只用关键词召回")
    p.add_argument("--allow-free-stock", action="store_true",
                   help="允许免费素材兜底（未配置时报告缺口）")
    p.set_defaults(func=cmd_map)

    p = sub.add_parser("auto", help="零基础一键全自动：拆解 → 计划 → 映射 → 出片 → 自检")
    p.add_argument("reference", help="本地参考视频，或已拆解的 ReferenceProfile JSON")
    p.add_argument("--topic", default="", help="用户主题（一句话）")
    p.add_argument("--material", help="素材目录（会先索引到本地库）")
    p.add_argument("--out", dest="out_dir",
                   help="交付目录（默认 <参考片名>-auto）")
    p.add_argument("--duration", type=float,
                   help="目标时长（默认跟参考，上限 90 秒）")
    p.add_argument("--aspect", help="目标画幅：9:16 / 16:9 / 1:1 / 1080x1920")
    p.add_argument("--fps", type=float, help="目标帧率（默认跟参考）")
    p.add_argument("--variant", help="方案：faithful / balanced / fast（默认推荐）")
    p.add_argument("--n", type=int, default=8, help="每槽召回数")
    p.add_argument("--weights", help="重排权重 JSON")
    p.add_argument("--no-semantic", action="store_true", help="只用关键词召回")
    p.add_argument("--allow-free-stock", action="store_true",
                   help="允许免费素材兜底（未配置时报告缺口）")
    p.add_argument("--no-captions", action="store_true", help="关闭字幕")
    p.add_argument("--music-dir",
                   help="本地音乐目录（扫描顶层 mp3/wav/m4a/flac 等）")
    p.add_argument("--music", dest="music_on", action="store_true",
                   help="强制按有音乐处理")
    p.add_argument("--no-music", dest="music_off", action="store_true",
                   help="强制按无音乐处理")
    p.add_argument("--no-preview", action="store_true", help="不生成样片")
    p.add_argument("--no-export", action="store_true", help="只建工程不导出")
    p.add_argument("--no-asr", action="store_true",
                   help="拆解参考时跳过转写")
    p.add_argument("--asr-model", default="base", help="whisper 模型大小")
    p.add_argument("--asr-lang", default=None, help="转写语言（如 zh / en）")
    p.add_argument("--quality-mode", choices=["off", "warn", "strict"],
                   help="运行时质量门：不达标转人工复核（默认 strict）")
    p.add_argument("--quality-allowlist",
                   help="项目白名单，逗号分隔（命中则跳过质量门）")
    p.add_argument("--max-check-issues", type=int,
                   help="允许的自检问题数（默认 0）")
    p.add_argument("--max-render-issues", type=int,
                   help="允许的渲染校验问题数（默认 0）")
    p.add_argument("--max-violations", type=int,
                   help="允许的违规数（默认 0）")
    p.add_argument("--max-elapsed", type=float,
                   help="首次出片耗时上限（秒，默认只记录）")
    p.set_defaults(func=cmd_auto)

    p = sub.add_parser(
        "project",
        help="项目包：新建/打开/导入/保存/另存/最近/快照/恢复/重链")
    p.add_argument("action", choices=[
        "new", "open", "import", "save", "save-as", "snapshot", "recent",
        "status", "recover", "relink", "close"])
    p.add_argument("package", nargs="?",
                   help="项目包路径（new 时作为父目录；import 时为来源目录）")
    p.add_argument("--parent", help="新建项目的父目录（默认同 package 或 location）")
    p.add_argument("--name", help="项目名")
    p.add_argument("--timeline", help="要保存/新建的 IR v2 JSON")
    p.add_argument("--ui", help="ui.json 路径")
    p.add_argument("--target-dir", help="另存为/恢复的目标目录")
    p.add_argument("--snapshot", action="store_true", help="保存时同时打快照")
    p.add_argument("--map", action="append", default=[], metavar="ID=路径",
                   help="重链映射，可重复")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--fps", type=float, default=30)
    p.add_argument("--limit", type=int, default=project_service.RECENT_LIMIT)
    p.set_defaults(func=cmd_project)

    p = sub.add_parser("plugin", help="插件：列出/执行 IR 后处理钩子")
    p.add_argument("action", choices=["list", "run"])
    p.add_argument("name", nargs="?", help="插件 id（run 时必填）")
    p.add_argument("--ir", help="输入 IR v2 JSON（run 时必填）")
    p.add_argument("--out", help="输出 IR v2 JSON（run 时必填）")
    p.add_argument("--timeout", type=int, default=30)
    p.set_defaults(func=cmd_plugin)

    p = sub.add_parser("serve", help="启动本地 HTTP 服务（API + 静态资源）")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--web-dir", help="前端静态资源目录（默认 <项目>/web）")
    p.add_argument("--token",
                   help="API 一次性 token（桌面壳使用；留空则不校验）")
    p.add_argument("--location", default=DEFAULT_LOCATION,
                   help="工程导出父目录")
    p.add_argument("--log-level", default="info",
                   choices=["critical", "error", "warning", "info", "debug"])
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PlanError as e:
        print(f"IR 不合法：{e}", file=sys.stderr)
        return 2
    except ConcatError as e:
        print(f"Concat 拒绝：{e}", file=sys.stderr)
        return 3
    except FileNotFoundError as e:
        print(f"文件不存在：{e}", file=sys.stderr)
        return 2
    except ReferenceProfileError as e:
        print(f"参考视频不合法：{e}", file=sys.stderr)
        return 2
    except ImitationError as e:
        print(f"模仿计划不合法：{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
