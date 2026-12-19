"""IR v2 执行路径回归：不做真实 Concat 调用，用内存 Adapter 记录工具调用。

    python scripts/test_v2_executor.py

覆盖：transform、关键帧、opacity、transitionIn/Out、蒙版、防抖、
未映射能力 warnings，以及 v1 工程仍走原路径。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut import migrate as migrate_mod  # noqa: E402
from agentcut.adapter import Adapter  # noqa: E402
from agentcut.adapter_v2 import V2AdapterMixin  # noqa: E402
from agentcut.executor_v2 import build_v2  # noqa: E402
from agentcut.ir import Plan  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402

GOLDEN = ROOT / "eval" / "golden"
DEMO = ROOT / "examples" / "demo.json"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


class FakeAdapter(V2AdapterMixin, Adapter):
    """最小内存实现：维护一条视频时间线，够 executor/verify 使用。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.project_calls: list[dict] = []
        self.export_calls: list[dict] = []
        self._track = 0
        self._media = 0
        self._clip = 0
        self._caption = 0
        self._clips: dict[str, dict] = {}

    def create_project(self, location: str, name: str, fps: int = 30,
                       width: int = 1920, height: int = 1080,
                       color_space: str = "sdr") -> str:
        self.project_calls.append({
            "location": location, "name": name, "fps": fps,
            "width": width, "height": height, "color_space": color_space,
        })
        return f"{location}/{name}"

    def export(self, folder: str, output: str, **kwargs) -> str:
        self.export_calls.append({"folder": folder, "output": output, **kwargs})
        return output

    def call(self, tool: str, args: dict) -> dict:
        self.calls.append((tool, args))
        if tool == "track_add":
            self._track += 1
            return {"createdId": f"t_{self._track}"}
        if tool == "media_import":
            self._media += 1
            return {"createdId": f"m_{self._media}"}
        if tool == "clip_add":
            self._clip += 1
            cid = f"c_{self._clip}"
            self._clips[cid] = {
                "id": cid, "kind": "video", "track": args["trackId"],
                "start": float(args["start"]), "duration": 100.0, "speed": 1.0,
            }
            return {"createdId": cid}
        if tool == "clip_trim":
            clip = self._clips[args["clipId"]]
            delta = float(args["delta"])
            if args["edge"] == "start":
                clip["start"] += delta
                clip["duration"] -= delta
            else:
                clip["duration"] += delta
            return {}
        if tool == "clips_move":
            move = args["moves"][0]
            self._clips[move["clipId"]]["start"] = float(move["start"])
            return {}
        if tool == "clip_speed":
            clip = self._clips[args["clipId"]]
            clip["duration"] /= float(args["speed"])
            clip["speed"] = float(args["speed"])
            return {}
        if tool == "timeline_read":
            clips = list(self._clips.values())
            total = max((c["start"] + c["duration"] for c in clips), default=0.0)
            return {"project": {}, "timeline": {"clips": clips,
                                                "duration": total}}
        if tool == "title_add":
            return {"createdId": "ttl_1"}
        if tool == "captions_add":
            for entry in args.get("captions", []):
                self._caption += 1
                cid = f"cap_{self._caption}"
                self._clips[cid] = {
                    "id": cid, "kind": "text",
                    "start": float(entry["start"]),
                    "duration": float(entry["end"]) - float(entry["start"]),
                    "text": entry["text"],
                }
            return {}
        if tool == "effects_list":
            return {"data": [
                {"id": "concat.dissolve", "name": "Dissolve",
                 "kind": "transition", "params": []},
                {"id": "concat.gaussian-blur", "name": "Gaussian Blur",
                 "kind": "effect",
                 "params": [{"key": "radius", "min": 1.0, "max": 50.0}]},
            ]}
        if tool == "effect_layer_add":
            return {"createdId": "el_1"}
        if tool == "preview_frame":
            return {"output": args.get("output")}
        if tool == "media_probe":
            return {
                "path": args["path"], "kind": "image", "duration": None,
                "video": {"width": 320, "height": 180, "frameRate": 30.0,
                          "frameRateFraction": "30/1", "codec": "png"},
            }
        if tool == "edit_apply" and args.get("command", {}).get("op") == "freezeFrame":
            command = args["command"]
            clip = self._clips[command["clipId"]]
            duration = float(command["duration"])
            time = float(command["time"])
            clip["duration"] += duration
            for other in self._clips.values():
                if (other is not clip and other.get("kind") == "video"
                        and float(other["start"]) >= time):
                    other["start"] += duration
            return {}
        return {}

    def tools(self) -> list[tuple[str, dict]]:
        return self.calls

    def calls_of(self, tool: str) -> list[dict]:
        return [args for name, args in self.calls if name == tool]


