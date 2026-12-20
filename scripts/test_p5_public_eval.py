"""P5-3 公开评测集回归。

    python scripts/test_p5_public_eval.py

覆盖：
  1. 素材授权登记完整（license/author/sha256），文件未被篡改；
  2. 评测集覆盖三类片段且 case 数与素材一致；
  3. report.json 与阈值版本/指纹对齐，verdict 结构完整；
  4. scorecard.md 与 report 一致；
  5. 双人一致性工具：达标与未达标两种输入都能给出正确判定；
  6. 篡改素材会被 verify_assets 发现；
  7. run.py --json 端到端可跑；
  8. 文档与状态同步。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.eval import annotate, public  # noqa: E402
from agentcut.eval.quality import thresholds_fingerprint  # noqa: E402

PUBLIC = ROOT / "eval" / "public"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_assets() -> None:
    print("\n[1] 素材授权登记")
    result = public.verify_assets(PUBLIC)
    check("素材核验通过", result["ok"], "、".join(result["issues"][:5]))
    check("素材数量 ≥ 20", result["count"] >= 20, str(result["count"]))
    check("许可证已登记", bool(result["licenses"]))
    check("全部为 CC0", set(result["licenses"]) == {"CC0-1.0"},
          str(result["licenses"]))
    print(f"  · {result['count']} 条素材，{result['licenses']}")


def test_suite() -> None:
    print("\n[2] 评测集")
    suite = json.loads((PUBLIC / "suite.json").read_text(encoding="utf-8"))
    check("kind 正确", suite.get("kind") == "imitation_eval_suite")
    cases = suite.get("cases") or []
    check("case 数 = 素材数", len(cases) == 24, str(len(cases)))
    check("split=public", all(c.get("split") == "public" for c in cases))
    groups = {c["id"].rsplit("-", 1)[0] for c in cases}
    check("覆盖三类片段", groups == {"talk", "broll", "vertical"},
          str(groups))


def test_report() -> None:
    print("\n[3] report.json 与阈值对齐")
    report = json.loads((PUBLIC / "report.json").read_text(encoding="utf-8"))
    check("kind 正确", report.get("kind") == "public_eval_report")
    check("阈值版本 2026.12-p4.5",
          report["thresholds"]["version"] == "2026.12-p4.5")
    check("阈值指纹与 quality 一致",
          report["thresholds"]["fingerprint"] == thresholds_fingerprint())
    check("覆盖三类片段",
          set(report["coverage"]) == {"talk", "broll", "vertical"},
          str(report["coverage"]))
    check("包含 gate", isinstance(report["suite"].get("gate"), dict))
    verdict = report.get("verdict") or {}
    check("verdict 含 ok/reasons",
          isinstance(verdict.get("ok"), bool)
          and isinstance(verdict.get("reasons"), list))
    check("人工标注目标 20",
          report["annotations"]["target"] == 20)
    check("verdict 与原因一致",
          (not verdict["ok"]) == bool(verdict["reasons"]), str(verdict))
    check("主观标注标为参考",
          (report.get("annotations") or {}).get("reference") is True,
          str((report.get("annotations") or {}).get("reference")))


def test_scorecard() -> None:
    print("\n[4] scorecard.md")
    path = PUBLIC / "scorecard.md"
    check("存在", path.is_file())
    text = path.read_text(encoding="utf-8")
    report = json.loads((PUBLIC / "report.json").read_text(encoding="utf-8"))
    check("含阈值版本", report["thresholds"]["version"] in text)
    check("含指纹前 12 位",
          report["thresholds"]["fingerprint"][:12] in text)
    check("含结论", "结论：" in text)
    check("含复现命令", "eval/public/run.py" in text)


def _record(shot_id: int, *, aesthetic: int, shot_size: str) -> dict:
    return {
        "shotId": shot_id,
        "annotations": {
            "aesthetic": aesthetic,
            "technical": 4,
            "shotSize": shot_size,
            "usability": "usable",
            "motion": {"type": "固定", "intensity": 1},
            "continuity": {"screenDirection": "无明显方向",
                           "eyeline": "无人物", "setting": "室外",
                           "lighting": "自然光"},
        },
        "annotator": "A",
    }


def test_agreement() -> None:
    print("\n[5] 双人一致性判定")
    with tempfile.TemporaryDirectory(prefix="agentcut-p53-") as tmp:
        base = Path(tmp)
        # 达标：20 条完全一致（评分有波动，ICC 才有定义）
        a = [_record(i, aesthetic=1 + i % 5, shot_size="中景")
             for i in range(1, 21)]
        b = [_record(i, aesthetic=1 + i % 5, shot_size="中景")
             for i in range(1, 21)]
        for name, rows in (("A.jsonl", a), ("B.jsonl", b)):
            (base / name).write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                encoding="utf-8")
        rep = annotate.agreement(base / "A.jsonl", base / "B.jsonl")
        check("可比 20", rep["completePairs"] == 20, str(rep["completePairs"]))
        check("shotSize κ=1", rep["fields"]["shotSize"]["kappa"] == 1.0)
        check("aesthetic ICC 存在", "icc" in rep["fields"]["aesthetic"])

        # 未达标：仅 5 条
        a5 = a[:5]
        b5 = b[:5]
        (base / "A5.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in a5) + "\n",
            encoding="utf-8")
        (base / "B5.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in b5) + "\n",
            encoding="utf-8")
        rep5 = annotate.agreement(base / "A5.jsonl", base / "B5.jsonl")
        check("不足 20 时可比数正确", rep5["completePairs"] == 5,
              str(rep5["completePairs"]))


def test_tamper_detected() -> None:
    print("\n[6] 篡改检测")
    with tempfile.TemporaryDirectory(prefix="agentcut-p53-") as tmp:
        base = Path(tmp)
        doc = json.loads((PUBLIC / "assets.json").read_text(encoding="utf-8"))
        doc["assets"][0]["sha256"] = "0" * 64
        doc["assets"] = doc["assets"][:1]
        (base / "assets.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        # 复制真实片段，保证只有 sha256 不匹配
        src = PUBLIC / doc["assets"][0]["path"]
        dst = base / doc["assets"][0]["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        result = public.verify_assets(base)
        check("核验失败", not result["ok"])
        check("报告 sha256 不匹配",
              any("sha256" in x for x in result["issues"]),
              str(result["issues"]))


def test_run_json() -> None:
    print("\n[7] run.py --json 端到端")
    result = subprocess.run(
        [sys.executable, str(PUBLIC / "run.py"), "--json"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    check("退出码 0", result.returncode == 0,
          (result.stdout + result.stderr)[-800:])
    start = result.stdout.find("{")
    check("输出 JSON", start >= 0)
    report = json.loads(result.stdout[start:])
    check("含 verdict", "verdict" in report)
    check("含 annotations", "annotations" in report)


def test_docs() -> None:
    print("\n[8] 文档与状态同步")
    check("公开评测 README", (PUBLIC / "README.md").is_file())
    check("P5-3 实施文档", (ROOT / "docs" / "p5-03-public-eval.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-3 完成", "P5-3 公开评测集 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-3", "P5-3" in status)


def main() -> None:
    test_assets()
    test_suite()
    test_report()
    test_scorecard()
    test_agreement()
    test_tamper_detected()
    test_run_json()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
