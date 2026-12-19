"""模仿计划的脚本/检索占位生成。

E13-3 不接 Agent、不复制参考台词：按节拍角色 + 用户主题生成一段
可编辑的「脚本草稿」，同时给出检索用关键词与景别偏好，供 E13-4
直接消费。所有文案都来自模板，标注 `source=template`，人工可改。
"""

from __future__ import annotations

import re

from .model import MediaNeed, ScriptBrief

# 中文口播语速默认值（字/秒），参考片有测量时用参考值
DEFAULT_SPEECH_RATE = 4.5

ROLE_HINTS = {
    "hook": ["吸引注意", "提问", "反常识", "开场"],
    "context": ["背景", "环境", "场景", "交代"],
    "point": ["核心", "要点", "方法", "结论"],
    "proof": ["案例", "数据", "演示", "对比"],
    "cta": ["关注", "点赞", "评论", "行动"],
}

HOOK_TEMPLATES = {
    "question": "{topic}，到底难在哪？",
    "statement": "关于{topic}，先说一个反常识的结论。",
    "story": "先讲一个关于{topic}的小故事。",
    "number": "三个数字，看懂{topic}。",
    "none": "关于{topic}，先说结论。",
}

ROLE_TEMPLATES = {
    "context": "先交代一下{topic}的背景。",
    "point": "核心其实就一句话：{topic}要先抓住结构。",
    "proof": "比如在{topic}里，最常见的做法是先拆解再动手。",
}

CTA_TEMPLATES = {
    "follow": "关注我，下一条继续讲{topic}。",
    "like": "觉得有用就点个赞，{topic}还会继续更新。",
    "comment": "你怎么看{topic}？评论区聊聊。",
    "none": "这里是{topic}，我们下条见。",
}

# 检索景别偏好：第一个是分布缺失时的默认值
SHOT_SIZE_PREFERENCE = {
    "hook": ("近景", "特写", "中景"),
    "context": ("全景", "中景", "近景"),
    "point": ("中景", "近景", "全景"),
    "proof": ("中景", "全景", "近景"),
    "cta": ("近景", "中景", "特写"),
}

_TERM_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9+\-._]*")


def build_brief(role: str, topic: str, duration: float,
                speech_rate: float | None = None,
                hook_pattern: str = "statement", cta: str = "none",
                tone: str = "calm") -> ScriptBrief:
    """按角色生成脚本草稿与检索关键词。"""
    rate = _rate(speech_rate)
    short = _short_topic(topic)
    if role == "hook":
        pattern = hook_pattern if hook_pattern in HOOK_TEMPLATES else "statement"
        text = HOOK_TEMPLATES[pattern].format(topic=short)
    elif role == "cta":
        pattern = cta if cta in CTA_TEMPLATES else "none"
        text = CTA_TEMPLATES[pattern].format(topic=short)
    else:
        pattern = {"context": "context", "point": "bullet",
                   "proof": "example"}.get(role, "bullet")
        text = ROLE_TEMPLATES.get(role, ROLE_TEMPLATES["context"]).format(
            topic=short)

    keywords = list(dict.fromkeys(
        extract_keywords(topic) + ROLE_HINTS.get(role, [])[:3]))
    semantic = " ".join(dict.fromkeys(
        [short] + keywords[:4])) or " ".join(ROLE_HINTS.get(role, ["空镜"])[:2])
    target_chars = int(max(4, min(80, round(duration * rate))))
    return ScriptBrief(
        text=text,
        keywords=keywords[:8],
        target_chars=target_chars,
        pattern=pattern,
        estimated_seconds=round(len(text) / rate, 2),
        source="template",
        semantic_query=semantic,
    )


def build_need(role: str, duration: float, brief: ScriptBrief,
               distribution: dict[str, float] | None = None,
               broll_ratio: float | None = None) -> MediaNeed:
    """把脚本草稿转成 E13-4 可直接检索的素材需求。"""
    return MediaNeed(
        query=brief.semantic_query or brief.text,
        keywords=list(brief.keywords),
        shot_size=shot_size_for(role, distribution),
        duration=round(duration, 3),
        broll=role in ("context", "proof") and (broll_ratio or 0.0) >= 0.15,
        role=role,
    )


def shot_size_for(role: str, distribution: dict[str, float] | None) -> str:
    """景别偏好：在角色允许的集合里，选参考片分布最高的一个。"""
    prefs = SHOT_SIZE_PREFERENCE.get(role, ("中景",))
    if distribution:
        candidates = [s for s in prefs if float(distribution.get(s, 0)) > 0]
        if candidates:
            return max(candidates, key=lambda s: float(distribution.get(s, 0)))
    return prefs[0]


def extract_keywords(topic: str) -> list[str]:
    """轻量关键词：中文长串切 4 字窗口，英文/数字保留整词。"""
    text = (topic or "").strip()
    if not text:
        return []
    out: list[str] = []
    for part in _TERM_RE.findall(text):
        if part[0].isascii():
            out.append(part)
        elif len(part) <= 8:
            out.append(part)
        else:
            out.extend(part[i:i + 4] for i in range(0, len(part) - 3, 3))
    return list(dict.fromkeys(out))[:6]


def _short_topic(topic: str, limit: int = 14) -> str:
    text = re.sub(r"\s+", " ", (topic or "").strip()) or "这个主题"
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，。！？、,. ") + "…"


def _rate(value: float | None) -> float:
    if value is None:
        return DEFAULT_SPEECH_RATE
    return max(1.0, float(value))


__all__ = [
    "DEFAULT_SPEECH_RATE", "ROLE_HINTS", "SHOT_SIZE_PREFERENCE",
    "build_brief", "build_need", "shot_size_for", "extract_keywords",
]