def test_keyframes_transition() -> None:
    print("\n[1] 关键帧 / 转场 / transform / opacity")
    plan = V2Plan.load(GOLDEN / "keyframes-transition" / "plan.json")
    adapter = FakeAdapter()
    result = build_v2(adapter, plan, location="tmp", name="v2-test", export=False)

    check("构建校验通过", result.ok, str(result.issues))
    transforms = adapter.calls_of("clip_transform")
    check("只对非单位 transform 调用一次",
          len(transforms) == 1 and transforms[0]["clipId"] == "c_2",
          str(transforms))
    check("transform 参数正确",
          transforms and transforms[0].get("scale") == 0.6
          and transforms[0].get("offsetX") == 0.2)

    keys = adapter.calls_of("keyframe_set")
    check("关键帧落键 4 次（scale×2 + opacity×2）",
          len(keys) == 4 and {k["property"] for k in keys} == {"scale", "opacity"},
          str(keys))

    updates = adapter.calls_of("clip_update")
    opacity = [u for u in updates if "opacity" in u["patch"]]
    check("opacity 通过 clip_update",
          len(opacity) == 1 and opacity[0]["clipId"] == "c_2"
          and abs(opacity[0]["patch"]["opacity"] - 0.9) < 1e-6, str(updates))
    transition = [u for u in updates if "transitionIn" in u["patch"]]
    check("transitionIn 通过 clip_update",
          len(transition) == 1 and transition[0]["clipId"] == "c_3"
          and transition[0]["patch"]["transitionIn"]["id"] == "concat.dissolve",
          str(updates))

    layers = adapter.calls_of("effect_layer_add")
    check("效果图层已添加",
          len(layers) == 1
          and layers[0]["effectId"] == "concat.gaussian-blur"
          and layers[0]["duration"] == 4.0, str(layers))
    effect_keys = adapter.calls_of("effect_key_set")
    check("效果参数落键 2 次",
          len(effect_keys) == 2
          and {k["value"] for k in effect_keys} == {3.0}, str(effect_keys))

    joined = " ".join(result.warnings)
    check("效果/速度曲线不再告警",
          "effects" not in joined and "speedCurve" not in joined, joined)

    curves = [args["command"] for name, args in adapter.tools()
              if name == "edit_apply"
              and args["command"].get("op") == "setClipSpeedCurve"]
    check("speedCurve 通过 edit_apply",
          len(curves) == 1 and curves[0]["clipId"] == "c_3"
          and [p["speed"] for p in curves[0]["curve"]] == [1.0, 2.0],
          str(curves))


def test_masks_stabilize_and_transition_out() -> None:
    print("\n[2] 蒙版 / 防抖 / transitionOut")
    doc = {
        "irVersion": "2.0",
        "project": {"name": "t", "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m", "path": "m.mp4", "duration": 20.0}],
        "tracks": [{"id": "t_v", "kind": "video"}],
        "clips": [
            {
                "id": "c_001", "media": "m", "track": "t_v",
                "srcIn": 0.0, "srcOut": 4.0, "tlIn": 0.0,
                "transitionOut": {"type": "crossfade", "duration": 0.3},
                "masks": [{"mode": "add", "x": 0.1}],
                "stabilize": {"smoothness": 0.6},
            },
            {
                "id": "c_002", "media": "m", "track": "t_v",
                "srcIn": 4.0, "srcOut": 8.0, "tlIn": 4.0,
            },
        ],
    }
    plan = V2Plan.from_dict(doc)
    adapter = FakeAdapter()
    result = build_v2(adapter, plan, location="tmp", export=False)

    check("构建校验通过", result.ok, str(result.issues))
    masks = adapter.calls_of("clip_masks")
    check("蒙版传给 clip_masks",
          len(masks) == 1 and masks[0]["clipId"] == "c_1"
          and masks[0]["masks"], str(masks))
    stabilizes = adapter.calls_of("clip_stabilize")
    check("防抖传给 clip_stabilize",
          len(stabilizes) == 1
          and stabilizes[0]["stabilize"] == {"smoothness": 0.6}, str(stabilizes))
    out = [u for u in adapter.calls_of("clip_update")
           if "transitionIn" in u["patch"]]
    check("transitionOut 落到下一段 transitionIn",
          len(out) == 1 and out[0]["clipId"] == "c_2"
          and out[0]["patch"]["transitionIn"]["duration"] == 0.3
          and out[0]["patch"]["transitionIn"]["id"] == "concat.dissolve",
          str(out))


