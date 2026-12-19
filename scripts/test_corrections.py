"""同音错字纠正回归测试。

覆盖：高置信替换 / 最长匹配优先 / 上下文限定 / 等长约束 / 时间戳不变 / 用户词典。

运行：python scripts/test_corrections.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentcut.library import corrections  # noqa: E402
from agentcut.library.asr import Word  # noqa: E402


def check(name, cond):
    print(f"  {'✓' if cond else '✗'} {name}")
    if not cond:
        raise SystemExit(f"FAIL: {name}")


print("[1] 基础替换")
fixed, hits = corrections.correct_text("把微生素当必需品，健康消费容易采客")
check("微生素 → 维生素", "维生素" in fixed and "微生素" not in fixed)
check("采客 → 踩坑", "踩坑" in fixed and "采客" not in fixed)
check("命中可解释", ("微生素", "维生素") in hits)

fixed, _ = corrections.correct_text("低盛本的方案和直场回血招")
check("低盛本 → 低成本", "低成本" in fixed)
check("直场 → 职场", "职场" in fixed)

fixed, _ = corrections.correct_text("从熬夜和乌起的彭克雅上进化到现在")
check("彭克雅上 → 朋克养生", "朋克养生" in fixed)

fixed, _ = corrections.correct_text("跟着明显的艾普做十分钟放松")
check("明显的艾普 → 冥想的应用", "冥想的应用" in fixed)

fixed, _ = corrections.correct_text("比几百块的猪绵整滚用多了")
check("猪绵整滚用 → 助眠枕管用", "助眠枕管用" in fixed)

fixed, _ = corrections.correct_text("咖啡技能，提示吸入不慌")
check("含标点的技能 → 既能提神", "既能，提神" in fixed)

# base 模型每次转写会抖动，别名要能覆盖不同错法
fixed, _ = corrections.correct_text("低盛品的方案")
check("低盛品变体 → 低成本", "低成本" in fixed)
fixed, _ = corrections.correct_text("从熬夜和午起的彭克亚上进化")
check("彭克亚上变体 → 朋克养生", "朋克养生" in fixed)
fixed, _ = corrections.correct_text("年轻人都在用的直肠回血招")
check("直肠回血招 → 职场回血招", "职场回血招" in fixed)
fixed, _ = corrections.correct_text("比几百块的住棉枕管用")
check("住棉 → 助眠", "助眠枕" in fixed)
fixed, _ = corrections.correct_text("买泡脚片技能，互相监督")
check("技能，互相 → 既能，互相", "既能，互相" in fixed)
fixed, _ = corrections.correct_text("现在摸作出一套方案")
check("摸作出 → 摸索出", "摸索出" in fixed)
fixed, _ = corrections.correct_text("香薰机配住民精油")
check("住民精油 → 助眠精油", "助眠精油" in fixed)
fixed, _ = corrections.correct_text("公寓楼的养生，大哈群和邻居平单，又能上前")
check("大哈群 → 打卡群", "打卡群" in fixed)
check("邻居平单 → 邻居拼单", "邻居拼单" in fixed)
check("又能上前 → 又能省钱", "又能省钱" in fixed)

# base/small 交叉确认的四处
fixed, _ = corrections.correct_text("进化到现在的月圆身心")
check("月圆身心 → 悦养身心", "悦养身心" in fixed)
fixed, _ = corrections.correct_text("我们要的是轻肯赶和状态赶不用")
check("轻肯赶 → 轻盈感", "轻盈感" in fixed)
check("状态赶不用 → 状态感不用", "状态感不用" in fixed)
fixed, _ = corrections.correct_text("跟着冥想爱普做十分钟")
check("冥想爱普 → 冥想应用", "冥想应用" in fixed)

print("[2] 最长匹配")
fixed, _ = corrections.correct_text("用猪绵整款和猪绵精油")
check("猪绵整款整体替换", "助眠套装" in fixed)
check("猪绵单独替换", "助眠精油" in fixed)

fixed, _ = corrections.correct_text("把著名软糖当作必需品")
check("著名软糖整体替换", "助眠软糖" in fixed)

print("[3] 不误伤正常词")
fixed, _ = corrections.correct_text("今天分享一个剪辑技能")
check("单独「技能」不改", fixed == "今天分享一个剪辑技能")

fixed, _ = corrections.correct_text("这是一件著名作品")
check("单独「著名」不改", "著名" in fixed)

print("[4] 等长约束")
rules = {"摸出": "摸索出"}  # 2 → 3，必须被丢弃
check("非等长规则被过滤", corrections._valid(rules) == {})
fixed, hits = corrections.correct_text("摸出一套方案", rules)
check("非等长不生效", fixed == "摸出一套方案" and hits == [])

print("[5] 词时间戳不变")
words = [Word("微", 0.0, 0.2), Word("生", 0.2, 0.4), Word("素", 0.4, 0.6),
         Word("方", 0.6, 0.8), Word("案", 0.8, 1.0)]
out, hits = corrections.correct_words(words)
check("文本已纠正", "".join(w.text for w in out) == "维生素方案")
check("时间戳逐词不变",
      [(w.start, w.end) for w in out] == [(w.start, w.end) for w in words])

# whisper 输出常混繁体，纠错前必须先繁转简
trad = [Word("著", 0.0, 0.2), Word("名", 0.2, 0.4),
        Word("軟", 0.4, 0.6), Word("糖", 0.6, 0.8)]
out, hits = corrections.correct_words(trad)
check("繁体输入也能纠错", "".join(w.text for w in out) == "助眠软糖")

print("[6] 用户词典")
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "corrections.json"
    p.write_text(json.dumps({"月园升星": "悦己养心"}, ensure_ascii=False),
                 encoding="utf-8")
    rules = corrections.load_rules(path=p)
    fixed, _ = corrections.correct_text("进化到现在的月园升星", rules)
    check("用户规则生效", "悦己养心" in fixed)
    check("默认规则仍在", rules.get("微生素") == "维生素")

    p.write_text("{坏 json", encoding="utf-8")
    rules = corrections.load_rules(path=p)
    check("坏词典不中断", rules.get("微生素") == "维生素")

print("\n纠错回归测试通过")
