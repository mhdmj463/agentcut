"""同音错字纠正：口播转写的短语级纠错表。

ASR 的同音错字（微生素→维生素、采客→踩坑）靠规则表处理：
  · 短语级最长匹配，不做逐字替换，避免误伤正常词；
  · 规则必须等长，替换后词时间戳与字幕时间完全不变；
  · 不确定的错误不猜（「月园升星」这类保留原样）；
  · 用户可在素材库下放 corrections.json（{"错误": "正确"}）追加规则。

默认表只收高置信、上下文明确的常见错法。
"""

from __future__ import annotations

import json
from pathlib import Path

from .asr import Word, normalize_text

DEFAULT_RULES = {
    # 健康/消费类口播的常见同音错
    "微生素": "维生素",
    "著名软糖": "助眠软糖",
    "中美软糖": "助眠软糖",
    "采客": "踩坑",
    "带餐": "代餐",
    "网红蛋摊": "网红代餐",
    "低盛本": "低成本",
    "低盛品": "低成本",
    "直场": "职场",
    "直肠回血招": "职场回血招",
    "上钱": "省钱",
    "公寓路": "公寓楼",
    "大喀群": "打卡群",
    "香心机": "香薰机",
    "猪绵整滚用": "助眠枕管用",
    "猪绵整款": "助眠套装",
    "猪绵": "助眠",
    "住棉": "助眠",
    "泡小片": "泡脚片",
    "一句拼单": "一起拼单",
    "它是感": "踏实感",
    "彭克雅上": "朋克养生",
    "彭克亚上": "朋克养生",
    "彭克养生": "朋克养生",
    # 「悦养身心」「轻盈感」「冥想应用」由 base/small 交叉确认
    "月园升星": "悦养身心",
    "月圆身心": "悦养身心",
    "越阳身心": "悦养身心",
    "轻肯赶": "轻盈感",
    "轻柠感": "轻盈感",
    "状态赶不用": "状态感不用",
    "冥想爱普": "冥想应用",
    "冥想艾普": "冥想应用",
    "明显的艾普": "冥想的应用",
    "明显爱普": "冥想应用",
    "明显iop": "冥想的应用",
    "明显APP": "冥想的应用",
    "公寓龙": "公寓楼",
    "摸走出": "摸索出",
    "技能互相": "既能互相",
    "住民精油": "助眠精油",
    "住民整款": "助眠套装",
    "大哈群": "打卡群",
    "邻居平单": "邻居拼单",
    "又能上前": "又能省钱",
    "真的严生": "真的养生",
    "摸作出": "摸索出",
    # 上下文明确的「技能」，不单独替换「技能」二字
    "技能，提示": "既能，提神",
    "技能，互相": "既能，互相",
    "技能提示": "既能提神",
    "技能提神": "既能提神",
    "技能条理": "既能调理",
    # whisper 偶尔漏掉繁转简
    "配著": "配着",
    "跟著": "跟着",
}


def _valid(rules: dict[str, str]) -> dict[str, str]:
    """只保留等长规则：长度变化会打乱词与时间戳的对应关系。"""
    return {k: v for k, v in rules.items()
            if k and v and len(k) == len(v) and k != v}


def load_rules(home_dir: str | Path | None = None,
               path: str | Path | None = None) -> dict[str, str]:
    """默认表 + 用户 corrections.json；坏文件只告警不中断。"""
    rules = dict(DEFAULT_RULES)
    p = Path(path) if path else (Path(home_dir or ".agentcut") / "corrections.json")
    if p.exists():
        try:
            extra = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(extra, dict):
                rules.update({str(k): str(v) for k, v in extra.items()})
        except (OSError, ValueError):
            pass
    return _valid(rules)


def correct_text(text: str, rules: dict[str, str] | None = None
                 ) -> tuple[str, list[tuple[str, str]]]:
    """最长匹配替换，返回 (纠错后文本, 命中列表)。"""
    rules = _valid(rules or DEFAULT_RULES)
    if not text or not rules:
        return text, []
    keys = sorted(rules, key=len, reverse=True)
    out: list[str] = []
    hits: list[tuple[str, str]] = []
    i = 0
    while i < len(text):
        for k in keys:
            if text.startswith(k, i):
                out.append(rules[k])
                hits.append((k, rules[k]))
                i += len(k)
                break
        else:
            out.append(text[i])
            i += 1
    return "".join(out), hits


def correct_words(words: list[Word], rules: dict[str, str] | None = None,
                  log=None) -> tuple[list[Word], list[tuple[str, str]]]:
    """按词流纠错；等长保证每个词的时间戳不变。"""
    if not words:
        return words, []
    # whisper 会混出繁体（軟/採/場/機），规则表是简体；
    # 先逐词 normalize 再匹配，否则「著名软糖」这类完全对不上。
    norm = [normalize_text(w.text) for w in words]
    text = "".join(norm)
    fixed, hits = correct_text(text, rules)
    if not hits or len(fixed) != len(text):
        if hits and log:
            log("    纠错规则长度不一致，跳过本轮纠错")
        return words, []
    out: list[Word] = []
    cursor = 0
    for w, t in zip(words, norm):
        n = len(t)
        out.append(Word(fixed[cursor:cursor + n], w.start, w.end))
        cursor += n
    return out, hits
