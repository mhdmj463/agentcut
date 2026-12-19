"""E3 回归测试：断句 / cut list / 粗剪装配 / 字幕。

覆盖：
  · 断句：标点、停顿、碎片合并
  · 停顿与首尾静音检测（guard 保护）
  · 语气词判定（独立语气词删，「这个方案」不删）
  · 重复判定（「我们我们」删，「聊聊」不删）
  · 重录保留后一次
  · 保留区间 = cut list 补集
  · 字幕时间线映射与断行
  · IR 合法性

端到端部分依赖 .agentcut/lecture-test/lecture.mp4 已建库，无则跳过。

运行：python scripts/test_e3.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentcut.cut import detect, pipeline, planner, segment  # noqa: E402
from agentcut.ir import Plan  # noqa: E402
from agentcut.library.asr import Word  # noqa: E402


def check(name, cond):
    print(f"  {'✓' if cond else '✗'} {name}")
    if not cond:
        raise SystemExit(f"FAIL: {name}")


print("[1] 断句")
words = [Word("你", 0.0, 0.2), Word("好。", 0.2, 0.5),
         Word("世界", 1.6, 1.9), Word("再见", 2.0, 2.3)]
segs = segment.build_segments(words, max_gap=0.65, min_dur=0.45)
check("标点收句", segs[0].text == "你好。")
check("停顿断句 + 碎片合并后共 2 句", len(segs) == 2)
check("第二句覆盖 1.6–2.3", abs(segs[1].t_in - 1.6) < 1e-6
      and abs(segs[1].t_out - 2.3) < 1e-6)
check("中文拼接无空格", segs[1].text == "世界再见")

long_words = [Word(f"词{i}", i * 2.0, i * 2.0 + 1.5) for i in range(8)]
check("超长句强制断开", len(segment.build_segments(long_words, max_gap=5,
                                               max_dur=4.0)) > 1)

num_words = [Word("这是", 0.0, 0.2), Word("38.", 0.2, 0.3),
             Word("5", 1.2, 1.3), Word("%", 1.3, 1.4),
             Word("的", 1.4, 1.5)]
check("数字/百分号之间不因停顿断句",
      len(segment.build_segments(num_words)) == 1)

print("[2] 停顿检测")
cuts = detect.detect_silence(
    [Word("a", 1.0, 1.5), Word("b", 4.0, 4.5)], duration=5.0,
    min_gap=1.0, guard=0.28)
mid = [c for c in cuts if 1.5 < c.t_in < 4.0]
check("中间长停顿被识别", len(mid) == 1)
check("guard 保护语音两侧", abs(mid[0].t_in - 1.78) < 1e-6
      and abs(mid[0].t_out - 3.72) < 1e-6)

head = detect.detect_silence([Word("a", 2.0, 2.5)], duration=4.0,
                             min_gap=1.0, guard=0.28)
check("开头静音被识别", any(c.t_in == 0.0 for c in head))
check("结尾静音被识别", any(abs(c.t_out - 4.0) < 1e-6 for c in head))

print("[3] 语气词")
f_words = [Word("开场", 0.5, 0.8), Word("嗯", 1.1, 1.4),
           Word("正题", 1.7, 2.2)]
fc = detect.detect_fillers(f_words)
check("独立语气词被删", len(fc) == 1 and fc[0].text == "嗯")

phrase_words = [Word("开场", 0.5, 0.8), Word("这个", 1.3, 1.6),
                Word("方案", 1.6, 2.1)]
check("「这个方案」不误删", detect.detect_fillers(phrase_words) == [])

print("[4] 重复")
dup = [Word("我们", 0.0, 0.3), Word("我们", 0.35, 0.65), Word("开始", 0.7, 1.0)]
rc = detect.detect_repetitions(dup, [])
check("「我们我们」被删", len(rc) == 1 and rc[0].text == "我们")
check("只删后一次", abs(rc[0].t_in - 0.35) < 1e-6)

normal = [Word("聊", 0.0, 0.2), Word("聊", 0.22, 0.45), Word("天", 0.5, 0.7)]
check("「聊聊」不误删", detect.detect_repetitions(normal, []) == [])

stutter = [Word("我", 0.0, 0.2), Word("我", 0.22, 0.4), Word("我", 0.42, 0.6)]
check("单字连续三次才删", len(detect.detect_repetitions(stutter, [])) == 1)

retake_segs = [segment.Segment("今天讲人工智能", 0.0, 2.0),
               segment.Segment("今天讲人工智能", 2.5, 4.5)]
rc2 = detect.detect_repetitions([], retake_segs)
check("重录删前保留后", len(rc2) == 1 and rc2[0].kind == "retake"
      and rc2[0].t_in == 0.0)

print("[5] 保留区间")
cuts2 = [detect.Cut(1.0, 2.0, "silence", "", 0.9),
         detect.Cut(4.0, 5.0, "silence", "", 0.9)]
keeps = planner.keep_ranges(10.0, cuts2, pad=0.0, min_keep=0.3)
check("补集为 3 段", len(keeps) == 3)
check("补集边界正确", [(k.t_in, k.t_out) for k in keeps]
      == [(0.0, 1.0), (2.0, 4.0), (5.0, 10.0)])

keeps_pad = planner.keep_ranges(10.0, cuts2, pad=0.1, min_keep=0.3)
check("pad 收缩保留段", abs(keeps_pad[0].t_out - 0.9) < 1e-6
      and abs(keeps_pad[1].t_in - 2.1) < 1e-6)

close = [detect.Cut(1.0, 2.0, "silence", "", 0.9),
         detect.Cut(2.2, 3.0, "silence", "", 0.9)]
check("过短保留段被并入 cut",
      len(planner.keep_ranges(10.0, close, pad=0.0, min_keep=0.3)) == 2)

print("[6] 字幕")
keep = planner.KeepRange(2.0, 5.0)
cwords = [Word("欢迎", 2.5, 2.8), Word("收看", 2.9, 3.2),
          Word("本期", 4.5, 4.8)]
lines = planner.caption_lines(cwords, keep, tl_offset=10.0)
check("按停顿断行", len(lines) == 2 and lines[0]["text"] == "欢迎收看")
check("时间映射到时间线", abs(lines[0]["tlIn"] - 10.5) < 1e-6)
check("最短时长兜底", abs(lines[1]["tlOut"] - 13.0) < 1e-6)

many = [Word(f"字{i}", i * 0.3, i * 0.3 + 0.25) for i in range(14)]
mlines = planner.caption_lines(many, planner.KeepRange(0.0, 5.0), 0.0,
                               max_chars=6)
check("按字数断行", all(len(line["text"]) <= 6 for line in mlines))
check("字幕不重叠", all(a["tlOut"] <= b["tlIn"] + 1e-6
                       for a, b in zip(mlines, mlines[1:])))

print("[7] IR 合法性")
plan_dict = planner.make_plan("C:/fake/input.mp4", 10.0, cwords,
                              [planner.KeepRange(0.0, 10.0)], style="lecture")
plan = Plan.from_dict(plan_dict)
plan.validate()
check("IR 校验通过", len(plan.clips) == 1)
check("字幕样式随 IR 传递", plan.caption_style is not None
      and abs(plan.caption_offset_y - 0.33) < 1e-6)
check("两套内置样式", set(planner.STYLES) >= {"lecture", "vlog"})

print("[8] 端到端（依赖 lecture.mp4 已建库）")
fixture = (Path(__file__).resolve().parents[1]
           / ".agentcut" / "lecture-test" / "lecture.mp4")
if fixture.exists():
    a = pipeline.analyze(str(fixture), with_captions=True,
                         log=lambda *x: None)
    if a.words:
        kinds = {c.kind for c in a.cuts}
        check("识别出语气词", "filler" in kinds)
        check("识别出停顿", "silence" in kinds)
        check("识别出重录", "retake" in kinds)
        check("成片短于原片", 0 < a.out_duration < a.duration)
        check("生成字幕", len(a.plan["captions"]) > 0)
        check("字幕都在成片时长内",
              all(0 <= c["tlIn"] and c["tlOut"] <= a.out_duration + 0.01
                  for c in a.plan["captions"]))
        p = Plan.from_dict(a.plan)
        p.validate()
        check("粗剪 IR 校验通过",
              abs(sum(c.duration for c in p.clips) - a.out_duration) < 0.01)
    else:
        print("  · 跳过（夹具尚未转写，先跑 agentcut index）")
else:
    print("  · 跳过（无夹具，先跑 scripts/_make_lecture.py）")

print("\nE3 回归测试通过")