def test_track_flags() -> None:
    print("\n[3] 轨道静音 / 隐藏")
    doc = {
        "irVersion": "2.0",
        "project": {"name": "t", "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m", "path": "m.mp4", "duration": 20.0}],
        "tracks": [
            {"id": "t_v", "kind": "video", "muted": True,
             "volume": 0.5, "opacity": 0.8},
            {"id": "t_a", "kind": "audio", "hidden": True},
        ],
        "clips": [{
            "id": "c_001", "media": "m", "track": "t_v",
            "srcIn": 0.0, "srcOut": 4.0, "tlIn": 0.0,
            "volume": 0.8, "opacity": 0.9,
            "keyframes": {"volume": [{"at": 0.0, "value": 1.0}]},
        }],
    }
    adapter = FakeAdapter()
    result = build_v2(adapter, V2Plan.from_dict(doc), location="tmp",
                      export=False)
    check("构建校验通过", result.ok, str(result.issues))
    flags = [args["command"] for name, args in adapter.tools()
             if name == "edit_apply"
             and args["command"].get("op") == "setTrackFlag"]
    check("静音写入 muted", {"op": "setTrackFlag", "trackId": "t_1",
                              "flag": "muted", "value": True} in flags,
          str(flags))
    check("隐藏写入 visible=false", {"op": "setTrackFlag", "trackId": "t_2",
                                     "flag": "visible", "value": False} in flags,
          str(flags))

    patch = adapter.calls_of("clip_update")[0]["patch"]
    check("轨道音量/透明度乘到片段",
          abs(patch["volume"] - 0.4) < 1e-6
          and abs(patch["opacity"] - 0.72) < 1e-6, str(patch))
    keys = adapter.calls_of("keyframe_set")
    check("音量关键帧乘轨道音量",
          len(keys) == 1 and abs(keys[0]["value"] - 0.5) < 1e-6, str(keys))


def test_word_highlight() -> None:
    print("\n[4] 字幕逐词高亮")
    plan = V2Plan.load(GOLDEN / "captions-words" / "plan.json")
    adapter = FakeAdapter()
    result = build_v2(adapter, plan, location="tmp", export=False)
    check("构建校验通过", result.ok, str(result.issues))

    captions = adapter.calls_of("captions_add")
    check("每个词一条字幕",
          len(captions) == 1 and len(captions[0]["captions"]) == 3
          and all(e["text"] == "今天聊聊剪辑"
                  for e in captions[0]["captions"]),
          str(captions))

    styles = adapter.calls_of("title_style_words")
    check("逐词字符区间正确",
          [(s["start"], s["end"]) for s in styles] == [(0, 2), (2, 4), (4, 6)],
          str(styles))
    check("使用高亮样式",
          all(s["patch"]["color"] == "#FFD400" for s in styles), str(styles))
    check("没有逐词告警",
          not any("字幕词" in w for w in result.warnings), str(result.warnings))


def test_v1_path() -> None:
    print("\n[5] v1 工程不触发 v2 工具")
    plan = Plan.load(DEMO)
    adapter = FakeAdapter()
    result = build_v2(adapter, plan, location="tmp", export=False)
    check("v1 构建校验通过", result.ok, str(result.issues))
    used = {name for name, _ in adapter.tools()}
    check("没有 v2 扩展调用",
          not (used & {"clip_transform", "keyframe_set", "clip_masks",
                       "clip_stabilize", "clip_update", "edit_apply",
                       "effect_layer_add", "effect_key_set"}), str(sorted(used)))
    check("v1 没有额外 warnings", result.warnings == [], str(result.warnings))


def test_migrate_cli() -> None:
    print("\n[6] 迁移 CLI")
    src = GOLDEN / "vertical-talk" / "plan.v1.json"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "plan.v2.json"
        code = migrate_mod.main([str(src), "--out", str(out)])
        check("CLI 返回 0", code == 0)
        check("输出文件存在", out.is_file())
        doc = json.loads(out.read_text(encoding="utf-8"))
        check("输出是 v2", doc["irVersion"] == "2.0")
        check("--check 可识别 v1",
              migrate_mod.main([str(src), "--check"]) == 0)


