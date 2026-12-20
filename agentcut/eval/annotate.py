"""人工标注数据层：读写、进度、校验、双人一致性与单人两轮自一致性。

标注文件为 JSONL，每条对应 `prepare` 生成的一个镜头。服务端只做数据与校验，
主观判断由人在 `/annotate` 页面完成。

两种协作模式：
  · dual   —— 两名标注员各自标注 `shots.A.jsonl` / `shots.B.jsonl`，比较
              双人一致性（κ / ICC）；可信度最高，但需要两个人。
  · single —— 只有一名标注员时，做两轮**盲标**：`shots.s1.jsonl` 与
              `shots.s2.jsonl` 由同一人先后独立完成，两轮间隔 ≥24 小时，
              报告「自一致性（intra-rater）」。它不能替代双人一致性，
              报告必须带 caveat 说明。
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

REQUIRED_FIELDS = ("aesthetic", "shotSize", "technical", "usability")
SHOT_SIZES = ("特写", "近景", "中景", "全景", "远景")
USABILITY = ("usable", "marginal", "unusable")
MOTION_TYPES = ("固定", "手持", "推", "拉", "摇", "移", "跟", "升降")
DIRECTIONS = ("左→右", "右→左", "朝向镜头", "背向镜头", "无明显方向")
EYELINES = ("左", "右", "中", "无人物")
SETTINGS = ("室内", "室外", "虚拟背景", "不确定")
LIGHTING = ("自然光", "人工光", "混合", "低照度", "不确定")

# 单人两轮盲标协议参数（见 docs/annotation-single-annotator.md）
SINGLE_FILES = ("shots.s1.jsonl", "shots.s2.jsonl")
SINGLE_GAP_HOURS = 24.0
SINGLE_KAPPA = 0.7
SINGLE_ICC = 0.75
SINGLE_CAVEAT = ("同一标注员两轮盲标得到的自一致性（intra-rater），"
                 "不等同于双人一致性（inter-rater）")


def annotations_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "eval" / "annotations"


def resolve(name: str) -> Path:
    """只允许 annotations 目录下的 .jsonl，避免路径穿越。"""
    if not name or "/" in name or "\\" in name or not name.endswith(".jsonl"):
        raise ValueError(f"非法标注文件名：{name!r}")
    p = annotations_dir() / name
    if not p.exists():
        raise FileNotFoundError(f"标注文件不存在：{p}")
    return p


def load(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(json.loads(line))
    return out


def _write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def save(path: Path, shot_id: int, annotations: dict,
         annotator: str = "A") -> dict:
    records = load(path)
    for r in records:
        if int(r.get("shotId")) == int(shot_id):
            r["annotations"] = {**(r.get("annotations") or {}), **(annotations or {})}
            r["annotator"] = annotator
            r["savedAt"] = datetime.now().isoformat(timespec="seconds")
            _write(path, records)
            return r
    raise KeyError(f"镜头 {shot_id} 不在 {path.name}")


def _blank(records: list[dict]) -> list[dict]:
    """复制时清空标注内容，保证每一轮都是盲标起点。"""
    out = []
    for r in records:
        row = {k: v for k, v in r.items()
               if k not in ("annotations", "annotator", "savedAt")}
        row["annotations"] = {}
        out.append(row)
    return out


def init_annotators(limit: int | None = None) -> dict:
    """把 shots.todo.jsonl 复制成 shots.A.jsonl / shots.B.jsonl。"""
    src = resolve("shots.todo.jsonl")
    records = load(src)
    if limit:
        records = records[:limit]
    records = _blank(records)
    made = {}
    for name in ("shots.A.jsonl", "shots.B.jsonl"):
        p = annotations_dir() / name
        _write(p, records)
        made[name] = len(records)
    return made


def init_single(limit: int = 20) -> dict:
    """单人模式：生成两轮空白标注文件，两轮内容互不可见。"""
    src = resolve("shots.todo.jsonl")
    records = _blank(load(src)[:limit])
    made = {}
    for name in SINGLE_FILES:
        _write(annotations_dir() / name, records)
        made[name] = len(records)
    return made


def reset(path: Path | str, backup: bool = True) -> dict:
    """把某一轮标注清空重来。默认先备份原文件，避免误删已完成的数据。

    典型场景：判据修订后需要重标第二轮，但 s1 必须保持不变（它是比较基准），
    所以不能用 init_single（它会同时覆盖 s1 与 s2）。
    """
    p = path if isinstance(path, Path) else resolve(path)
    rows = load(p)
    bak = None
    if backup and p.exists():
        bak = p.with_name(
            f"{p.name}.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
        shutil.copyfile(p, bak)
    _write(p, _blank(rows))
    return {"file": p.name, "records": len(rows),
            "backup": str(bak) if bak else ""}


def is_complete(rec: dict) -> bool:
    a = rec.get("annotations") or {}
    if any(a.get(k) is None for k in REQUIRED_FIELDS):
        return False
    return (a.get("shotSize") in SHOT_SIZES
            and a.get("usability") in USABILITY
            and isinstance(a.get("aesthetic"), int) and 1 <= a["aesthetic"] <= 5
            and isinstance(a.get("technical"), int) and 1 <= a["technical"] <= 5)


def progress(records: list[dict]) -> dict:
    done = sum(1 for r in records if is_complete(r))
    by: dict[str, int] = {}
    for r in records:
        if is_complete(r):
            name = r.get("annotator") or "未署名"
            by[name] = by.get(name, 0) + 1
    return {"total": len(records), "complete": done,
            "remaining": len(records) - done, "byAnnotator": by}


def validate(records: list[dict]) -> list[str]:
    errors: list[str] = []
    for r in records:
        sid = r.get("shotId")
        a = r.get("annotations") or {}
        for key in REQUIRED_FIELDS:
            if a.get(key) is None:
                errors.append(f"#{sid} 缺少 {key}")
        if a.get("shotSize") not in (None, "", *SHOT_SIZES):
            errors.append(f"#{sid} shotSize 非法：{a.get('shotSize')}")
        if a.get("usability") not in (None, "", *USABILITY):
            errors.append(f"#{sid} usability 非法：{a.get('usability')}")
        for key in ("aesthetic", "technical"):
            v = a.get(key)
            if v is not None and (not isinstance(v, int) or not 1 <= v <= 5):
                errors.append(f"#{sid} {key} 必须是 1–5：{v}")
        motion = a.get("motion") or {}
        if motion.get("type") not in (None, "", *MOTION_TYPES):
            errors.append(f"#{sid} motion.type 非法：{motion.get('type')}")
        intensity = motion.get("intensity")
        if intensity is not None and (not isinstance(intensity, int) or not 0 <= intensity <= 3):
            errors.append(f"#{sid} motion.intensity 必须是 0–3：{intensity}")
        cont = a.get("continuity") or {}
        checks = (("screenDirection", DIRECTIONS), ("eyeline", EYELINES),
                  ("setting", SETTINGS), ("lighting", LIGHTING))
        for key, allowed in checks:
            if cont.get(key) not in (None, "", *allowed):
                errors.append(f"#{sid} continuity.{key} 非法：{cont.get(key)}")
    return errors


# ------------------------------------------------------------------ 一致性

def cohen_kappa(a: list, b: list) -> float:
    """两个标注员在分类字段上的 Cohen's κ。"""
    n = len(a)
    if n == 0 or n != len(b):
        return 0.0
    labels = sorted({x for x in a} | {x for x in b}, key=str)
    idx = {lab: i for i, lab in enumerate(labels)}
    matrix = [[0] * len(labels) for _ in labels]
    for x, y in zip(a, b):
        matrix[idx[x]][idx[y]] += 1
    po = sum(matrix[i][i] for i in range(len(labels))) / n
    row = [sum(r) / n for r in matrix]
    col = [sum(matrix[i][j] for i in range(len(labels))) / n
           for j in range(len(labels))]
    pe = sum(r * c for r, c in zip(row, col))
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def icc21(a: list[float], b: list[float]) -> float:
    """ICC(2,1)：双向随机、绝对一致、单测量。k=2。"""
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    n = len(pairs)
    if n < 2:
        return 0.0
    k = 2
    grand = sum(x + y for x, y in pairs) / (n * k)
    row_means = [(x + y) / 2 for x, y in pairs]
    col_means = [sum(p[0] for p in pairs) / n, sum(p[1] for p in pairs) / n]
    ss_rows = k * sum((m - grand) ** 2 for m in row_means)
    ss_cols = n * sum((m - grand) ** 2 for m in col_means)
    ss_total = sum((v - grand) ** 2 for p in pairs for v in p)
    ss_err = ss_total - ss_rows - ss_cols
    msr = ss_rows / (n - 1)
    msc = ss_cols / (k - 1)
    mse = ss_err / ((n - 1) * (k - 1)) if n > 1 else 0.0
    denom = msr + (k - 1) * mse + k * (msc - mse) / n
    return (msr - mse) / denom if denom else 0.0


