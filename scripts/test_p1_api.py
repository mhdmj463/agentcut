"""P1 后端支撑回归：时间线读取/保存、候选替换、diff 逐条合并、代理片、媒体读取。

    python scripts/test_p1_api.py

会真实调用 Concat 生成一条 480p 代理片。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from agentcut.server.app import create_app  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402

OUT_ROOT = Path(r"C:\Users\moyu\agentcut-test")
TERMINAL = {"done", "failed", "cancelled"}


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'✓' if ok else '✗'} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def wait_job(client: TestClient, job_id: str, timeout: float = 240.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in TERMINAL:
            return data
        time.sleep(0.5)
    raise SystemExit(f"任务超时：{job_id}")


def main() -> int:
    stamp = time.strftime("%H%M%S")
    settings = Settings(home=ROOT / ".agentcut", location=str(OUT_ROOT))
    client = TestClient(create_app(settings=settings))

    plan_path = ROOT / "examples" / "script" / "talk44_plan.json"
    query_path = ROOT / "examples" / "script" / "talk44_query.json"

    print("[1] 工程列表与时间线读取")
    projects = client.get("/api/projects").json()
    check("工程列表可读", "projects" in projects)
    check("已有工程", len(projects["projects"]) > 0)
    loaded = client.post("/api/timeline/load",
                         json={"path": str(plan_path)})
    check("IR 读取 200", loaded.status_code == 200, loaded.text)
    base = loaded.json()
    check("IR 有片段", len(base.get("clips", [])) > 0)

    print("[2] 候选替换（人工指定 shot）")
    rank = client.post("/api/script/rank", json={
        "path": str(query_path), "n": 8, "top": 3,
    })
    check("重排 200", rank.status_code == 200, rank.text)
    units = rank.json()["units"]
    by_unit = {(c.get("origin") or {}).get("unit"): c
               for c in base.get("clips", [])}
    target = None
    for u in units:
        current = by_unit.get(u["unitId"])
        for cand in u["candidates"]:
            if current is None or cand["shotId"] != current["origin"].get("shotId"):
                target = (u, cand)
                break
        if target:
            break
    check("找到不同候选", target is not None)
    first, candidate = target
    unit_id = first["unitId"]
    replaced = client.post("/api/projects/regen", json={
        "basePath": str(plan_path),
        "queryPath": str(query_path),
        "units": [unit_id],
        "shotId": candidate["shotId"],
        "force": True,
    })
    check("替换 200", replaced.status_code == 200, replaced.text)
    next_doc = replaced.json()["document"]
    clip = next(c for c in next_doc["clips"]
                if (c.get("origin") or {}).get("unit") == unit_id)
    check("替换命中指定 shot", clip["origin"]["shotId"] == candidate["shotId"])
    check("时间码未变",
          abs(float(clip["tlIn"]) - next(
              c["tlIn"] for c in base["clips"]
              if (c.get("origin") or {}).get("unit") == unit_id)) < 0.01)

    print("[3] diff 逐条接受/拒绝")
    import copy

    edited = copy.deepcopy(next_doc)
    target_clip = next(c for c in edited["clips"]
                       if (c.get("origin") or {}).get("unit") != unit_id)
    target_unit = target_clip["origin"]["unit"]
    old_out = float(target_clip["srcOut"])
    target_clip["srcOut"] = round(old_out - 0.5, 3)
    diff = client.post("/api/projects/diff", json={
        "aPath": str(plan_path), "b": edited,
    }).json()
    check("识别到改动", diff["summary"]["changes"] >= 1)
    change = next(c for c in diff["changes"] if c["unitId"] == target_unit)
    accepted = client.post("/api/timeline/merge-diff", json={
        "basePath": str(plan_path), "nextPlan": edited, "reject": [],
    })
    check("全部接受 200", accepted.status_code == 200, accepted.text)
    acc_clip = next(c for c in accepted.json()["plan"]["clips"]
                    if (c.get("origin") or {}).get("unit") == target_unit)
    check("接受后使用新出点",
          abs(float(acc_clip["srcOut"]) - (old_out - 0.5)) < 0.02)
    rejected = client.post("/api/timeline/merge-diff", json={
        "basePath": str(plan_path), "nextPlan": edited,
        "reject": [change["id"]],
    })
    check("拒绝 200", rejected.status_code == 200, rejected.text)
    merged = rejected.json()["plan"]
    check("拒绝后仍合法", len(merged["clips"]) > 0)
    base_clip = next(c for c in base["clips"]
                     if (c.get("origin") or {}).get("unit") == target_unit)
    rej_clip = next(c for c in merged["clips"]
                    if (c.get("origin") or {}).get("unit") == target_unit)
    check("拒绝后恢复原出点",
          abs(float(rej_clip["srcOut"]) - float(base_clip["srcOut"])) < 0.02)

    print("[4] 保存与重新加载")
    saved_path = ROOT / "examples" / "script" / f"_p1_merged_{stamp}.json"
    saved = client.post("/api/timeline/save",
                        json={"plan": merged, "path": str(saved_path)})
    check("保存 200", saved.status_code == 200, saved.text)
    check("文件存在", saved_path.is_file())
    reloaded = client.post("/api/timeline/load",
                           json={"path": str(saved_path)})
    check("重新加载 200", reloaded.status_code == 200)

    print("[5] 低码率代理片")
    demo = ROOT / "examples" / "demo.json"
    r = client.post("/api/projects/proxy", json={
        "path": str(demo), "width": 320, "fps": 12, "crf": 32,
        "name": f"p1-proxy-{stamp}",
    })
    check("proxy 接受任务", r.status_code == 200, r.text)
    job = wait_job(client, r.json()["id"])
    check("proxy 成功", job["status"] == "done", job.get("error") or "")
    proxy_out = Path(job["result"]["output"])
    check("代理片存在", proxy_out.is_file() and proxy_out.stat().st_size > 0)
    check("代理分辨率", job["result"]["width"] == 320)

    print("[6] 媒体与关键帧读取")
    hits = client.get("/api/library/search",
                      params={"q": "", "n": 1, "semantic": False}).json()["hits"]
    hit = hits[0]
    media = client.get("/api/media/stream", params={"path": hit["path"]},
                       headers={"Range": "bytes=0-1023"})
    check("媒体支持 Range", media.status_code in (200, 206), str(media.status_code))
    frame = client.get("/api/library/keyframe", params={"path": hit["keyframe"]})
    check("关键帧可读", frame.status_code == 200)
    denied = client.get("/api/media/stream",
                        params={"path": r"C:\Windows\notepad.exe"})
    check("未登记文件被拒绝", denied.status_code == 403, str(denied.status_code))

    if saved_path.is_file():
        saved_path.unlink()
    print("\nP1 后端支撑回归通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