def test_caption_preset() -> None:
    print("\n[7] captionStyle 预设名")
    plan = V2Plan.load(GOLDEN / "captions-words" / "plan.json")
    adapter = FakeAdapter()
    result = build_v2(adapter, plan, location="tmp", export=False)

    check("构建校验通过", result.ok, str(result.issues))
    styles = [args.get("style") for args in adapter.calls_of("captions_add")]
    check("vlog 预设解析为 TextStyle",
          styles and styles[0]
          and styles[0].get("fontWeight") == 800
          and styles[0].get("color") == "#FFE9B0", str(styles))
    check("不再出现预设未识别告警",
          not any("预设" in w for w in result.warnings), str(result.warnings))


def test_render_and_color() -> None:
    print("\n[8] 色彩管理与导出参数")
    doc = {
        "irVersion": "2.0",
        "project": {"name": "t", "fps": 30, "width": 1920, "height": 1080,
                    "colorSpace": "pq"},
        "media": [{"id": "m", "path": "m.mp4", "duration": 20.0}],
        "tracks": [{"id": "t_v", "kind": "video"}],
        "clips": [{
            "id": "c_001", "media": "m", "track": "t_v",
            "srcIn": 0.0, "srcOut": 4.0, "tlIn": 0.0,
        }],
        "render": {"codec": "hevc", "crf": 18, "preset": "slow",
                   "hdr": True, "hardware": "nvenc"},
    }
    adapter = FakeAdapter()
    result = build_v2(adapter, V2Plan.from_dict(doc), location="tmp",
                      export=True)
    check("构建校验通过", result.ok, str(result.issues))
    check("colorSpace 传给 project_create",
          adapter.project_calls[0]["color_space"] == "pq",
          str(adapter.project_calls))
    exported = adapter.export_calls[0]
    check("preset / hdr / codec / crf 传给 export_start",
          exported.get("preset") == "slow" and exported.get("hdr") is True
          and exported.get("codec") == "hevc" and exported.get("crf") == 18,
          str(exported))
    joined = " ".join(result.warnings)
    check("硬件编码器仍显式告警", "hardware" in joined, joined)
    check("preset/hdr 不再告警",
          "render.preset" not in joined and "render.hdr" not in joined, joined)


def test_freeze_frames() -> None:
    print("\n[9] 冻结帧")
    doc = {
        "irVersion": "2.0",
        "project": {"name": "t", "fps": 30, "width": 1920, "height": 1080},
        "media": [{"id": "m", "path": "m.mp4", "duration": 20.0}],
        "tracks": [{"id": "t_v", "kind": "video"}],
        "clips": [{
            "id": "c_001", "media": "m", "track": "t_v",
            "srcIn": 0.0, "srcOut": 6.0, "tlIn": 0.0,
            "freezeFrames": [
                {"at": 2.0, "duration": 1.5},
                {"at": 4.0, "duration": 0.5},
            ],
        }],
    }
    adapter = FakeAdapter()
    result = build_v2(adapter, V2Plan.from_dict(doc), location="tmp",
                      export=False)
    check("构建校验通过", result.ok, str(result.issues))
    commands = [args["command"] for name, args in adapter.tools()
                if name == "edit_apply"
                and args["command"].get("op") == "freezeFrame"]
    check("按时间倒序插入冻结帧",
          [(c["time"], c["duration"]) for c in commands]
          == [(4.0, 0.5), (2.0, 1.5)], str(commands))
    check("冻结帧携带探测过的静帧素材",
          all(c.get("still", {}).get("kind") == "image"
              and c["still"].get("width") == 320 for c in commands), str(commands))
    check("每个冻结帧先截取静帧",
          len(adapter.calls_of("preview_frame")) == 2
          and len(adapter.calls_of("media_probe")) == 2,
          str(adapter.calls_of("preview_frame")))
    check("期望时长包含冻结帧",
          abs(result.expected_duration - 8.0) < 1e-6,
          str(result.expected_duration))


def main() -> None:
    test_keyframes_transition()
    test_masks_stabilize_and_transition_out()
    test_track_flags()
    test_word_highlight()
    test_v1_path()
    test_migrate_cli()
    test_caption_preset()
    test_render_and_color()
    test_freeze_frames()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
