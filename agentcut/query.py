"""E4-2 检索意图生成。

把 script_units.json 的每个语义单元转成结构化查询：
关键词、景别、期望时长、画幅、情绪。

原则：
  · 每个字段都要能解释「为什么」（reason 字段），人工可核对；
  · 整份 JSON 可手改后直接重跑下游，改一个词就能改变选片；
  · 时长只是期望值，装配阶段按实际可用素材伸缩。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SHOT_SIZES = ("特写", "近景", "中景", "全景")

# 触发近景的细节动作 / 情绪线索
CLOSE_HINTS = [
    "抬头", "低头", "眼神", "眼", "泪", "笑", "凝视", "凝望", "望向", "望向远方",
    "握", "举起", "手中", "抬手", "嘴角", "侧脸", "回望",
]
# 触发全景的环境线索
WIDE_HINTS = [
    "海", "浪", "山", "城", "战场", "天空", "人群", "列队", "远处", "田野",
    "街道", "码头", "宫殿", "江面", "城墙",
]
# 中文口播语速（字/秒），用于估算单元时长
CHARS_PER_SECOND = 4.5

# 代词主体无法直接检索，承接上一句的实体
PRONOUN_SUBJECTS = {
    "他", "她", "它", "他们", "她们", "我们", "你们", "我", "你",
    "众人", "人们", "大家", "有人", "很多人", "所有人", "这", "那", "此",
}

# 第一人称是讲述者视角，不指向画面人物，既不检索也不承接上文
FIRST_PERSON = {"我", "我们", "你", "你们", "咱们"}


def _aspect_label(width: int, height: int) -> str:
    def gcd(a: int, b: int) -> int:
        while b:
            a, b = b, a % b
        return a or 1
    g = gcd(width, height)
    return f"{width // g}:{height // g}"


def estimate_duration(text: str) -> float:
    """按字数估一个自然的画面停留时长，夹在 1.5–6 秒。"""
    chars = len(re.sub(r"\s", "", text or ""))
    sec = chars / CHARS_PER_SECOND + 0.8
    return round(max(1.5, min(6.0, sec)), 1)


def decide_shot_size(unit: dict) -> tuple[str, str]:
    """返回 (景别, 依据)。"""
    text = unit.get("text", "")
    subject = unit.get("subject", "")
    if any(k in text for k in CLOSE_HINTS) and subject:
        hit = next(k for k in CLOSE_HINTS if k in text)
        return "近景", f"细节动作「{hit}」→ 近景"
    if any(k in text for k in WIDE_HINTS):
        hit = next(k for k in WIDE_HINTS if k in text)
        return "全景", f"环境线索「{hit}」→ 全景"
    if subject:
        return "中景", f"有主体「{subject}」无环境线索 → 中景"
    return "中景", "无明确线索 → 默认中景"


def build_query_unit(unit: dict, aspect: str,
                     inherited: str = "") -> dict:
    subject = unit.get("subject", "")
    if subject in FIRST_PERSON:
        resolved = ""
    elif subject and subject not in PRONOUN_SUBJECTS:
        resolved = subject
    else:
        resolved = inherited or subject
    action = unit.get("action", "")
    scene = unit.get("scene", "")
    place = unit.get("place", "")
    emotion = unit.get("emotion", "")

    # 检索词：地点/场景优先，再主体、动作；去重保序
    parts = [p for p in (place or scene, resolved, action) if p]
    fallback = [p for p in (place, scene, unit.get("time", ""),
                            resolved, action) if p]
    base = unit.get("keywords") or fallback or [unit.get("text", "")]
    # 只有「承接」时才把上文实体补进关键词，避免覆盖人工改过的词
    prefix = [resolved] if resolved and resolved != subject else []
    keywords = list(dict.fromkeys(prefix + list(base)))
    semantic = " ".join(dict.fromkeys(parts)) or unit.get("text", "")

    shot_size, size_reason = decide_shot_size(unit)
    duration = estimate_duration(unit.get("text", ""))
    reasons = [
        f"检索词：{' + '.join(parts) or '仅用原句'}",
        size_reason,
        f"时长按 {len(unit.get('text',''))} 字估算 → {duration}s",
    ]
    if emotion:
        reasons.append(f"情绪「{emotion}」")
    if resolved and resolved != subject:
        reasons.append(f"主体承接上文的「{resolved}」")
    return {
        "unitId": unit["id"],
        "text": unit.get("text", ""),
        "subjectResolved": resolved,
        "semanticQuery": semantic,
        "keywords": keywords,
        "shotSize": shot_size,
        "duration": duration,
        "aspect": aspect,
        "emotion": emotion,
        "reason": "；".join(reasons),
    }


def build(units_doc: dict, project: dict | None = None,
          max_candidates: int = 8) -> dict:
    project = project or units_doc.get("project") or {
        "width": 1920, "height": 1080, "fps": 30}
    width = int(project.get("width", 1920))
    height = int(project.get("height", 1080))
    aspect = _aspect_label(width, height)
    units = []
    last_entity = ""
    for u in units_doc.get("units", []):
        units.append(build_query_unit(u, aspect, last_entity))
        subj = u.get("subject", "")
        if subj and subj not in PRONOUN_SUBJECTS:
            last_entity = subj
    return {
        "version": "0.1",
        "kind": "query_plan",
        "source": units_doc.get("source", ""),
        "project": {"width": width, "height": height,
                    "fps": int(project.get("fps", 30)), "aspect": aspect},
        "defaults": {"maxCandidates": max_candidates},
        "units": units,
    }


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(doc: dict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return out
