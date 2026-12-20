"""大工程分段导出回归（切段 / 切片 / 缓存 / 拼接）。

    python scripts/test_export_segments.py

不需要 Concat：切段计划、IR 切片、断点缓存都是纯逻辑；拼接用 PyAV 现场
合成的小视频验证。真实 Concat 全链路另由 AGENTCUT_E2E=1 开启（见文末）。

覆盖：
  1. 切段计划：总时长守恒、单段不超限、切点落在镜头边界；
  2. 切点避开跨切点的标题/字幕；
  3. IR 切片：源入出点换算（含变速）、时间平移、标题/字幕裁剪；
  4. 保守回退：关键帧/转场/变速曲线/overrides 不允许分段；
  5. 断点缓存：命中、失效、清理；
  6. 流拷贝拼接：多段时长累加、单段直接复制；
  7. 服务层与前端接线（静态检查）。
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut import export_segments  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def ir_doc(clips: list[tuple[float, float, float]], *,
           titles=None, captions=None, extra_clip=None,
           overrides=None, name="分段测试") -> dict:
    """clips 每项 (tl_in, src_in, src_out)；src 与 tl 分开便于测变速。"""
    raw_clips = []
    for i, (tl_in, src_in, src_out) in enumerate(clips):
        raw_clips.append({
            "id": f"c{i}", "media": "m1", "track": "t1",
            "srcIn": src_in, "srcOut": src_out, "tlIn": tl_in,
        })
    doc = {
        "irVersion": "2.0",
        "project": {"name": name, "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m1", "path": "C:/fake.mp4", "duration": 3600.0}],
        "tracks": [{"id": "t1", "kind": "video"}],
        "clips": raw_clips,
        "titles": titles or [],
        "captions": captions or [],
        "overrides": overrides or [],
    }
    if extra_clip:
        doc["clips"][0].update(extra_clip)
    return doc


def test_plan() -> None:
    print("\n[1] 切段计划")
    # 四个 5 秒镜头，总长 20 秒，每段最多 6 秒
    plan = V2Plan.from_dict(ir_doc([(0, 0, 5), (5, 5, 10),
                                    (10, 10, 15), (15, 15, 20)]))
    segs = export_segments.plan_segments(plan, 6.0)
    check("段数 = 4", len(segs) == 4, str(len(segs)))
    check("总时长守恒",
          abs(sum(s.duration for s in segs) - 20.0) < 1e-6,
          str([s.duration for s in segs]))
    check("每段不超限", all(s.duration <= 6.0 + 1e-6 for s in segs),
          str([s.duration for s in segs]))
    check("首尾对齐", segs[0].start == 0 and abs(segs[-1].end - 20) < 1e-6)
    check("切点落在镜头边界",
          [s.end for s in segs[:-1]] == [5.0, 10.0, 15.0],
          str([s.end for s in segs]))

    segs = export_segments.plan_segments(plan, 100.0)
    check("超限不切", len(segs) == 1 and segs[0].end == 20.0)
    segs = export_segments.plan_segments(plan, 0)
    check("limit=0 不分段", len(segs) == 1)


def test_title_guard() -> None:
    print("\n[2] 切点避开标题/字幕")
    plan = V2Plan.from_dict(ir_doc(
        [(0, 0, 20)],
        titles=[{"id": "ttl1", "text": "片头", "tlIn": 4.5, "tlOut": 7.5}],
        captions=[{"id": "cap1", "text": "一句话", "tlIn": 7.0, "tlOut": 8.0}],
    ))
    segs = export_segments.plan_segments(plan, 6.0)
    check("切点推到字幕之后", abs(segs[0].end - 8.0) < 1e-6,
          str([s.end for s in segs]))
    check("避开标题内部", all(
        not (4.5 < s.end < 7.5) for s in segs[:-1]), str([s.end for s in segs]))


def test_slice() -> None:
    print("\n[3] IR 切片")
    plan = V2Plan.from_dict(ir_doc(
        [(0, 0, 10), (10, 10, 20)],
        titles=[{"id": "ttl1", "text": "标题", "tlIn": 3.0, "tlOut": 12.0}],
        captions=[{"id": "cap1", "text": "字幕", "tlIn": 11.0, "tlOut": 13.0}],
    ))
    sub = export_segments.slice_plan(plan, export_segments.Segment(0, 5.0, 15.0))
    check("时间轴平移到 0", min(c.tl_in for c in sub.clips) == 0.0,
          str([c.tl_in for c in sub.clips]))
    first = [c for c in sub.clips if c.id == "c0"][0]
    check("跨切点片段源入点右移", abs(first.src_in - 5.0) < 1e-6,
          str(first.src_in))
    check("跨切点片段源出点保持", abs(first.src_out - 10.0) < 1e-6,
          str(first.src_out))
    check("第二段片段平移到 5s", abs(
        [c for c in sub.clips if c.id == "c1"][0].tl_in - 5.0) < 1e-6)
    check("切片总时长 = 段长",
          abs(sub.duration - 10.0) < 1e-6, str(sub.duration))
    check("标题被裁到段内",
          len(sub.titles) == 1 and abs(sub.titles[0].tl_in) < 1e-6
          and abs(sub.titles[0].tl_out - 7.0) < 1e-6,
          str([(t.tl_in, t.tl_out) for t in sub.titles]))
    check("字幕被裁到段内",
          len(sub.captions) == 1 and abs(sub.captions[0].tl_in - 6.0) < 1e-6
          and abs(sub.captions[0].tl_out - 8.0) < 1e-6,
          str([(c.tl_in, c.tl_out) for c in sub.captions]))

    # 变速：speed=2 的片段，切头 2 秒 → 源偏移 4 秒
    plan2 = V2Plan.from_dict(ir_doc([(0, 0, 20)]))
    plan2.clips[0].speed = 2.0
    sub2 = export_segments.slice_plan(plan2, export_segments.Segment(0, 2.0, 4.0))
    c = sub2.clips[0]
    check("变速片段源偏移按 speed 折算",
          abs(c.src_in - 4.0) < 1e-6 and abs(c.src_out - 8.0) < 1e-6,
          f"{c.src_in}..{c.src_out}")
    check("变速片段时长正确", abs(c.duration - 2.0) < 1e-6, str(c.duration))


def test_guards() -> None:
    print("\n[4] 保守回退与转场")
    ok, _ = export_segments.can_segment(V2Plan.from_dict(ir_doc([(0, 0, 10)])))
    check("普通 IR 允许分段", ok)
    for field, value, label in (
        ("keyframes", {"opacity": []}, "关键帧"),
        ("speed_curve", [{"at": 1.0, "speed": 2.0}], "变速曲线"),
        ("freeze_frames", [{"at": 1.0, "duration": 1.0}], "冻结帧"),
    ):
        plan = V2Plan.from_dict(ir_doc([(0, 0, 10)]))
        setattr(plan.clips[0], field, value)
        ok, why = export_segments.can_segment(plan)
        check(f"{label}回退整段", not ok and label in why, why)
    plan = V2Plan.from_dict(ir_doc([(0, 0, 10)]))
    plan.overrides = [{"clip": "c0"}]
    ok, why = export_segments.can_segment(plan)
    check("overrides 回退整段", not ok and "overrides" in why, why)

    # 转场不再触发回退，而是让切点避开转场区间
    plan = V2Plan.from_dict(ir_doc([(0, 0, 10)]))
    plan.clips[0].transition_out = {"type": "fade", "duration": 1.5}
    ok, why = export_segments.can_segment(plan)
    check("有转场仍允许分段", ok, why)


def test_transition_cut() -> None:
    print("\n[4b] 切点避开转场")
    plan = V2Plan.from_dict(ir_doc([(0, 0, 20)]))
    # 出场转场落在 8.0–9.0，目标切点 8.5 应被推到 9.0
    plan.clips[0].transition_out = {"type": "fade", "duration": 1.0}
    windows = export_segments._transition_windows(plan)
    check("转场区间计算正确", windows == [(19.0, 20.0)],
          str(windows))
    plan2 = V2Plan.from_dict(ir_doc([(0, 0, 9), (9, 9, 20)]))
    plan2.clips[0].transition_out = {"type": "fade", "duration": 1.0}
    segs = export_segments.plan_segments(plan2, 8.5)
    check("切点被推到转场之后", abs(segs[0].end - 9.0) < 1e-6,
          str([s.end for s in segs]))
    check("不切进转场内部",
          all(not (8.0 < s.end < 9.0) for s in segs[:-1]),
          str([s.end for s in segs]))

    # 切点若落在片段中间，被切掉一侧的转场应清零（避免半截转场）
    plan3 = V2Plan.from_dict(ir_doc([(0, 0, 20)]))
    plan3.clips[0].transition_in = {"type": "fade", "duration": 2.0}
    sub = export_segments.slice_plan(plan3, export_segments.Segment(0, 5.0, 15.0))
    check("切头后入场转场清零", sub.clips[0].transition_in is None,
          str(sub.clips[0].transition_in))
    sub2 = export_segments.slice_plan(plan3, export_segments.Segment(0, 0.0, 15.0))
    check("完整保留的转场不动",
          sub2.clips[0].transition_in == {"type": "fade", "duration": 2.0},
          str(sub2.clips[0].transition_in))


def test_cache() -> None:
    print("\n[5] 断点缓存")
    plan = V2Plan.from_dict(ir_doc([(0, 0, 10)]))
    segs = export_segments.plan_segments(plan, 5.0)
    encode = {"width": 1920, "height": 1080, "fps": 30, "codec": "h264"}
    with tempfile.TemporaryDirectory(prefix="agentcut-parts-") as tmp:
        folder = Path(tmp)
        key = export_segments.cache_key(plan, segs, encode)
        cache = export_segments.PartCache(folder, key)
        check("初始未完成", not cache.is_done(0, segs))
        part = cache.part_path(0, segs)
        part.write_bytes(b"x" * 2048)
        cache.mark_done(0, part, segs)
        check("标记后可复用", cache.is_done(0, segs))
        check("manifest 记录哈希",
              len(cache.data["segments"][0]["sha256"]) == 64)
        part.write_bytes(b"y" * 1024)          # 大小变了 → 视为坏段
        check("大小不符判为失效", not cache.is_done(0, segs))

        key2 = export_segments.cache_key(plan, segs,
                                        {**encode, "width": 1280})
        check("编码参数变化换缓存键", key2 != key)
        cache.mark_failed(1, "模拟失败")
        check("失败有记录", any(e.get("status") == "failed"
                          for e in cache.data["segments"]))
        cache.clear()
        check("清理后目录不存在", not cache.root.exists())


def _make_clip(path: Path, seconds: float, fps: int = 10,
               size: tuple[int, int] = (64, 48)) -> None:
    import av
    import numpy as np
    w, h = size
    container = av.open(str(path), "w")
    stream = container.add_stream("libx264", rate=fps)
    stream.width, stream.height = w, h
    stream.pix_fmt = "yuv420p"
    for i in range(int(seconds * fps)):
        arr = np.full((h, w, 3), (i * 8) % 255, dtype=np.uint8)
        frame = av.VideoFrame.from_ndarray(arr, format="rgb24")
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode():
        container.mux(packet)
    container.close()


def test_concat() -> None:
    print("\n[6] 流拷贝拼接")
    import av
    with tempfile.TemporaryDirectory(prefix="agentcut-concat-") as tmp:
        folder = Path(tmp)
        parts = []
        for i in range(3):
            p = folder / f"part-{i}.mp4"
            _make_clip(p, 1.0)
            parts.append(p)
        out = folder / "joined.mp4"
        export_segments.concat_parts(parts, out)
        check("产物存在且非空", out.is_file() and out.stat().st_size > 1000,
              str(out.stat().st_size if out.exists() else 0))
        with av.open(str(out)) as c:
            dur = float(c.duration) / av.time_base if c.duration else 0.0
        check("时长累加约 3 秒", 2.6 <= dur <= 3.4, f"{dur:.2f}s")
        frames = 0
        with av.open(str(out)) as c:
            for _ in c.decode(video=0):
                frames += 1
        check("帧数约 30", 26 <= frames <= 34, str(frames))

        single = folder / "single.mp4"
        export_segments.concat_parts([parts[0]], single)
        check("单段直接复制", single.is_file()
              and single.stat().st_size == parts[0].stat().st_size)


def test_parallel() -> None:
    print("\n[7] 并行渲染调度")
    import threading
    import time
    from types import SimpleNamespace

    from agentcut.services import timeline as timeline_service

    plan = V2Plan.from_dict(ir_doc([(0, 0, 10)]))
    segs = export_segments.plan_segments(plan, 2.5)
    check("切成 4 段", len(segs) == 4, str(len(segs)))

    class Tracker:
        def __init__(self):
            self.lock = threading.Lock()
            self.active = 0
            self.peak = 0

    def make_adapter(tracker: Tracker, delay: float = 0.08):
        class FakeAdapter:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def export(self, folder, out, width=None, height=None, fps=None,
                       progress=None):
                with tracker.lock:
                    tracker.active += 1
                    tracker.peak = max(tracker.peak, tracker.active)
                try:
                    time.sleep(delay)
                    Path(out).parent.mkdir(parents=True, exist_ok=True)
                    Path(out).write_bytes(b"part" * 100)
                    if progress:
                        progress({"fraction": 1.0})
                finally:
                    with tracker.lock:
                        tracker.active -= 1
                return str(out)

        return FakeAdapter()

    old_build = timeline_service.executor_build
    old_concat = export_segments.concat_parts
    timeline_service.executor_build = lambda a, p, location=None, name=None, \
        export=False: SimpleNamespace(ok=True, folder=str(location),
                                      issues=[])
    export_segments.concat_parts = lambda parts, out, log=None: (
        Path(out).write_bytes(b"joined" * 100) or str(out))
    try:
        for workers, expect in ((2, 2), (1, 1)):
            tracker = Tracker()
            with tempfile.TemporaryDirectory(prefix="agentcut-par-") as tmp:
                folder = Path(tmp)
                settings = SimpleNamespace(
                    adapter=lambda t=tracker: make_adapter(t))
                out = folder / "out.mp4"
                logs = []

                def log(msg, progress=None, _logs=logs):
                    _logs.append((msg, progress))

                res = timeline_service._export_segmented(
                    make_adapter(tracker), folder, plan, str(out),
                    64, 48, 10, 2.5, resume=True, keep_parts=True,
                    log=log, settings=settings, workers=workers)
                check(f"workers={workers} 段数正确", res["segments"] == 4,
                      str(res["segments"]))
                check(f"workers={workers} 成片存在", out.is_file())
                check(f"workers={workers} 并发峰值 {expect}",
                      tracker.peak >= expect, str(tracker.peak))
                check(f"workers={workers} 缓存 4 段",
                      len(list((folder / ".export-cache").rglob("part-*.mp4")))
                      == 4)
                values = [p for _, p in logs if isinstance(p, (int, float))]
                check(f"workers={workers} 进度不倒退",
                      all(b >= a - 1e-9 for a, b in zip(values, values[1:])),
                      str(values))

        # 全命中缓存时不再启动渲染
        tracker = Tracker()
        with tempfile.TemporaryDirectory(prefix="agentcut-par2-") as tmp:
            folder = Path(tmp)
            settings = SimpleNamespace(adapter=lambda: make_adapter(tracker))
            timeline_service._export_segmented(
                make_adapter(Tracker()), folder, plan, str(folder / "out.mp4"),
                64, 48, 10, 2.5, resume=True, keep_parts=True,
                log=lambda *a, **k: None, settings=settings, workers=2)
            tracker.peak = 0          # 只看第二次是否起了新渲染
            res2 = timeline_service._export_segmented(
                make_adapter(Tracker()), folder, plan, str(folder / "out.mp4"),
                64, 48, 10, 2.5, resume=True, keep_parts=True,
                log=lambda *a, **k: None, settings=settings, workers=2)
            check("重跑全部命中缓存", res2["resumed"] == 4, str(res2["resumed"]))
            check("命中缓存时不起新进程", tracker.peak == 0, str(tracker.peak))
    finally:
        timeline_service.executor_build = old_build
        export_segments.concat_parts = old_concat


def test_wiring() -> None:
    print("\n[8] 服务层与前端接线")
    timeline = (ROOT / "agentcut" / "services" / "timeline.py").read_text(
        encoding="utf-8")
    check("导出支持 segment_sec", "segment_sec" in timeline)
    check("导出支持 resume", "resume" in timeline)
    check("导出支持 workers", "workers" in timeline)
    check("自动阈值 10 分钟", "AUTO_SEGMENT_AFTER = 600.0" in timeline)
    check("默认段长 5 分钟", "DEFAULT_SEGMENT_SEC = 300.0" in timeline)
    check("并行用线程池", "ThreadPoolExecutor" in timeline)
    app = (ROOT / "agentcut" / "server" / "app.py").read_text(encoding="utf-8")
    check("API 暴露 segment_sec", "segment_sec: float | None = None" in app)
    check("API 暴露 resume", "resume: bool = True" in app)
    check("API 暴露 workers", "workers: int = 1" in app)
    view = (ROOT / "web" / "src" / "views" / "ExportView.tsx").read_text(
        encoding="utf-8")
    check("导出页有分段开关", "大工程分段导出" in view)
    check("导出页传 segmentSec", "segmentSec: segmented ? undefined : 0" in view)
    check("导出页有并行段数", "并行段数" in view)


def test_e2e() -> None:
    """真实 Concat 全链路：仅在 AGENTCUT_E2E=1 时跑（CI 无 Concat）。"""
    print("\n[9] 真实 Concat 全链路（AGENTCUT_E2E=1 才跑）")
    if os.environ.get("AGENTCUT_E2E") != "1":
        print("  - 跳过（未设置 AGENTCUT_E2E=1）")
        return
    from agentcut.adapter import StdioAdapter
    from agentcut.executor import build as executor_build
    from agentcut.services import timeline as timeline_service
    from agentcut.services.config import Settings

    concat_bin = os.environ.get("CONCAT_BIN", r"D:\Programs\Concat\concat.exe")
    check("Concat 可执行文件存在", Path(concat_bin).is_file(), concat_bin)
    with tempfile.TemporaryDirectory(prefix="agentcut-e2e-") as tmp:
        root = Path(tmp)
        media = []
        for i in range(2):
            p = root / f"src{i}.mp4"
            _make_clip(p, 2.0)
            media.append(p)
        doc = {
            "irVersion": "2.0",
            "project": {"name": "e2e", "fps": 10, "width": 64, "height": 48},
            "media": [{"id": f"m{i}", "path": str(p), "duration": 2.0}
                      for i, p in enumerate(media)],
            "tracks": [{"id": "t1", "kind": "video"}],
            "clips": [
                {"id": "c0", "media": "m0", "track": "t1",
                 "srcIn": 0.0, "srcOut": 2.0, "tlIn": 0.0},
                {"id": "c1", "media": "m1", "track": "t1",
                 "srcIn": 0.0, "srcOut": 2.0, "tlIn": 2.0},
            ],
        }
        plan = V2Plan.from_dict(doc)
        settings = Settings(home=root / "home", location=str(root / "projects"),
                            concat_bin=concat_bin)
        a = StdioAdapter(concat_bin)
        with a:
            built = executor_build(a, plan, location=str(root / "projects"),
                                   name="e2e", export=False)
            a.save(built.folder)
        out = root / "segmented.mp4"
        logs: list[str] = []
        res = timeline_service.export(
            settings, built.folder, output=str(out), width=64, height=48,
            fps=10, segment_sec=1.5, keep_parts=True,
            log=lambda m, progress=None: logs.append(str(m)))
        check("分段导出成功", Path(res["output"]).is_file(), res.get("output"))
        check("确实切了多段", res["segments"] >= 2, str(res["segments"]))
        import av
        with av.open(str(out)) as c:
            dur = float(c.duration) / av.time_base if c.duration else 0.0
        check("成片时长约 4 秒", 3.5 <= dur <= 4.5, f"{dur:.2f}s")
        res2 = timeline_service.export(
            settings, built.folder, output=str(out), width=64, height=48,
            fps=10, segment_sec=1.5,
            log=lambda m, progress=None: None)
        check("重跑命中全部缓存", res2["resumed"] == res2["segments"],
              str(res2))

        # 真实 Concat 能否并发多实例：失败不判测试失败，只记录限制
        try:
            res3 = timeline_service.export(
                settings, built.folder, output=str(out), width=64, height=48,
                fps=10, segment_sec=1.5, workers=2, resume=False,
                log=lambda m, progress=None: None)
            check("并行 2 段导出成功", Path(res3["output"]).is_file())
            check("并行段数一致", res3["segments"] >= 2, str(res3["segments"]))
        except Exception as exc:  # noqa: BLE001
            print(f"  - 并行 Concat 失败（记为限制）：{type(exc).__name__}: {exc}")


def main() -> None:
    test_plan()
    test_title_guard()
    test_slice()
    test_guards()
    test_transition_cut()
    test_cache()
    test_concat()
    test_parallel()
    test_wiring()
    test_e2e()
    print("\n全部通过。")


if __name__ == "__main__":
    main()

