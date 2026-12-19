"""E13-4 素材映射与缺口处理回归测试。

    python scripts/test_imitation_map.py

覆盖：槽位切分、检索命中、候选时长适配、相邻复用、免费素材钩子、
文字卡兜底、IR v2 补全、映射报告、服务层与 CLI。
默认用注入的假检索器，不依赖模型；最后一个 CLI 冒烟测试在素材库存在时运行。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut import rank  # noqa: E402
from agentcut.cli import main as cli_main  # noqa: E402
from agentcut.imitation import (  # noqa: E402
    ImitationError, build_imitation, map_variant,
)
from agentcut.imitation.mapping import MIN_FILL_SPEED  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402
from agentcut.library import search  # noqa: E402
from agentcut.services import imitation as imitation_service  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402
from scripts.test_imitation import load_profile  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


class FakeRetriever:
    """按 unitId 返回唯一镜头；fail 里的 unitId 返回空候选。"""

    def __init__(self, fail=(), duration: float = 6.0):
        self.fail = set(fail)
        self.duration = duration
        self.calls: list[str] = []
        self._next = 0

    def __call__(self, q, project, used_shots, used_media, top):
        self.calls.append(q["unitId"])
        if "*" in self.fail or q["unitId"] in self.fail:
            return []
        self._next += 1
        sid = self._next
        hit = search.ShotHit(
            media_id=1000 + sid, shot_id=sid,
            path=f"D:/lib/clip{sid}.mp4", basename=f"clip{sid}.mp4",
            t_in=0.0, t_out=self.duration, duration=self.duration,
            keyframe=None, transcript="", score=0.9,
            scores={"text": 0.9, "visual": 0.8},
        )
        meta = {
            "shot_size": q["shotSize"], "quality": 0.9,
            "width": project["width"], "height": project["height"],
            "license": "owned",
        }
        return [rank.RankedShot(
            hit, 0.9, {"semantic": 0.9, "visual": 0.8}, meta)]


def make_plan():
    return build_imitation(
        load_profile(), topic="手机摄影", duration=15.0)


def test_full_mapping() -> None:
    print("\n[1] 全部槽位命中")
    plan = make_plan()
    result = map_variant(plan, retriever=FakeRetriever())
    stats = result.report["stats"]
    check("默认选中推荐方案 faithful", result.variant == "faithful",
          result.variant)
    check("槽位数=忠实方案预估镜头数",
          stats["slots"] == plan.variants[0].estimate.shots_needed == 8,
          str(stats))
    check("全部命中", stats["mapped"] == 8, str(stats))
    check("无文字卡", stats["textCards"] == 0, str(stats))
    check("无缺口", stats["gaps"] == 0, str(stats))
    check("覆盖率 100%", stats["sourceCoverage"] == 1.0,
          str(stats["sourceCoverage"]))
    check("IR 校验通过", _valid(result.ir))
    check("clips=8", len(result.ir["clips"]) == 8)
    check("titles=0（已映射不再压大标题）",
          len(result.ir["titles"]) == 0, str(len(result.ir["titles"])))
    check("media 去重后 8 条", len(result.ir["media"]) == 8)
    check("clip 填入 v1 轨",
          all(c["track"] == "v1" for c in result.ir["clips"]))
    check("origin 带节拍与方案",
          all(c["origin"]["unit"] and c["origin"]["imitationVariant"]
              == "faithful" for c in result.ir["clips"]))
    check("时间线首尾贴合", _timeline_ok(result.ir, 15.0),
          str([(c["tlIn"], c["srcIn"], c["srcOut"], c["speed"])
               for c in result.ir["clips"]]))
    check("命中片段速度 1.0",
          all(abs(c["speed"] - 1.0) < 1e-6 for c in result.ir["clips"]))


def test_variant_and_selection() -> None:
    print("\n[2] 方案选择与槽位切分")
    plan = make_plan()
    fast = map_variant(plan, "fast", retriever=FakeRetriever())
    check("指定 fast 生效", fast.variant == "fast", fast.variant)
    check("fast 槽位=5", fast.report["stats"]["slots"] == 5,
          str(fast.report["stats"]))
    check("fast 节拍=3", fast.report["stats"]["beats"] == 3,
          str(fast.report["stats"]))
    try:
        map_variant(plan, "nope", retriever=FakeRetriever())
    except ImitationError as exc:
        check("未知方案被拒绝", "未知方案" in str(exc), str(exc))
    else:
        check("未知方案被拒绝", False, "没有抛错")


def test_neighbor_reuse() -> None:
    print("\n[3] 缺口降级：复用相邻镜头")
    plan = make_plan()
    result = map_variant(plan, retriever=FakeRetriever(fail={"b1-1"}))
    stats = result.report["stats"]
    check("1 个槽位相邻复用", stats["reusedNeighbor"] == 1, str(stats))
    check("其余仍命中", stats["mapped"] == 7, str(stats))
    check("无文字卡", stats["textCards"] == 0, str(stats))
    check("IR 校验通过", _valid(result.ir))
    slots = result.report["beats"][0]["slots"]
    check("首个槽位标记 reuse_neighbor",
          slots[0]["kind"] == "reuse_neighbor", str(slots[0]))
    check("复用理由可读", "复用相邻" in slots[0]["reason"],
          slots[0]["reason"])
    check("时间线仍连续", _timeline_ok(result.ir, 15.0))


def test_text_card_fallback() -> None:
    print("\n[4] 缺口降级：文字卡兜底")
    plan = make_plan()
    result = map_variant(plan, retriever=FakeRetriever(fail={"*"}))
    stats = result.report["stats"]
    check("8 个槽位全部文字卡", stats["textCards"] == 8, str(stats))
    check("无视频片段", stats["videoClips"] == 0, str(stats))
    check("缺口数=槽位数", stats["gaps"] == 8, str(stats))
    check("覆盖率 0", stats["sourceCoverage"] == 0.0,
          str(stats["sourceCoverage"]))
    check("IR 校验通过（空 clips + titles）", _valid(result.ir))
    check("clips 为空", result.ir["clips"] == [])
    check("每拍一张文字卡", len(result.ir["titles"]) == 5,
          str(len(result.ir["titles"])))
    check("文字卡有文本与时间",
          all(t["text"] and t["tlOut"] > t["tlIn"]
              for t in result.ir["titles"]))
    check("缺口类型为 text_card",
          all(g["kind"] == "text_card" for g in result.report["gaps"]))
    check("提示素材库无候选",
          any("没有可用候选" in w for w in result.report["warnings"]))


def test_free_stock() -> None:
    print("\n[5] 免费素材钩子与缺口")
    plan = make_plan()
    resolver_calls = []

    def resolver(query: str, duration: float):
        resolver_calls.append((query, duration))
        return {
            "path": "D:/free/stock.mp4", "srcIn": 0.0, "srcOut": 10.0,
            "shotId": "free-1", "basename": "stock.mp4", "license": "cc",
        }

    result = map_variant(
        plan, retriever=FakeRetriever(fail={"*"}), free_stock=resolver)
    stats = result.report["stats"]
    check("全部槽位有视频", stats["videoClips"] == 8, str(stats))
    check("无文字卡", stats["textCards"] == 0, str(stats))
    check("免费素材 + 相邻复用覆盖全部槽位",
          stats["freeStock"] + stats["reusedNeighbor"] == 8, str(stats))
    check("至少一次免费素材", stats["freeStock"] >= 1, str(stats))
    check("同一路径只建一条 media", len(result.ir["media"]) == 1,
          str(len(result.ir["media"])))
    check("8 个片段", len(result.ir["clips"]) == 8)
    check("IR 校验通过", _valid(result.ir))
    check("origin 记录免费素材 id",
          result.ir["clips"][0]["origin"]["shotId"] == "free-1")
    check("回调收到查询与时长",
          bool(resolver_calls) and resolver_calls[0][1] > 0)

    unavailable = map_variant(
        plan, retriever=FakeRetriever(fail={"*"}), allow_free_stock=True)
    check("免费素材未配置时报告缺口",
          all(g["kind"] == "free_stock_unavailable"
              for g in unavailable.report["gaps"]),
          str([g["kind"] for g in unavailable.report["gaps"]]))
    check("提示免费素材未配置",
          any("免费素材未配置" in w
              for w in unavailable.report["warnings"]))


def test_speed_fit() -> None:
    print("\n[6] 短镜头放慢填槽")
    plan = make_plan()
    # 槽位约 1.125–1.875s，给 0.9s 镜头：1.125 槽位可放慢到 0.8x，1.875 槽位
    # 只有 0.48x，低于 0.5x 下限，应被拒绝。
    result = map_variant(plan, retriever=FakeRetriever(duration=0.9))
    stats = result.report["stats"]
    speeds = [s["speed"] for b in result.report["beats"]
              for s in b["slots"] if s["speed"] is not None]
    check("至少一个短镜头被放慢", any(s < 0.999 for s in speeds),
          str(speeds))
    check("放慢不低于下限",
          all(s >= MIN_FILL_SPEED - 1e-3 for s in speeds), str(speeds))
    check("过短槽位没有硬塞", stats["textCards"] > 0, str(stats))
    check("IR 校验通过", _valid(result.ir))


def test_service() -> None:
    print("\n[7] 服务层 map_plan")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        plan = make_plan()
        plan_path = base / "plan.imitation.json"
        plan_path.write_text(json.dumps(plan.to_dict(), ensure_ascii=False),
                             encoding="utf-8")
        result = imitation_service.map_plan(
            Settings(), plan_path, variant_id="faithful",
            retriever=FakeRetriever(), out=base / "mapped.ir.json",
            report=base / "mapped.report.json", log=lambda _m: None)
        check("写出映射 IR", Path(result["out"]).exists())
        check("写出映射报告", Path(result["reportPath"]).exists())
        check("报告 kind 正确",
              result["report"]["kind"] == "imitation_mapping_report")
        check("报告记录来源计划",
              result["report"]["sourcePlan"] == str(plan_path))
        check("IR 校验通过", _valid(result["ir"]))


def test_schema_and_cli() -> None:
    print("\n[8] CLI map（真实素材库可用时）")
    home = ROOT / ".agentcut"
    if not (home / "library.db").exists():
        print("  - 跳过：素材库不存在")
        return
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        plan = make_plan()
        plan_path = base / "plan.imitation.json"
        plan_path.write_text(json.dumps(plan.to_dict(), ensure_ascii=False),
                             encoding="utf-8")
        mapped = base / "mapped.ir.json"
        report = base / "mapped.report.json"
        code = cli_main([
            "map", str(plan_path), "--variant", "faithful",
            "--no-semantic", "--out", str(mapped), "--report", str(report),
        ])
        check("CLI 返回 0", code == 0, str(code))
        check("写出 IR", mapped.exists())
        check("写出报告", report.exists())
        doc = json.loads(mapped.read_text(encoding="utf-8"))
        check("CLI 产物 IR 校验通过", _valid(doc))
        rep = json.loads(report.read_text(encoding="utf-8"))
        check("CLI 报告含 stats", "stats" in rep)


def _valid(doc: dict) -> bool:
    try:
        V2Plan.from_dict(doc).validate()
        return True
    except Exception:
        return False


def _timeline_ok(doc: dict, expected: float) -> bool:
    clips = sorted(doc.get("clips", []), key=lambda c: c["tlIn"])
    if not clips:
        return False
    if abs(clips[0]["tlIn"]) > 1e-6:
        return False
    for a, b in zip(clips, clips[1:]):
        a_end = a["tlIn"] + (a["srcOut"] - a["srcIn"]) / a["speed"]
        if abs(a_end - b["tlIn"]) > 0.01:
            return False
    last = clips[-1]
    end = last["tlIn"] + (last["srcOut"] - last["srcIn"]) / last["speed"]
    return abs(end - expected) < 0.01


def main() -> None:
    test_full_mapping()
    test_variant_and_selection()
    test_neighbor_reuse()
    test_text_card_fallback()
    test_free_stock()
    test_speed_fit()
    test_service()
    test_schema_and_cli()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