def agreement(path_a: Path, path_b: Path) -> dict:
    ra = {int(r["shotId"]): r for r in load(path_a)}
    rb = {int(r["shotId"]): r for r in load(path_b)}
    common_all = sorted(set(ra) & set(rb))
    # 只比较双方都填完必填项（审美/技术/景别/可用性）的镜头，
    # 避免把半填状态误当成一致性样本。
    common = [i for i in common_all
              if is_complete(ra[i]) and is_complete(rb[i])]
    a = {i: ra[i].get("annotations") or {} for i in common}
    b = {i: rb[i].get("annotations") or {} for i in common}
    result: dict[str, dict] = {}

    def _filled(pair) -> bool:
        # 空字符串等同未填（下拉框未选中时可能写入 ""）
        return pair[0] not in (None, "") and pair[1] not in (None, "")

    def cats(key, get):
        va = [get(a[i]) for i in common]
        vb = [get(b[i]) for i in common]
        pairs = [p for p in zip(va, vb) if _filled(p)]
        if not pairs:
            return
        result[key] = {"n": len(pairs),
                       "kappa": round(cohen_kappa([p[0] for p in pairs],
                                                  [p[1] for p in pairs]), 4)}

    def nums(key, get):
        va = [get(a[i]) for i in common]
        vb = [get(b[i]) for i in common]
        pairs = [p for p in zip(va, vb) if _filled(p)]
        if not pairs:
            return
        # 双方都恒定时方差为 0，ICC 无定义，跳过而不是记 0
        if len({p[0] for p in pairs} | {p[1] for p in pairs}) <= 1:
            return
        result[key] = {"n": len(pairs),
                       "icc": round(icc21([p[0] for p in pairs],
                                          [p[1] for p in pairs]), 4)}

    cats("shotSize", lambda x: x.get("shotSize"))
    cats("usability", lambda x: x.get("usability"))
    cats("motion.type", lambda x: (x.get("motion") or {}).get("type"))
    cats("continuity.setting", lambda x: (x.get("continuity") or {}).get("setting"))
    nums("aesthetic", lambda x: x.get("aesthetic"))
    nums("technical", lambda x: x.get("technical"))
    nums("motion.intensity", lambda x: (x.get("motion") or {}).get("intensity"))
    return {
        "overlap": len(common_all),
        "completeA": sum(1 for r in ra.values() if is_complete(r)),
        "completeB": sum(1 for r in rb.values() if is_complete(r)),
        "completePairs": len(common),
        "fields": result,
    }


