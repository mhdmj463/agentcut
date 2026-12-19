"""IR v2 回归测试：v1 兼容、迁移纯函数、v2 校验、golden 工程。

    python scripts/test_ir_v2.py

不依赖 Concat 与模型，只测 IR 本身。
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.ir import Plan, PlanError  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402
from agentcut.migrate import migrate_doc  # noqa: E402

GOLDEN = ROOT / "eval" / "golden"
DEMO = ROOT / "examples" / "demo.json"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def base_doc() -> dict:
    return {
        "irVersion": "2.0",
        "project": {"name": "t", "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m", "path": "m.mp4", "duration": 100.0}],
        "tracks": [{"id": "t_v", "kind": "video"}],
        "clips": [{
            "id": "c_001", "media": "m", "track": "t_v",
            "srcIn": 0.0, "srcOut": 4.0, "tlIn": 0.0,
        }],
        "titles": [],
        "captions": [],
    }


def expect_error(label: str, mutate, needle: str = "") -> None:
    doc = base_doc()
    mutate(doc)
    try:
        V2Plan.from_dict(doc).validate()
    except PlanError as exc:
        check(label, needle in str(exc) if needle else True, str(exc))
        return
    check(label, False, "没有抛错")


def _make_v1_empty(doc: dict) -> None:
    doc["irVersion"] = "1.0"
    doc["tracks"] = []
    doc["clips"] = []


def test_v1_compat() -> None:
    print("\n[1] v1 兼容")
    v1 = Plan.load(DEMO)
    check("v1 Plan 仍可加载", len(v1.clips) == 3 and len(v1.media) == 1)
    raw = json.loads(DEMO.read_text(encoding="utf-8"))
    v2 = V2Plan.from_dict(raw)
    check("缺 irVersion 按 1.0 处理", v2.major == 1)
    check("needs_migration 为真", v2.needs_migration())
    check("v1 空工程仍被拒绝", _rejects_empty("1.0"))


def _rejects_empty(version: str) -> bool:
    doc = base_doc()
    doc["irVersion"] = version
    doc["media"], doc["tracks"], doc["clips"] = [], [], []
    try:
        V2Plan.from_dict(doc).validate()
    except PlanError:
        return True
    return False


def test_migration() -> None:
    print("\n[2] v1 → v2 迁移")
    raw = json.loads(DEMO.read_text(encoding="utf-8"))
    before = copy.deepcopy(raw)
    migrated = migrate_doc(raw)

    check("入参未被修改", raw == before)
    check("irVersion 升为 2.0", migrated["irVersion"] == "2.0")
    check("project 补默认值",
          migrated["project"]["colorSpace"] == "sdr"
          and migrated["project"]["audioSampleRate"] == 48000)
    check("track 按顺序补 order",
          [t["order"] for t in migrated["tracks"]] == [0])
    check("clip 生成稳定 id",
          [c["id"] for c in migrated["clips"]] == ["c_1", "c_2", "c_3"])
    check("title/caption 生成 id",
          migrated["titles"][0]["id"] == "ttl_1"
          and migrated["captions"][0]["id"] == "cap_1")
    first = migrated["clips"][0]
    check("单位 transform",
          first["transform"]["scale"] == 1.0
          and first["transform"]["offsetX"] == 0.0)
    check("关键帧/特效默认空",
          first["keyframes"] == {} and first["effects"] == []
          and first["masks"] == [] and first["speedCurve"] == [])
    check("迁移后校验通过", _loads_ok(migrated))

    again = migrate_doc(migrated)
    check("迁移幂等", again == migrated)

    # 语义等价：素材、入出点、时间码、变速、字幕文本
    v1 = Plan.load(DEMO)
    v2 = V2Plan.from_dict(migrated)
    same = all(
        (a.media, a.src_in, a.src_out, a.tl_in, a.speed)
        == (b.media, b.src_in, b.src_out, b.tl_in, b.speed)
        for a, b in zip(v1.clips, v2.clips)
    )
    check("片段语义等价", same and len(v1.clips) == len(v2.clips))
    check("字幕语义等价",
          [(c.text, c.tl_in, c.tl_out) for c in v1.captions]
          == [(c.text, c.tl_in, c.tl_out) for c in v2.captions])
    check("origin / captionStyle 保留",
          v2.clips[0].origin == v1.clips[0].origin
          and v2.caption_style == v1.caption_style)


def _loads_ok(doc: dict) -> bool:
    V2Plan.from_dict(doc).validate()
    return True


def test_golden() -> None:
    print("\n[3] Golden 工程")
    paths = sorted(GOLDEN.glob("*/plan.json"))
    check("golden 工程数量 >= 10", len(paths) >= 10, str([p.parent.name for p in paths]))
    for path in paths:
        plan = V2Plan.load(path)
        check(f"{path.parent.name} 可加载", plan.major == 2)

    v1_path = GOLDEN / "vertical-talk" / "plan.v1.json"
    v2_path = GOLDEN / "vertical-talk" / "plan.json"
    migrated = migrate_doc(json.loads(v1_path.read_text(encoding="utf-8")))
    actual = V2Plan.from_dict(migrated).to_dict()
    expected = V2Plan.load(v2_path).to_dict()
    check("vertical-talk 迁移结果与 golden 一致", actual == expected)


def test_validation() -> None:
    print("\n[4] v2 校验")

    expect_error("未知主版本被拒绝",
                 lambda d: d.update({"irVersion": "3.0"}), "不可识别")
    expect_error("media 引用必须存在",
                 lambda d: d["clips"][0].update({"media": "nope"}), "media")
    expect_error("track 引用必须存在",
                 lambda d: d["clips"][0].update({"track": "nope"}), "track")
    expect_error("clip id 不能重复",
                 lambda d: d["clips"].append(copy.deepcopy(d["clips"][0])),
                 "重复")
    expect_error("speed 越界",
                 lambda d: d["clips"][0].update({"speed": 0.01}), "speed")
    expect_error("轨道音量不能为负",
                 lambda d: d["tracks"][0].update({"volume": -0.1}), "volume")
    expect_error("colorSpace 必须是 sdr/hlg/pq",
                 lambda d: d["project"].update({"colorSpace": "rec709"}),
                 "colorSpace")
    expect_error("冻结帧 at 必须落在片段内",
                 lambda d: d["clips"][0].update(
                     {"freezeFrames": [{"at": 5.0, "duration": 1.0}]}),
                 "片段区间")
    expect_error("冻结帧时长必须为正",
                 lambda d: d["clips"][0].update(
                     {"freezeFrames": [{"at": 2.0, "duration": 0}]}),
                 "duration")
    expect_error("冻结帧 at 必须递增",
                 lambda d: d["clips"][0].update(
                     {"freezeFrames": [
                         {"at": 2.0, "duration": 1.0},
                         {"at": 1.0, "duration": 1.0}]}),
                 "递增")

    def _freeze_overlap(doc: dict) -> None:
        doc["clips"][0]["freezeFrames"] = [{"at": 2.0, "duration": 1.0}]
        doc["clips"].append({
            "id": "c_002", "media": "m", "track": "t_v",
            "srcIn": 0.0, "srcOut": 2.0, "tlIn": 4.0,
        })

    expect_error("冻结帧后片段不能重叠", _freeze_overlap, "重叠")
    expect_error("transform.scale 越界",
                 lambda d: d["clips"][0].update({"transform": {"scale": 0.01}}),
                 "scale")
    expect_error("关键帧 at 越界",
                 lambda d: d["clips"][0].update(
                     {"keyframes": {"scale": [{"at": 1.2, "value": 1.0}]}}),
                 "0–1")
    expect_error("关键帧 at 必须单调",
                 lambda d: d["clips"][0].update(
                     {"keyframes": {"scale": [
                         {"at": 0.8, "value": 1.0},
                         {"at": 0.2, "value": 1.0}]}}),
                 "单调")
    expect_error("转场超过片段时长",
                 lambda d: d["clips"][0].update(
                     {"transitionOut": {"type": "crossfade", "duration": 5}}),
                 "超过")
    expect_error("字幕词越界",
                 lambda d: d.update({"captions": [{
                     "id": "cap_001", "text": "x", "tlIn": 0.0, "tlOut": 2.0,
                     "words": [{"text": "x", "tlIn": 0.0, "tlOut": 3.0}],
                 }]}), "字幕区间")
    expect_error("标题时间必须递增",
                 lambda d: d.update({"titles": [{
                     "id": "ttl_001", "text": "x", "tlIn": 2.0, "tlOut": 1.0,
                 }]}), "tlOut")
    expect_error("override 目标必须存在",
                 lambda d: d.update({"overrides": [{
                     "target": "clip:nope", "field": "srcIn",
                     "value": 1.0, "source": "human",
                 }]}), "不存在")
    expect_error("override 字段必须存在",
                 lambda d: d.update({"overrides": [{
                     "target": "clip:c_001", "field": "nope",
                     "value": 1.0, "source": "human",
                 }]}), "字段")
    expect_error("override source 受约束",
                 lambda d: d.update({"overrides": [{
                     "target": "clip:c_001", "field": "srcIn",
                     "value": 1.0, "source": "robot",
                 }]}), "source")

    freeze = base_doc()
    freeze["clips"][0]["freezeFrames"] = [{"at": 2.0, "duration": 1.0}]
    plan = V2Plan.from_dict(freeze)
    plan.validate()
    check("冻结帧可加载并序列化",
          plan.to_dict()["clips"][0]["freezeFrames"]
          == [{"at": 2.0, "duration": 1.0}])
    check("工程时长包含冻结帧", abs(plan.duration - 5.0) < 1e-6,
          str(plan.duration))

    empty = base_doc()
    empty["media"], empty["tracks"], empty["clips"] = [], [], []
    check("v2 允许最小空工程", _loads_ok(empty))

    no_id = base_doc()
    no_id["clips"] = [
        {"media": "m", "track": "t_v", "srcIn": 0, "srcOut": 2, "tlIn": 0},
        {"media": "m", "track": "t_v", "srcIn": 2, "srcOut": 4, "tlIn": 2},
    ]
    plan = V2Plan.from_dict(no_id)
    check("缺 id 自动生成", [c.id for c in plan.clips] == ["c_1", "c_2"])

    expect_error("v1 空工程仍被拒绝", _make_v1_empty, "tracks")


def test_schema() -> None:
    print("\n[5] JSON Schema")
    path = ROOT / "schema" / "timeline.v2.schema.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    check("schema 可解析", doc.get("$defs", {}).get("clip") is not None)
    check("required 含 irVersion", "irVersion" in doc.get("required", []))


def main() -> None:
    test_v1_compat()
    test_migration()
    test_golden()
    test_validation()
    test_schema()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
