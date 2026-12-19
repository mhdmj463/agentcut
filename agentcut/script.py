"""E4-1 脚本文本解析。

把一段中文脚本拆成语义单元（句 / 短句），用规则抽取
主体、动作、场景、时间、地点，产出 script_units.json。

设计原则：
  · 不引入分词模型。规则 + 词典足以支撑「按句配画面」，
    每条抽取都带 evidence（命中的原文片段），人工一眼能看出依据。
  · 抽不到就留空，不猜。下游检索把空字段当作「不设约束」，
    比编造一个错误要素更安全。
  · 单元是唯一可编辑单位：人改一个词、重跑下游，就能改变选片。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- 词典

SENT_END = re.compile(r"[。！？!?；;\n]+")

# 时间：固定词优先，再用正则兜住「1997年」「三天后」「这两年」
TIME_WORDS = [
    "第二天清晨", "第二天", "清晨", "黎明", "黄昏", "傍晚", "夜晚", "深夜",
    "白天", "中午", "凌晨", "春天", "夏天", "秋天", "冬天", "当年", "当天",
    "次日", "多年后", "数年后", "三年后", "十年前", "此时", "此刻", "晨光",
    "后来", "古代", "战乱年代",
]
TIME_RE = [
    re.compile(r"\d{2,4}年(?:\d{1,2}月(?:\d{1,2}日)?)?"),
    re.compile(r"[一二三四五六七八九十百千几]+(?:年|天|月)(?:后|前)"),
    re.compile(r"(?:这|那)[一两三几]?(?:年|天|月|日)"),
]

# 动词：多字词优先命中（按出现位置取最靠前者，同位置取更长的）
VERBS = [
    "转身", "回头", "抬头", "低头", "举手", "握手", "挥手", "拔剑", "挥刀", "策马",
    "骑马", "走进", "走出", "冲进", "冲出", "推开", "拉起", "握紧", "点燃", "燃烧",
    "销毁", "凝望", "望向", "看向", "站在", "坐在", "倒在", "跪在", "躺在", "跳下",
    "爬上", "穿过", "沿着", "打开", "关闭", "举起", "放下", "追赶", "逃跑", "回望",
    "守护", "离别", "诀别", "牺牲", "讲述", "介绍", "分享", "宣布", "决定", "发现",
    "看到", "听见", "说道", "喊道", "卷起", "走向", "挖开", "列队", "而立",
    "泛着", "翻涌", "升上", "升起", "下起", "压过", "退去", "回来", "记得", "明白",
    "提起", "聚集", "号称", "灰飞烟灭", "被困", "召集", "燃起", "写下", "悟到",
    "起兵", "被贬", "沿江", "坐起",
    "走", "跑", "说", "看", "望", "喊", "叫", "笑", "哭", "打", "杀", "挥", "举",
    "推", "拉", "抬", "握", "坐", "站", "倒", "冲", "燃", "烧", "点", "拔", "劈",
    "踢", "跳", "跪", "躺", "抱", "扶", "扔", "追", "逃", "守", "护", "等", "来",
    "去", "回", "问", "答", "读", "写", "画", "唱", "听", "有",
]

# 状语：从主体候选词尾部剥掉，避免「林则徐当众」这种脏主体
ADVERBS = [
    "当众", "亲自", "缓缓", "慢慢", "突然", "终于", "一起", "独自", "再次",
    "立即", "默默", "静静", "奋力", "拼命", "不断", "依然", "仍然", "已经",
    "正在", "只", "手里", "手中", "只有",
]

PRONOUNS = [
    "他们", "她们", "我们", "你们", "他", "她", "它", "我", "你",
    "众人", "人们", "大家", "有人", "很多人", "所有人", "这", "那", "此",
]

# 第一人称是讲述者视角，不指向画面里的具体人物，不能当检索主体，
# 也不能被上文的实体「承接」
FIRST_PERSON = {"我", "我们", "你", "你们", "咱们"}

# 单字弱动词单独出现时几乎没有画面信息（「坚持不起来」的「来」）
WEAK_ACTIONS = {"来", "去", "有", "在", "等", "是"}

CONNECTIVES = [
    "于是", "然后", "随后", "接着", "此时", "此刻", "当天", "当年", "而", "但",
    "却", "当", "在", "于", "从", "到", "往", "沿着",
]

PLACE_SUFFIXES = [
    "海滩", "海边", "码头", "船舱", "城墙", "城门", "城外", "城内",
    "宫殿", "大殿", "宫廷",
    "书院", "书房", "庭院", "院落", "长廊", "街道", "街市", "集市", "茶馆",
    "酒馆", "客栈", "战场", "沙场", "山林", "山野", "江面", "河岸", "屋顶",
    "房间", "办公室", "教室", "实验室", "舞台", "广场", "车站", "机场",
    "医院", "学校", "工厂", "田间", "田野", "桥头", "路口",
]
PLACE_PREPS = ["沿着", "在", "从", "到", "于", "往"]

SCENE_RULES = [
    ("战场", ["战场", "沙场", "冲锋", "厮杀", "刀剑", "兵刃"]),
    ("宫廷", ["宫殿", "大殿", "宫廷", "朝堂", "御", "龙椅"]),
    ("城郭", ["城墙", "城门", "城楼"]),
    ("海边", ["海", "浪", "沙滩", "码头", "江面", "河岸"]),
    ("街道", ["街", "巷", "集市", "人群", "路人"]),
    ("书房", ["书房", "书案", "案前", "提笔", "灯下", "桌前"]),
    ("山野", ["山林", "树林", "荒野", "山间", "雪原"]),
    ("室内", ["房间", "屋", "室", "窗", "桌前"]),
    ("天空", ["天空", "云端", "天际"]),
]

EMOTION_RULES = [
    ("悲壮", ["牺牲", "殉", "亡", "诀别", "离别", "泪", "葬礼"]),
    ("肃杀", ["刀", "剑", "血", "杀", "战场", "冲锋", "尸", "寒光"]),
    ("紧张", ["追", "逃", "急", "危机", "倒计时", "险"]),
    ("温暖", ["笑", "欢迎", "感谢", "家", "团圆", "灯"]),
    ("希望", ["晨光", "黎明", "未来", "新生", "曙光"]),
    ("压抑", ["夜", "雨", "冷", "黑", "孤独", "雾"]),
]


# ---------------------------------------------------------------- 数据结构

@dataclass
class ScriptUnit:
    id: int
    paragraph: int
    text: str
    subject: str = ""
    action: str = ""
    scene: str = ""
    place: str = ""
    time: str = ""
    emotion: str = ""
    keywords: list[str] = field(default_factory=list)
    visual_query: str = ""
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """对外的 camelCase 结构，供人工编辑与下游消费。"""
        return {
            "id": self.id,
            "paragraph": self.paragraph,
            "text": self.text,
            "subject": self.subject,
            "action": self.action,
            "scene": self.scene,
            "place": self.place,
            "time": self.time,
            "emotion": self.emotion,
            "keywords": self.keywords,
            "visualQuery": self.visual_query,
            "evidence": self.evidence,
        }


# ---------------------------------------------------------------- 拆句

def split_units(text: str, max_chars: int = 60) -> list[tuple[int, str]]:
    """返回 [(段落号, 句子)]。超长句按逗号再切，避免一个单元塞太多信息。"""
    out: list[tuple[int, str]] = []
    paragraphs = re.split(r"\n\s*\n", (text or "").strip())
    for p_idx, para in enumerate(paragraphs):
        for sent in SENT_END.split(para):
            sent = sent.strip()
            if not sent:
                continue
            out.extend((p_idx, part) for part in _split_long(sent, max_chars))
    return out


def _split_long(sent: str, max_chars: int) -> list[str]:
    if len(sent) <= max_chars:
        return [sent]
    parts, buf = [], ""
    for chunk in re.split(r"([，,、])", sent):
        if not chunk:
            continue
        if len(buf) + len(chunk) > max_chars and buf:
            parts.append(buf.rstrip("，,、 "))
            buf = ""
        buf += chunk
    if buf:
        parts.append(buf.rstrip("，,、 "))
    return [p for p in parts if p]


# ---------------------------------------------------------------- 要素抽取

def _first_verb(text: str) -> tuple[str, int] | None:
    best: tuple[str, int] | None = None
    for v in VERBS:
        i = text.find(v)
        if i < 0:
            continue
        # 位置更靠前优先；同位置时保留先遍历到的（多字词在前）
        if best is None or i < best[1]:
            best = (v, i)
    return best


def _first_action_verb(text: str) -> tuple[str, int] | None:
    """动作抽取专用：实义动词优先，避免「有没有发现」里的「有」抢位。

    规则：先排除虚动词；存在多字动词时只在多字里挑最靠前的；全是弱动词时
    退回 _first_verb，保持「抽不到就不填」的旧行为。主体抽取不用这套规则。
    """
    strong = []
    for v in VERBS:
        if v in WEAK_ACTIONS:
            continue
        i = text.find(v)
        if i < 0:
            continue
        # 「百分之六十二点六」里的「点」是数字，不是动作
        if v == "点" and "百分之" in text[:i]:
            continue
        strong.append((v, i))
    if not strong:
        fb = _first_verb(text)
        if fb and fb[0] == "点" and "百分之" in text[:fb[1]]:
            return None
        return fb
    multi = [(v, i) for v, i in strong if len(v) >= 2]
    return min(multi or strong, key=lambda x: x[1])


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[，,、]", text) if c.strip()]


def action_clause(text: str) -> str:
    """取第一个带动词的分句。多分句句子里，画面通常取决于第一个动作。"""
    for c in _clauses(text):
        if _first_verb(c):
            return c
    return text


def extract_time(text: str) -> str:
    cands = [w for w in TIME_WORDS if w in text]
    cands += [m.group(0) for rx in TIME_RE if (m := rx.search(text))]
    return max(cands, key=len) if cands else ""


def _strip_leading(s: str, tokens: list[str]) -> str:
    changed = True
    while changed and s:
        changed = False
        for t in tokens:
            if s.startswith(t):
                s = s[len(t):]
                changed = True
                break
    return s


def extract_place(text: str) -> str:
    """优先找「介词 + 地点后缀」，再退化为裸地点后缀。"""
    for prep in PLACE_PREPS:
        for m in re.finditer(re.escape(prep) + r"([\u4e00-\u9fa5]{2,10})", text):
            seg = m.group(1)
            hits = [(seg.find(suf), suf) for suf in PLACE_SUFFIXES if suf in seg]
            if hits:
                i, suf = min(hits, key=lambda x: x[0])
                return seg[max(0, i - 4):i + len(suf)]
    for suf in PLACE_SUFFIXES:
        i = text.find(suf)
        if i < 0:
            continue
        cand = text[max(0, i - 4):i + len(suf)]
        # 前缀里可能粘着分句、动词或介词，逐层剥掉
        cand = re.split(r"[，。！？；、\s]", cand)[-1]
        cand = _strip_leading(cand, PLACE_PREPS + CONNECTIVES + VERBS + ["之", "的"])
        return cand
    return ""


def leading_pronoun(text: str) -> str:
    """句首的代词（含第一人称）。口语句的句首最可信，优先于动词倒推。"""
    for p in PRONOUNS:
        if text.startswith(p):
            return p
    return ""


def extract_subject(text: str, time_s: str, place_s: str) -> str:
    t = text
    if time_s:
        t = t.replace(time_s, "")
    if place_s:
        t = t.replace(place_s, "")
    t = re.sub(r"^[上中下里内外的，。！？；、\s]+", "", t)
    for p in PRONOUNS:
        if t.startswith(p):
            return p
    vb = _first_verb(t)
    if not vb:
        return ""
    prefix = t[:vb[1]]
    prefix = re.sub(r"^[，。！？；、\s]+", "", prefix)
    for c in CONNECTIVES:
        if prefix.startswith(c):
            prefix = prefix[len(c):]
            break
    # 「不是先想」「就都」这类虚词开头，剥掉后再判断是不是真主体
    for w in ("不是", "并非"):
        if prefix.startswith(w):
            prefix = prefix[len(w):]
            break
    for w in ("先", "再", "又", "才", "就", "都", "还", "也", "便", "只"):
        if prefix.startswith(w):
            prefix = prefix[len(w):]
            break
    if "像" in prefix:
        prefix = prefix.split("像")[0]
    if "的" in prefix:
        prefix = prefix.split("的")[-1]
    # 可能连着几个状语（「手里只有」），反复剥
    for _ in range(3):
        for a in ADVERBS:
            if prefix.endswith(a):
                prefix = prefix[:-len(a)]
                break
        else:
            break
    # 「林则徐在」「他于」这类残留介词一并剥掉
    for w in ("沿着", "在", "于", "从", "到", "往", "之"):
        if prefix.endswith(w):
            prefix = prefix[:-len(w)]
            break
    prefix = prefix.strip("，。！？；、 的了着过")
    prefix = prefix[-6:]
    # 「百分之六十二」这类数字串不是画面主体，否则会被下文代词一路承接
    if "百分之" in prefix or re.fullmatch(r"[0-9.%％]+", prefix or ""):
        return ""
    return prefix if len(prefix) >= 2 else ""


def extract_action(text: str) -> str:
    vb = _first_action_verb(text)
    if not vb:
        return ""
    verb, pos = vb
    rest = re.split(r"[，。！？；、,]", text[pos + len(verb):])[0]
    obj = rest[:6].strip("的了着过 ")
    return verb + obj


def extract_scene(text: str) -> tuple[str, str]:
    """返回 (场景, 命中的关键词)。"""
    for name, kws in SCENE_RULES:
        for k in kws:
            if k in text:
                return name, k
    return "", ""


def extract_emotion(text: str) -> str:
    for name, kws in EMOTION_RULES:
        if any(k in text for k in kws):
            return name
    return ""


# ---------------------------------------------------------------- 编排

def parse_unit(uid: int, paragraph: int, text: str) -> ScriptUnit:
    time_s = extract_time(text)
    place_s = extract_place(text)
    scene_s, scene_kw = extract_scene(text + place_s)
    head = action_clause(text)
    clauses = _clauses(text)
    lead = leading_pronoun(clauses[0]) if clauses else ""
    if lead:
        # 句首代词最可信；口播里的「我/我们」是讲述者，不当画面主体
        subject_s = lead
    else:
        subject_s = extract_subject(head, time_s, place_s)
    # 从句里也可能倒推出「我」，统一再过滤一次
    if subject_s in FIRST_PERSON:
        subject_s = ""
    action_s = extract_action(head)
    # 「坚持不起来」只抽到单字「来」，没有画面信息，宁可不填
    if action_s in WEAK_ACTIONS:
        action_s = ""
    emotion_s = extract_emotion(text)

    keywords = []
    for w in (subject_s, scene_s, place_s, action_s):
        if w and w not in keywords:
            keywords.append(w)
    visual = "".join(dict.fromkeys([place_s or scene_s, subject_s, action_s]))
    evidence = {
        "time": time_s,
        "place": place_s,
        "scene": scene_kw,
        "subject": subject_s,
        "action": action_s,
    }
    return ScriptUnit(uid, paragraph, text, subject_s, action_s, scene_s,
                      place_s, time_s, emotion_s, keywords, visual, evidence)


def parse_text(text: str, source: str = "",
               project: dict | None = None) -> dict:
    units = [parse_unit(i + 1, p, s) for i, (p, s) in enumerate(split_units(text))]
    missing = {
        "subject": sum(1 for u in units if not u.subject),
        "action": sum(1 for u in units if not u.action),
        "scene": sum(1 for u in units if not u.scene),
        "place": sum(1 for u in units if not u.place),
        "time": sum(1 for u in units if not u.time),
    }
    return {
        "version": "0.1",
        "kind": "script_units",
        "source": source,
        "project": project or {"width": 1920, "height": 1080, "fps": 30},
        "stats": {"units": len(units), "missing": missing},
        "units": [u.to_dict() for u in units],
    }


def parse_file(path: str | Path) -> dict:
    p = Path(path)
    return parse_text(p.read_text(encoding="utf-8"), source=str(p.resolve()))


def load_units(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_units(doc: dict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return out