# ------------------------------------------------------------------ 单人两轮

def _timestamps(records: list[dict], path: Path) -> list[datetime]:
    stamps: list[datetime] = []
    for r in records:
        value = r.get("savedAt")
        if not value:
            continue
        try:
            stamps.append(datetime.fromisoformat(str(value)))
        except ValueError:
            continue
    if not stamps and path.is_file():
        stamps = [datetime.fromtimestamp(path.stat().st_mtime)]
    return stamps


def single_agreement(path_s1: Path, path_s2: Path,
                     target: int = 20) -> dict:
    """同一标注员两轮盲标的自一致性报告。

    判定：两轮各完成 ≥target 个镜头、可比较 ≥target、间隔 ≥24 小时、
    分类字段最小 κ ≥0.7、评分字段最小 ICC ≥0.75。
    """
    base = agreement(path_s1, path_s2)
    fields = base.get("fields") or {}
    kappas = [m["kappa"] for m in fields.values() if "kappa" in m]
    ices = [m["icc"] for m in fields.values() if "icc" in m]
    kappa_min = min(kappas) if kappas else None
    icc_min = min(ices) if ices else None

    times1 = _timestamps(load(path_s1), path_s1)
    times2 = _timestamps(load(path_s2), path_s2)
    gap_hours = None
    if times1 and times2:
        gap_hours = (min(times2) - max(times1)).total_seconds() / 3600

    issues: list[str] = []
    if base["completeA"] < target:
        issues.append(f"第一轮完成 {base['completeA']}/{target}")
    if base["completeB"] < target:
        issues.append(f"第二轮完成 {base['completeB']}/{target}")
    if base["completePairs"] < target:
        issues.append(f"两轮可比镜头 {base['completePairs']}/{target}")
    if gap_hours is None:
        issues.append("缺少轮次时间戳，无法核对两轮间隔")
    elif gap_hours < SINGLE_GAP_HOURS:
        issues.append(f"两轮间隔 {gap_hours:.1f}h < {SINGLE_GAP_HOURS:.0f}h")
    if kappa_min is None:
        issues.append("没有可比较的分类字段")
    elif kappa_min < SINGLE_KAPPA:
        issues.append(f"分类字段最小 κ={kappa_min} < {SINGLE_KAPPA}")
    if icc_min is None:
        issues.append("没有可比较的评分字段")
    elif icc_min < SINGLE_ICC:
        issues.append(f"评分字段最小 ICC={icc_min} < {SINGLE_ICC}")

    return {
        "mode": "single",
        "caveat": SINGLE_CAVEAT,
        "target": target,
        "total": base["overlap"],
        "completeS1": base["completeA"],
        "completeS2": base["completeB"],
        "pairs": base["completePairs"],
        "gapHours": round(gap_hours, 1) if gap_hours is not None else None,
        "kappaMin": kappa_min,
        "iccMin": icc_min,
        "thresholds": {"kappa": SINGLE_KAPPA, "icc": SINGLE_ICC,
                       "gapHours": SINGLE_GAP_HOURS},
        "fields": fields,
        "ok": not issues,
        "issues": issues,
    }
