"""在真实 Concat 上验证 IR v2 构建：同一 IR 连续两次构建。

    python scripts/verify_v2_concat.py --media <视频文件>

检查：
  · build_v2 无 issues，记录 warnings；
  · 两次构建的归一化时间线一致；
  · 两次成片的 SHA-256 / 大小（NVENC 可能非逐字节确定，哈希不一致只报告）。
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.adapter import StdioAdapter  # noqa: E402
from agentcut.adapter_v2 import V2AdapterMixin  # noqa: E402
from agentcut.executor_v2 import build_v2  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402


class V2StdioAdapter(V2AdapterMixin, StdioAdapter):
    pass


def make_plan(media: str) -> V2Plan:
    doc = {
        "irVersion": "2.0",
        "project": {
            "name": "verify-v2", "fps": 30, "width": 640, "height": 360,
            "colorSpace": "sdr", "audioSampleRate": 48000,
        },
        "media": [{
            "id": "m1", "path": media, "duration": 15.0,
            "width": 640, "height": 360, "fps": 30, "hasAudio": True,
        }],
        "tracks": [{"id": "v1", "kind": "video",
                    "volume": 0.5, "opacity": 0.9}],
        "clips": [
            {
                "id": "c_001", "media": "m1", "track": "v1",
                "srcIn": 0.0, "srcOut": 3.0, "tlIn": 0.0,
                "transform": {"scale": 1.1},
                "opacity": 0.9,
                "keyframes": {
                    "opacity": [
                        {"at": 0.0, "value": 0.5},
                        {"at": 0.2, "value": 1.0},
                    ],
                },
                "effects": [
                    {"type": "mono"},
                ],
            },
            {
                "id": "c_002", "media": "m1", "track": "v1",
                "srcIn": 4.0, "srcOut": 7.0, "tlIn": 3.0,
                "transitionIn": {"type": "crossfade", "duration": 0.3},
                "freezeFrames": [{"at": 4.5, "duration": 0.8}],
            },
        ],
        "titles": [],
        "captions": [
            {
                "id": "cap_001", "text": "今天聊聊剪辑",
                "tlIn": 0.2, "tlOut": 2.1,
                "words": [
                    {"text": "今天", "tlIn": 0.2, "tlOut": 0.55},
                    {"text": "聊聊", "tlIn": 0.55, "tlOut": 0.95},
                    {"text": "剪辑", "tlIn": 0.95, "tlOut": 1.4},
                ],
            },
        ],
        "captionStyle": {"offsetY": 0.35},
        "markers": [],
        "render": {"codec": "h264", "crf": 28, "preset": "ultrafast"},
        "overrides": [],
    }
    return V2Plan.from_dict(doc)


def normalize(summary: dict) -> tuple:
    clips = [c for c in summary.get("timeline", {}).get("clips", [])
             if c.get("kind") == "video"]
    rows = sorted(
        (round(float(c.get("start", 0)), 3),
         round(float(c.get("end", 0)), 3),
         round(float(c.get("duration", 0)), 3),
         round(float(c.get("speed", 1)), 3))
        for c in clips
    )
    total = round(float(summary.get("timeline", {}).get("duration", 0)), 3)
    return rows, total


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", required=True)
    parser.add_argument("--concat", default=r"D:\Programs\Concat\concat.exe")
    parser.add_argument("--location", default=str(Path.home() / "agentcut-test"))
    args = parser.parse_args()

    media = str(Path(args.media).resolve())
    if not Path(media).is_file():
        print(f"素材不存在：{media}")
        return 1

    plan = make_plan(media)
    plan.validate()
    stamp = datetime.datetime.now().strftime("%H%M%S")
    results = []
    timelines = []
    failures = []

    with V2StdioAdapter(args.concat) as adapter:
        for tag in ("a", "b"):
            name = f"verify-v2-{tag}-{stamp}"
            result = build_v2(adapter, plan, location=args.location,
                              name=name, export=True, crf=28)
            results.append(result)
            if result.issues:
                failures.append(f"{name} issues: {result.issues}")
            summary = adapter.read(result.folder)
            timelines.append(normalize(summary))
            texts = [c for c in summary.get("timeline", {}).get("clips", [])
                     if c.get("kind") not in ("video", "audio", "layer",
                                              "effect")]
            styled = [c for c in texts if c.get("textRuns")]
            print(f"[{tag}] {result.folder}")
            print(f"    warnings: {result.warnings or '无'}")
            print(f"    text clips: {len(texts)}, textRuns: {len(styled)}")
            print(f"    output:   {result.output}")
            if len(styled) < 3:
                failures.append(
                    f"{name} 逐词高亮未落到 textRuns（{len(styled)}/3）")

    if timelines[0] != timelines[1]:
        failures.append(f"归一化时间线不一致：{timelines[0]} != {timelines[1]}")
    else:
        print(f"时间线一致：{timelines[0]}")

    outs = [r.output for r in results]
    if all(outs):
        for tag, out in zip("ab", outs):
            size = Path(out).stat().st_size
            print(f"[{tag}] {Path(out).name} {size} bytes sha256={sha256(out)}")
        if sha256(outs[0]) == sha256(outs[1]):
            print("成片哈希一致")
        else:
            print("成片哈希不一致（NVENC 可能非逐字节确定，记录为观察项）")
    else:
        failures.append("至少一次导出没有产物")

    if failures:
        print("\n失败：")
        for item in failures:
            print(f"  ✗ {item}")
        return 1
    print("\n真实 Concat 验证通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
