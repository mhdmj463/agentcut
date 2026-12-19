"""E4 回归测试：脚本解析 → 检索意图 → 约束重排 → 时间线装配。

运行：python scripts/test_e4.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentcut import assemble, query, rank, script  # noqa: E402
from agentcut.library.search import ShotHit  # noqa: E402


def check(name, cond):
    print(f"  {'✓' if cond else '✗'} {name}")
    if not cond:
        raise SystemExit(f"FAIL: {name}")


ROOT = Path(__file__).resolve().parents[1]

print("[1] 拆句")
units = script.split_units("第一句。第二句！\n\n第三段没有标点")
check("按标点拆句", len(units) == 3)
check("段落号正确", [p for p, _ in units] == [0, 0, 1])
long_sent = "这是一句很长的话，" * 8
check("超长句被切分", len(script.split_units(long_sent, max_chars=60)) > 1)

print("[2] 要素抽取")
u = script.parse_unit(1, 0, "林则徐在虎门海滩当众销毁鸦片")
check("主体", u.subject == "林则徐")
check("地点", u.place == "虎门海滩")
check("动作以动词开头", u.action.startswith("销毁"))
check("场景由地点推出", u.scene == "海边")
check("关键词含主体与场景", "林则徐" in u.keywords and "海边" in u.keywords)

u = script.parse_unit(2, 0, "1839年的夏天，广州城外闷热而潮湿")
check("时间优先取更具体的年份", u.time == "1839年")
check("无动词时不编造主体", u.subject == "" and u.action == "")

u = script.parse_unit(3, 0, "他缓缓抬起头，眼神里没有一丝犹豫")
check("代词作主体", u.subject == "他")
check("首分句动作", u.action == "抬起头")

u = script.parse_unit(4, 0, "林则徐转身走向城墙，脚步沉稳")
check("地点不被动词污染", u.place == "城墙")
check("主体不受地点影响", u.subject == "林则徐")

u = script.parse_unit(5, 0, "城墙上，百姓们默默等待，没有人说话")
check("跳过无动词分句找主体", u.subject == "百姓们")

u = script.parse_unit(6, 0, "第二天清晨，虎门海滩上人群聚集")
check("时间取最长匹配", u.time == "第二天清晨")
check("地点不带时间前缀", u.place == "虎门海滩")

u = script.parse_unit(7, 0, "夜幕降临")
check("抽不到就留空", u.subject == "" and u.action == "" and u.place == "")

u = script.parse_unit(8, 0, "我之前跟风买的网红带餐，花了几千块，根本坚持不起来")
check("第一人称不当画面主体", u.subject == "")
check("单字弱动词不当动作", u.action == "")

u = script.parse_unit(9, 0, "我们要的是轻松的状态感")
check("句首「我们」被过滤", u.subject == "")

u = script.parse_unit(10, 0, "大家有没有发现一个问题")
check("虚动词不抢实义动词", u.action.startswith("发现"))

print("[3] 输出结构")
doc = script.parse_text("你好。世界。", source="test.txt")
check("camelCase 字段", {"visualQuery", "keywords", "evidence"} <= set(doc["units"][0]))
check("统计缺口", doc["stats"]["units"] == 2 and "missing" in doc["stats"])

print("[4] 示例脚本")
demo = ROOT / "examples" / "script" / "demo_script.txt"
if demo.exists():
    doc = script.parse_file(demo)
    check("20 个单元", len(doc["units"]) == 20)
    check("主体抽取率 ≥ 85%",
          doc["stats"]["missing"]["subject"] <= 3)
    check("动作抽取率 ≥ 90%",
          doc["stats"]["missing"]["action"] <= 2)
else:
    print("  · 跳过（无示例脚本）")

print("[5] 检索意图")
doc = {
    "project": {"width": 1920, "height": 1080, "fps": 30},
    "units": [
        {"id": 1, "text": "他缓缓抬起头，眼神里没有一丝犹豫", "subject": "他",
         "action": "抬起头", "scene": "", "place": "", "time": "",
         "emotion": "", "keywords": ["他", "抬起头"], "visualQuery": "他抬起头"},
        {"id": 2, "text": "海浪翻涌，白色的烟尘升上天空", "subject": "海浪",
         "action": "翻涌", "scene": "海边", "place": "", "time": "",
         "emotion": "", "keywords": ["海浪", "海边", "翻涌"], "visualQuery": ""},
    ],
}
qp = query.build(doc)
q1, q2 = qp["units"]
check("画幅由项目推导", qp["project"]["aspect"] == "16:9")
check("细节动作 → 近景", q1["shotSize"] == "近景")
check("环境线索 → 全景", q2["shotSize"] == "全景")
check("时长为期望值且有限", 1.5 <= q1["duration"] <= 6.0)
check("检索意图可解释", all(u["reason"] for u in qp["units"]))
check("语义查询含动作", "抬起头" in q1["semanticQuery"])

doc["units"][0]["keywords"] = ["自定义词"]
check("人工改词后重跑生效",
      query.build(doc)["units"][0]["keywords"] == ["自定义词"])

inherit = {
    "project": {"width": 1920, "height": 1080, "fps": 30},
    "units": [
        {"id": 1, "text": "王阳明被贬到龙场", "subject": "王阳明",
         "action": "被贬", "scene": "", "place": "", "time": "",
         "emotion": "", "keywords": ["王阳明", "被贬"], "visualQuery": ""},
        {"id": 2, "text": "他躺在石棺中", "subject": "他", "action": "躺在石棺中",
         "scene": "", "place": "", "time": "", "emotion": "",
         "keywords": ["他", "躺在石棺中"], "visualQuery": ""},
    ],
}
iq = query.build(inherit)["units"][1]
check("代词主体承接上文实体", iq["subjectResolved"] == "王阳明"
      and "王阳明" in iq["semanticQuery"]
      and "王阳明" in iq["keywords"])

first_person = {
    "project": {"width": 1920, "height": 1080, "fps": 30},
    "units": [
        {"id": 1, "text": "王阳明被贬到龙场", "subject": "王阳明",
         "action": "被贬", "scene": "", "place": "", "time": "",
         "emotion": "", "keywords": ["王阳明"], "visualQuery": ""},
        {"id": 2, "text": "我在龙场悟道", "subject": "我", "action": "悟道",
         "scene": "", "place": "", "time": "", "emotion": "",
         "keywords": [], "visualQuery": ""},
    ],
}
fq = query.build(first_person)["units"][1]
check("第一人称不承接上文", fq["subjectResolved"] == ""
      and "王阳明" not in fq["keywords"])

if demo.exists():
    qp = query.build(script.parse_file(demo))
    check("每个单元都有检索词",
          all(u["keywords"] and u["keywords"] != [""] for u in qp["units"]))
    check("景别取值合法",
          all(u["shotSize"] in query.SHOT_SIZES for u in qp["units"]))
    check("时长在 1.5–6s 之间",
          all(1.5 <= u["duration"] <= 6.0 for u in qp["units"]))

print("[6] 约束打分")
check("镜头足够长 → 满分", rank.duration_fit(8, 4) == 1.0)
check("镜头过短 → 低分", rank.duration_fit(1, 6) < 0.3)
check("景别一致 → 满分", rank.shot_size_fit("全景", "全景") == 1.0)
check("景别相邻 → 打折", rank.shot_size_fit("全景", "中景") == 0.6)
check("画幅一致 → 满分", rank.aspect_fit(1920, 1080, 1920, 1080) == 1.0)
check("横屏不同比例 → 打折",
      rank.aspect_fit(1920, 1080, 2304, 1440) == 0.6)
check("禁用授权 → 硬过滤", rank.license_score("forbidden") is None)


def _hit(i, score, dur):
    return ShotHit(media_id=i, shot_id=i, path=f"m{i}.mp4", basename=f"m{i}.mp4",
                   t_in=0.0, t_out=dur, duration=dur, keyframe=None,
                   transcript="", score=score)


cands = [_hit(1, 0.95, 0.8), _hit(2, 0.80, 12.0), _hit(3, 0.70, 6.0)]
metas = {
    1: {"shot_size": "特写", "quality": 0.9, "width": 1920, "height": 1080,
        "license": "owned"},
    2: {"shot_size": "全景", "quality": 0.9, "width": 1920, "height": 1080,
        "license": "owned"},
    3: {"shot_size": "全景", "quality": 0.9, "width": 1920, "height": 1080,
        "license": "forbidden"},
}
q = {"shotSize": "全景", "duration": 5.0}
ranked = rank.rank_candidates(cands, q, metas,
                              {"width": 1920, "height": 1080}, top=3)
check("重排把约束更好的候选提到第一",
      ranked[0].hit.shot_id == 2)
check("纯语义第一（短特写）被降权",
      next(r for r in ranked if r.hit.shot_id == 1).total < ranked[0].total)
check("禁用授权候选被剔除",
      all(r.hit.shot_id != 3 for r in ranked))
check("每项分数可见", set(ranked[0].parts) == set(rank.DEFAULT_WEIGHTS))

penalized = rank.rank_candidates(cands[:1], q, metas,
                                 {"width": 1920, "height": 1080},
                                 used_shots={1}, top=1)
check("重复镜头多样性归零", penalized[0].parts["diversity"] == 0.0)

if demo.exists():
    from agentcut.library import cards, db
    home = db.home()
    cards.ensure(home)
    conn = db.connect(home)
    try:
        n_null = conn.execute(
            "SELECT COUNT(*) n FROM shots WHERE keyframe_path IS NOT NULL "
            "AND shot_size IS NULL").fetchone()["n"]
    finally:
        conn.close()
    check("镜头元数据已补齐", n_null == 0)

print("[7] 时间窗与装配")
check("空占用时居中截取",
      abs(assemble._pick_window(0, 10, 4, []) - 3.0) < 1e-6)
w = assemble._pick_window(0, 12, 4, [(4, 8)])
check("避开已用时间窗", w is not None and (w + 4 <= 4 or w >= 8))
check("没有空窗时返回 None", assemble._pick_window(0, 10, 4, [(3, 7)]) is None)
check("镜头不够长返回 None", assemble._pick_window(0, 2, 4, []) is None)

seed = query.build(script.parse_file(demo))
plan, report = assemble.assemble(seed, name="e4-test", no_semantic=True)
from agentcut.ir import Plan  # noqa: E402
p = Plan.from_dict(plan)
p.validate()
check("装配出的 IR 合法", len(p.clips) == len(seed["units"]))
check("时间线首尾相接",
      all(abs(b.tl_in - a.tl_out) < 1e-6
          for a, b in zip(p.clips, p.clips[1:])))
check("无连续同景别跳切",
      not [w for w in report["warnings"] if w["kind"] == "jump_cut"])
check("缺口有显式降级说明",
      all(u["degraded"] for u in report["units"]
          if u["degraded"]) and
      report["stats"]["matched"] + report["stats"]["degraded"]
      == report["stats"]["units"])
check("片段带 origin 供 diff 解释",
      all(c.origin and c.origin.get("unit") for c in p.clips))

print("[8] diff 与改动说明")
import copy  # noqa: E402

from agentcut import diff  # noqa: E402

b = copy.deepcopy(plan)
other_media = next(m["id"] for m in b["media"]
                   if m["id"] != b["clips"][0]["media"])
b["clips"][0]["media"] = other_media
b["clips"][1]["srcIn"] = round(b["clips"][1]["srcIn"] + 0.5, 3)
removed = b["clips"][2]["origin"]["unit"]
del b["clips"][2]
b["clips"][3]["tlIn"] = round(b["clips"][3]["tlIn"] + 1.0, 3)

rep = diff.compute(plan, b)
kinds = {c["kind"] for c in rep["changes"]}
check("识别换素材", "replace" in kinds)
check("识别调入出点", "trim" in kinds)
check("识别移除单元", "remove" in kinds)
check("纯时间码顺延不计内容改动", rep["shifted"] == 1)
check("每条改动都有说明", all(c["reason"] for c in rep["changes"]))
check("依据台词非空",
      all(c["text"] and c["text"] != "（未记录台词来源）"
          for c in rep["changes"] if c["unitId"] is not None))
check("默认全部接受",
      all(c["decision"] == "accept" for c in rep["changes"]))
diff.apply_decisions(rep, {1})
check("可拒绝指定改动",
      next(c for c in rep["changes"] if c["id"] == 1)["decision"] == "reject")
check("相同 IR 无改动", diff.compute(plan, plan)["changes"] == [])
check("移除的是第三单元", removed == 3)

print("[9] 锁定与局部重生成")
from agentcut import lock, regen  # noqa: E402

locked = copy.deepcopy(plan)
changed = lock.set_locked(locked, {3})
check("锁定标记写入", changed == [3] and lock.locked_units(locked) == [3])
idx = lock.find_clip(locked, 3)
locked_clip = copy.deepcopy(locked["clips"][idx])
conflicts = 0
for _ in range(3):
    try:
        regen.regen(locked, seed, 3, no_semantic=True)
    except regen.LockedConflict:
        conflicts += 1
check("锁定片段三次自动调整均被拒绝", conflicts == 3)
check("锁定片段内容未变", locked["clips"][idx] == locked_clip)

unit5_idx = lock.find_clip(locked, 5)
slot = (locked["clips"][unit5_idx]["srcOut"]
        - locked["clips"][unit5_idx]["srcIn"]) / \
       locked["clips"][unit5_idx].get("speed", 1)
before = {i: (c["tlIn"], c["srcIn"], c["srcOut"], c.get("speed", 1))
          for i, c in enumerate(locked["clips"])}
newdoc, rep = regen.regen(locked, seed, 5, no_semantic=True)
check("重生成保持槽位时长", abs(rep["slot"]["duration"] - slot) < 0.02)
new_clip = newdoc["clips"][unit5_idx]
new_dur = (new_clip["srcOut"] - new_clip["srcIn"]) / new_clip.get("speed", 1)
check("新片段精确填满槽位", abs(new_dur - slot) < 0.02)
check("其他区间时间码不变",
      all(newdoc["clips"][i]["tlIn"] == before[i][0]
          and newdoc["clips"][i]["srcIn"] == before[i][1]
          and newdoc["clips"][i]["srcOut"] == before[i][2]
          for i in before if i != unit5_idx))
check("目标片段时间码不动",
      newdoc["clips"][unit5_idx]["tlIn"] == before[unit5_idx][0])
p2 = Plan.from_dict(newdoc)
p2.validate()
check("重生成后 IR 合法", len(p2.clips) == len(plan["clips"]))
forced, rep3 = regen.regen(locked, seed, 3, no_semantic=True, force=True)
check("--force 可覆盖锁定", not forced["clips"][idx].get("locked"))
check("报告声明时间码未变", rep["timecodesUnchanged"] and
      rep3["unit"] == 3)

print("[10] 单源复用：只有一个镜头也能继续装配")
single_hit = ShotHit(media_id=901, shot_id=901, path="single.mp4",
                     basename="single.mp4", t_in=0.0, t_out=30.0,
                     duration=30.0, keyframe=None, transcript="", score=0.9)
single_meta = {"shot_size": "近景", "quality": 0.8, "width": 720,
               "height": 1280, "license": "owned"}
_orig = (assemble._all_shots, assemble.cards.ensure,
         assemble.cards.cards_for, rank.rank_unit)
try:
    assemble._all_shots = lambda home_dir, limit=500: [single_hit]
    assemble.cards.ensure = lambda home_dir=None, log=None: None
    assemble.cards.cards_for = lambda ids, home_dir=None: {901: single_meta}
    rank.rank_unit = lambda q, **kw: [
        rank.RankedShot(single_hit, 0.9, {"diversity": 1.0}, single_meta)]
    single_doc = {
        "project": {"width": 720, "height": 1280, "fps": 30},
        "units": [
            {"unitId": 1, "text": "a", "duration": 6.0,
             "keywords": ["a"], "semanticQuery": "a"},
            {"unitId": 2, "text": "b", "duration": 6.0,
             "keywords": ["b"], "semanticQuery": "b"},
        ],
    }
    single_plan, single_rep = assemble.assemble(single_doc, name="single-src")
finally:
    (assemble._all_shots, assemble.cards.ensure,
     assemble.cards.cards_for, rank.rank_unit) = _orig
check("单源素材用同一镜头不同时间窗",
      len(single_plan["clips"]) == 2
      and single_plan["clips"][0]["srcIn"] != single_plan["clips"][1]["srcIn"])
check("单源复用计入 reused", single_rep["stats"]["reused"] == 1)
check("单源装配无缺口降级", single_rep["stats"]["degraded"] == 0)

print("\nE4 回归测试通过")
