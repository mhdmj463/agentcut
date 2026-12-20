"""P5-6+ 单人两轮盲标协议回归。

    python scripts/test_p5_annotation.py

覆盖：
  1. 生成两轮空标注文件，两轮互不污染；
  2. 保存时写入 savedAt（用于核对两轮间隔）；
  3. 自一致性报告：一致 → 达标；不一致 → κ 不达标；间隔不足 → 拒绝；
  4. 发布报告自动识别 single 模式并带上 caveat；
  5. 标注页快捷键/盲标提示/跳未完成；
  6. 文档与状态同步。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from agentcut.eval import annotate  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def rec(shot_id: int, *, size="中景", aesthetic=3, technical=3,
        usability="usable", saved_at=None) -> dict:
    return {
        "shotId": shot_id, "projectId": "p", "media": "m.mp4",
        "tIn": 0.0, "tOut": 1.0,
        "annotations": {
            "aesthetic": aesthetic, "technical": technical,
            "shotSize": size, "usability": usability,
            "motion": {"type": "固定", "intensity": 1},
            "continuity": {"setting": "室内"},
        },
        "savedAt": saved_at,
    }


def write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8")


def test_init_and_save() -> None:
    print("\n[1] 生成两轮文件与 savedAt")
    folder = Path(tempfile.mkdtemp(prefix="agentcut-single-"))
    old = annotate.annotations_dir
    annotate.annotations_dir = lambda: folder
    try:
        write(folder / "shots.todo.jsonl", [rec(i) for i in range(30)])
        made = annotate.init_single(limit=20)
        check("生成 s1/s2", set(made) == set(annotate.SINGLE_FILES),
              str(made))
        check("各 20 条", made["shots.s1.jsonl"] == 20
              and made["shots.s2.jsonl"] == 20)
        s1 = folder / "shots.s1.jsonl"
        rows = annotate.load(s1)
        check("第二轮没有抄第一轮的答案",
              all(not (r.get("annotations") or {}) for r in
                  annotate.load(folder / "shots.s2.jsonl")))
        saved = annotate.save(s1, rows[0]["shotId"],
                              {"aesthetic": 4}, annotator="S")
        check("保存写入 savedAt", bool(saved.get("savedAt")), str(saved))
    finally:
        annotate.annotations_dir = old


def _pair(folder: Path, *, gap_hours=25.0, flip=False) -> tuple[Path, Path]:
    s1 = folder / "shots.s1.jsonl"
    s2 = folder / "shots.s2.jsonl"
    rows1, rows2 = [], []
    for i in range(20):
        rows1.append(rec(i, aesthetic=1 + i % 5, technical=1 + (i // 2) % 5,
                         saved_at=f"2026-12-01T09:{i:02d}:00"))
        size = "近景" if (flip and i % 2) else "中景"
        rows2.append(rec(i, size=size, aesthetic=1 + i % 5,
                         technical=1 + (i // 2) % 5,
                         saved_at=f"2026-12-02T10:{i:02d}:00"))
    write(s1, rows1)
    write(s2, rows2)
    return s1, s2


def test_single_agreement() -> None:
    print("\n[2] 自一致性判定")
    folder = Path(tempfile.mkdtemp(prefix="agentcut-single-ok-"))
    s1, s2 = _pair(folder)
    report = annotate.single_agreement(s1, s2)
    check("模式为 single", report["mode"] == "single")
    check("两轮各 20", report["completeS1"] == 20
          and report["completeS2"] == 20)
    check("间隔 ≥24 小时", (report["gapHours"] or 0) >= 24,
          str(report["gapHours"]))
    check("分类 κ 达标", (report["kappaMin"] or 0) >= 0.7,
          str(report["kappaMin"]))
    check("评分 ICC 达标", (report["iccMin"] or 0) >= 0.75,
          str(report["iccMin"]))
    check("整体达标", report["ok"] is True, str(report["issues"]))
    check("带 caveat", "不等同于双人" in report["caveat"], report["caveat"])

    bad = Path(tempfile.mkdtemp(prefix="agentcut-single-bad-"))
    s1b, s2b = _pair(bad, flip=True)
    report_bad = annotate.single_agreement(s1b, s2b)
    check("不一致时 κ 不达标", report_bad["ok"] is False)
    check("给出 κ 原因",
          any("κ" in item for item in report_bad["issues"]),
          str(report_bad["issues"]))

    short = Path(tempfile.mkdtemp(prefix="agentcut-single-short-"))
    s1s = short / "shots.s1.jsonl"
    s2s = short / "shots.s2.jsonl"
    write(s1s, [rec(i, saved_at="2026-12-01T09:00:00") for i in range(20)])
    write(s2s, [rec(i, saved_at="2026-12-01T12:00:00") for i in range(20)])
    report_short = annotate.single_agreement(s1s, s2s)
    check("间隔不足被拒",
          any("间隔" in item for item in report_short["issues"]),
          str(report_short["issues"]))


def test_release_report_mode() -> None:
    print("\n[3] 发布报告识别 single 模式")
    import build_release_eval

    folder = Path(tempfile.mkdtemp(prefix="agentcut-single-report-"))
    _pair(folder)
    info = build_release_eval.annotation_status(folder)
    check("mode=single", info["mode"] == "single", str(info.get("mode")))
    check("caveat 透传", "不等同于双人" in (info.get("caveat") or ""))
    check("targetMet 为真", info["targetMet"] is True, str(info["issues"]))
    check("单人标注标记为参考", info.get("reference") is True, str(info.get("reference")))
    check("单人不计入发布门槛", info.get("gate") is False, str(info.get("gate")))
    check("自一致性字段齐全",
          ((info.get("selfAgreement") or {}).get("gapHours") or 0) >= 24,
          str(info.get("selfAgreement")))


def test_annotation_page() -> None:
    print("\n[4] 标注页优化")
    html = (ROOT / "agentcut" / "eval" / "annotate.html").read_text(
        encoding="utf-8")
    check("含 s1/s2 选项", "shots.s1.jsonl" in html
          and "shots.s2.jsonl" in html)
    check("盲标提示", "第二轮盲标" in html)
    check("快捷键：景别", "SIZE_KEYS" in html and "Q" in html.upper())
    check("快捷键：可用性", "USE_KEYS" in html)
    check("跳未完成", "jumpUnfinished" in html and "跳到未完成" in html)
    check("预计剩余时间", "约剩" in html)


def test_docs_and_ui() -> None:
    print("\n[5] 文档与界面")
    doc = ROOT / "docs" / "annotation-single-annotator.md"
    check("协议文档存在", doc.is_file())
    text = doc.read_text(encoding="utf-8")
    for key in ("24 小时", "盲标", "自一致性", "不等同", "20"):
        check(f"文档含「{key}」", key in text)
    view = (ROOT / "web" / "src" / "views" / "ExportView.tsx").read_text(
        encoding="utf-8")
    check("导出页显示单人两轮", "单人两轮" in view)
    check("导出页显示 caveat", "caveat" in view)
    roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    check("ROADMAP 已改为两轮方案",
          "两轮" in roadmap or "单人" in roadmap)


def test_reset_round() -> None:
    print("\n[6] 重标：清空单轮并备份")
    folder = Path(tempfile.mkdtemp(prefix="agentcut-single-reset-"))
    old = annotate.annotations_dir
    annotate.annotations_dir = lambda: folder
    try:
        s1 = folder / "shots.s1.jsonl"
        s2 = folder / "shots.s2.jsonl"
        write(s1, [rec(i, saved_at="2026-12-01T09:00:00") for i in range(5)])
        write(s2, [rec(i, saved_at="2026-12-02T09:00:00") for i in range(5)])
        before = s1.read_text(encoding="utf-8")
        r = annotate.reset(s2)
        check("清零条数正确", r["records"] == 5, str(r))
        cleared = annotate.load(s2)
        check("标注已清空",
              all(not (x.get("annotations") or {}) for x in cleared))
        check("savedAt 已移除", all(not x.get("savedAt") for x in cleared))
        check("原文件已备份", bool(r["backup"]) and Path(r["backup"]).is_file(),
              r["backup"])
        check("备份保留旧内容",
              annotate.load(Path(r["backup"]))[0]["annotations"]["aesthetic"] == 3,
              str(r["backup"]))
        check("s1 完全不动", s1.read_text(encoding="utf-8") == before)
        r2 = annotate.reset(s2, backup=False)
        check("可关闭备份", r2["backup"] == "", r2["backup"])
    finally:
        annotate.annotations_dir = old


def test_rubric() -> None:
    print("\n[7] 判据锚点")
    doc = (ROOT / "docs" / "annotation-single-annotator.md").read_text(
        encoding="utf-8")
    check("文档有字段判据章节", "## 3. 字段判据（锚点）" in doc)
    check("景别有占比判据", "70%" in doc and "50–70%" in doc)
    check("可用性有相对锚点", "usable 与 unusable" in doc)
    check("技术分是扣分制", "失焦" in doc and "−2" in doc)
    check("审美是本轮相对排序", "封面候选" in doc)
    check("有漂移自检", "漂移自检" in doc)
    check("有 reset 操作说明", "eval reset --file shots.s2.jsonl" in doc)
    html = (ROOT / "agentcut" / "eval" / "annotate.html").read_text(
        encoding="utf-8")
    check("标注页有判据速查", "判据速查" in html)
    check("速查含景别占比", "70%" in html)
    check("速查含技术扣分", "失焦" in html)
    cli = (ROOT / "agentcut" / "eval" / "cli.py").read_text(encoding="utf-8")
    check("CLI 注册 reset", 'add_parser("reset"' in cli)


def main() -> None:
    test_init_and_save()
    test_single_agreement()
    test_release_report_mode()
    test_annotation_page()
    test_docs_and_ui()
    test_reset_round()
    test_rubric()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
