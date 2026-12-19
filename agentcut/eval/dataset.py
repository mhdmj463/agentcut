"""评测数据加载与校验。

查询文件为 JSONL，每行一条：
  { "queryId": "q_001", "type": "scene", "text": "清晨海边",
    "relevantShots": [12, 15], "graded": {"12": 3, "15": 2},
    "project": "m1", "split": "test" }
`relevantShots` 与 `graded` 至少给一个；两者都给时以 graded 为准计算 nDCG。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Query:
    id: str
    text: str
    relevant: set[int] = field(default_factory=set)
    graded: dict[int, float] = field(default_factory=dict)
    type: str = "unknown"
    project: str | None = None
    split: str | None = None


def _as_int_set(values) -> set[int]:
    out: set[int] = set()
    for v in values or []:
        try:
            out.add(int(v))
        except (TypeError, ValueError):
            continue
    return out


def load_queries(path: str | Path, split: str | None = None) -> list[Query]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"查询文件不存在：{p}")
    out: list[Query] = []
    for line_no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{p}:{line_no} 不是合法 JSON：{e}") from e
        text = (raw.get("text") or raw.get("query") or "").strip()
        if not text:
            raise ValueError(f"{p}:{line_no} 缺少 text")
        if split and raw.get("split") and raw["split"] != split:
            continue
        relevant = _as_int_set(raw.get("relevantShots") or raw.get("relevant"))
        graded = {int(k): float(v) for k, v in (raw.get("graded") or {}).items()}
        if not relevant and graded:
            relevant = set(graded)
        if not relevant:
            raise ValueError(f"{p}:{line_no} 既没有 relevantShots 也没有 graded")
        out.append(Query(
            id=str(raw.get("queryId") or raw.get("id") or f"q_{line_no}"),
            text=text,
            relevant=relevant,
            graded=graded,
            type=raw.get("type") or "unknown",
            project=raw.get("project"),
            split=raw.get("split"),
        ))
    return out


def load_shots(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"标注文件不存在：{p}")
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(json.loads(line))
    return out
