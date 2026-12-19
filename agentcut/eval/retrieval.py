"""检索跑分：对同一批查询比较 keyword / text / visual / fusion。

用法：
  python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --mode fusion
  python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode text --k 10

报告写到 eval/reports/，同时打印摘要。冒烟集只验证链路，不作为效果结论。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from ..library import db, retrieval as lib_retrieval
from .dataset import Query, load_queries
from .metrics import bootstrap_ci, mrr, ndcg_at_k, recall_at_k

MODES = ("keyword", "text", "visual", "fusion")


def evaluate(queries: list[Query], home_dir: Path | None = None,
             mode: str = "fusion", k: int = 10) -> dict:
    per_query: list[dict] = []
    route_totals: dict[str, int] = {}
    degraded: set[str] = set()

    for q in queries:
        result = lib_retrieval.retrieve(q.text, home_dir, n=k, mode=mode)
        ranked = [h.shot_id for h in result.hits]
        for route, n_hits in result.routes.items():
            route_totals[route] = route_totals.get(route, 0) + n_hits
        degraded.update(result.degraded)
        per_query.append({
            "queryId": q.id,
            "type": q.type,
            "text": q.text,
            "relevant": sorted(q.relevant),
            "ranked": ranked,
            "recall": recall_at_k(ranked, q.relevant, k),
            "mrr": mrr(ranked, q.relevant),
            "ndcg": ndcg_at_k(ranked, q.graded or {i: 1.0 for i in q.relevant}, k),
        })

    def summarize(key: str) -> dict:
        values = [r[key] for r in per_query]
        mean = sum(values) / len(values) if values else 0.0
        lo, hi = bootstrap_ci(values)
        return {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}

    return {
        "mode": mode,
        "k": k,
        "split": queries[0].split if queries and queries[0].split else None,
        "queries": len(queries),
        "routes": route_totals,
        "degraded": sorted(degraded),
        "summary": {
            "recall": summarize("recall"),
            "mrr": summarize("mrr"),
            "ndcg": summarize("ndcg"),
        },
        "perQuery": per_query,
    }


def write_report(report: dict, out_dir: Path | None = None) -> Path:
    base = out_dir or (Path(__file__).resolve().parents[2] / "eval" / "reports")
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = base / f"{stamp}-{report['mode']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def print_summary(report: dict) -> None:
    s = report["summary"]
    print(f"模式 {report['mode']}  K={report['k']}  查询 {report['queries']} 条")
    if report.get("routes"):
        print("召回量 " + "  ".join(f"{k}={v}" for k, v in report["routes"].items()))
    for d in report.get("degraded", []):
        print(f"  ⚠ {d}")
    print(f"Recall@{report['k']}  {s['recall']['mean']:.3f} "
          f"[{s['recall']['ci95'][0]:.3f}, {s['recall']['ci95'][1]:.3f}]")
    print(f"MRR          {s['mrr']['mean']:.3f} "
          f"[{s['mrr']['ci95'][0]:.3f}, {s['mrr']['ci95'][1]:.3f}]")
    print(f"nDCG@{report['k']}    {s['ndcg']['mean']:.3f} "
          f"[{s['ndcg']['ci95'][0]:.3f}, {s['ndcg']['ci95'][1]:.3f}]")


def _main(argv: list[str]) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="agentcut eval retrieval")
    p.add_argument("--queries", required=True, help="查询 JSONL")
    p.add_argument("--mode", default="fusion", choices=MODES)
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--split", help="只跑某个 split")
    p.add_argument("--home", help="素材库 home（默认工作区 .agentcut）")
    p.add_argument("--out", help="报告目录（默认 eval/reports）")
    args = p.parse_args(argv)

    home = Path(args.home) if args.home else None
    queries = load_queries(args.queries, split=args.split)
    if not queries:
        print("没有可跑的查询", file=sys.stderr)
        return 1
    report = evaluate(queries, home, mode=args.mode, k=args.k)
    print_summary(report)
    path = write_report(report, Path(args.out) if args.out else None)
    print(f"\n报告 {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
