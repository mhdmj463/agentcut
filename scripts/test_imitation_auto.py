"""E13-5 零基础一键全自动回归测试。

    python scripts/test_imitation_auto.py

覆盖：默认时长策略、字幕生成与样式跟随、自检各项、字幕修复、
服务层一键管线（假 Adapter + 假检索器）与交付目录。

不依赖 ASR、真实素材库、ffmpeg 或真实 Concat。
"""

from __future__ import annotations

import copy
import json
import math
import struct
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut import rank  # noqa: E402
from agentcut.imitation import build_imitation, map_variant  # noqa: E402
from agentcut.imitation.auto import (  # noqa: E402
    CAPTION_MAX_CHARS, attach_captions, caption_style, default_duration,
)
from agentcut.imitation.check import repair, run_checks  # noqa: E402
from agentcut.ir_v2 import V2Plan  # noqa: E402
from agentcut.eval.imitation import evaluate_auto  # noqa: E402
from agentcut.eval.runtime import QualityPolicy, evaluate_runtime  # noqa: E402
from agentcut.library import music as music_lib  # noqa: E402
from agentcut.library import search  # noqa: E402
from agentcut.services import auto as auto_service  # noqa: E402
from agentcut.services.config import Settings  # noqa: E402
from scripts.test_imitation import load_profile  # noqa: E402
from scripts.test_v2_executor import FakeAdapter  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


class FileRetriever:
    """按 unitId 返回唯一镜头，并把素材落到临时目录。"""

    def __init__(self, base: Path, duration: float = 6.0):
        self.base = base
        self.base.mkdir(parents=True, exist_ok=True)
        self.duration = duration
        self._next = 0

    def __call__(self, q, project, used_shots, used_media, top):
        self._next += 1
        sid = self._next
        path = self.base / f"clip{sid}.mp4"
        path.write_bytes(b"\x00" * 2048)
        hit = search.ShotHit(
            media_id=1000 + sid, shot_id=sid, path=str(path),
            basename=path.name, t_in=0.0, t_out=self.duration,
            duration=self.duration, keyframe=None, transcript="",
            score=0.9, scores={"text": 0.9, "visual": 0.8},
        )
        meta = {"shot_size": q["shotSize"], "quality": 0.9,
                "width": project["width"], "height": project["height"],
                "license": "owned"}
        return [rank.RankedShot(hit, 0.9,
                                {"semantic": 0.9, "visual": 0.8}, meta)]


class AutoAdapter(FakeAdapter):
    """在 FakeAdapter 上补 export 与轨道类型，供音频轨校验。"""

    def __init__(self, track_kinds=None):
        super().__init__()
        self._expected_kinds = list(track_kinds or [])
        self._track_kind: dict[str, str] = {}
        self._track_order = 0

    def add_track(self, folder: str, bottom: bool = True) -> str:
        tid = super().add_track(folder, bottom)
        kind = (self._expected_kinds[self._track_order]
                if self._track_order < len(self._expected_kinds)
                else "video")
        self._track_kind[tid] = kind
        self._track_order += 1
        return tid

    def clip_add(self, folder: str, media_id: str, track_id: str,
                 start_sec: float, ripple: bool = False) -> str:
        cid = super().clip_add(folder, media_id, track_id, start_sec, ripple)
        self._clips[cid]["kind"] = self._track_kind.get(track_id, "video")
        return cid

    def export(self, folder: str, output: str, **kwargs) -> str:
        self.export_calls.append({"folder": folder, "output": output})
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-mp4")
        return output


def make_wav(path: Path, seconds: float = 3.0,
             rate: int = 8000) -> None:
    """生成一段低采样率正弦波，供曲库扫描/铺轨测试。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(6000 * math.sin(
                2 * math.pi * 220 * i / rate)))
            for i in range(int(rate * seconds))
        )
        out.writeframes(frames)


def test_defaults() -> None:
    print("\n[1] 默认时长与字幕样式")
    profile = load_profile()
    check("跟参考时长", default_duration(profile) == 20.0,
          str(default_duration(profile)))
    long_profile = copy.deepcopy(profile)
    long_profile.source.duration = 120.0
    check("超过 90s 按 90s 出片", default_duration(long_profile) == 90.0,
          str(default_duration(long_profile)))

    preset, offset = caption_style(
        None, {"position": "bottom", "style": "vlog"})
    check("底部字幕跟预设", preset == "vlog" and offset > 0.7,
          f"{preset}/{offset}")
    preset, offset = caption_style(
        None, {"position": "top", "style": "unknown-style"})
    check("未知样式回落 lecture", preset == "lecture", preset)
    check("顶部字幕位置", offset < 0.3, str(offset))
    preset, offset = caption_style(None, None)
    check("无参考信息用 lecture 底部",
          preset == "lecture" and offset > 0.7, f"{preset}/{offset}")


def test_captions() -> None:
    print("\n[2] 字幕生成")
    with tempfile.TemporaryDirectory() as tmp:
        plan = build_imitation(load_profile(), topic="手机摄影",
                               duration=15.0)
        mapped = map_variant(plan, retriever=FileRetriever(Path(tmp)))
        ir = attach_captions(
            mapped.ir, plan.variants[0].beats, plan.target,
            caption_info={"position": "bottom", "style": "vlog"})
        V2Plan.from_dict(ir).validate()
        check("有字幕", len(ir["captions"]) > 0, str(len(ir["captions"])))
        check("字幕文本来自模板脚本且不过长",
              all(c["text"] and len(c["text"]) <= CAPTION_MAX_CHARS
                  for c in ir["captions"]))
        check("字幕落在时间线内",
              all(0 <= c["tlIn"] < c["tlOut"] <= 15.01
                  for c in ir["captions"]))
        style = ir["captionStyle"]
        check("字幕样式跟参考位置",
              style["style"] == "vlog" and style["offsetY"] > 0.7, str(style))

        no_cap_plan = build_imitation(
            load_profile(), topic="手机摄影", duration=15.0, captions=False)
        no_cap = attach_captions(
            no_cap_plan.variants[0].ir, no_cap_plan.variants[0].beats,
            no_cap_plan.target)
        check("关闭字幕时不生成", no_cap["captions"] == [])


def test_checks_pass() -> None:
    print("\n[3] 自检通过")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        plan = build_imitation(load_profile(), topic="手机摄影",
                               duration=15.0)
        mapped = map_variant(plan, retriever=FileRetriever(base))
        ir = attach_captions(mapped.ir, plan.variants[0].beats, plan.target)
        V2Plan.from_dict(ir).validate()
        report = run_checks(ir, plan.to_dict()["target"],
                            mapping_report=mapped.report)
        check("整体通过", report["ok"], str(report["issues"]))
        by_id = {c["id"]: c for c in report["checks"]}
        for key in ("format", "duration", "timeline", "captions",
                    "duplicates", "media"):
            check(f"{key} 检查存在且通过", by_id[key]["ok"],
                  str(by_id[key]))
        check("未导出时画面检查只是提示",
              by_id["black_frames"]["severity"] == "warning",
              str(by_id["black_frames"]))


def _bad_doc() -> dict:
    return {
        "irVersion": "2.0",
        "project": {"name": "bad", "fps": 30, "width": 1080,
                    "height": 1920, "colorSpace": "sdr",
                    "audioSampleRate": 48000},
        "media": [{"id": "m1", "path": "D:/nope/missing.mp4"}],
        "tracks": [{"id": "v1", "kind": "video"}],
        "clips": [
            {"id": "c1", "media": "m1", "track": "v1",
             "srcIn": 0, "srcOut": 4, "tlIn": 0, "speed": 1},
            {"id": "c2", "media": "m1", "track": "v1",
             "srcIn": 0, "srcOut": 4, "tlIn": 4, "speed": 1},
        ],
        "titles": [],
        "captions": [{"text": "很长的字幕" * 12, "tlIn": 0.0,
                      "tlOut": 10.0}],
        "markers": [],
        "render": {},
        "overrides": [],
    }


def test_checks_fail_and_repair() -> None:
    print("\n[4] 自检问题与字幕修复")
    target = {"duration": 15.0, "width": 1080, "height": 1920, "fps": 30}
    report = run_checks(_bad_doc(), target)
    by_id = {c["id"]: c for c in report["checks"]}
    check("整体不通过", not report["ok"], str(report["issues"]))
    check("时长偏差被检出", not by_id["duration"]["ok"],
          str(by_id["duration"]))
    check("字幕溢出被检出", not by_id["captions"]["ok"],
          str(by_id["captions"]))
    check("字幕越界被检出",
          bool(by_id["captions"]["data"]["outside"]),
          str(by_id["captions"]["data"]))
    check("素材缺失被检出", not by_id["media"]["ok"], str(by_id["media"]))

    fixed, repairs = repair(_bad_doc(), report)
    check("修复记录非空", bool(repairs), str(repairs))
    check("修复类型为字幕截断",
          repairs[0]["kind"] == "caption_truncate", str(repairs[0]))
    old_text = _bad_doc()["captions"][0]["text"]
    new_text = fixed["captions"][0]["text"]
    check("修复后字幕变短且加省略号",
          len(new_text) < len(old_text) and new_text.endswith("…"),
          new_text)
    after = run_checks(fixed, target)
    after_by_id = {c["id"]: c for c in after["checks"]}
    check("修复后字幕不再溢出",
          not after_by_id["captions"]["data"]["overflow"],
          str(after_by_id["captions"]["data"]))


def test_music_library() -> None:
    print("\n[5] 本地音乐库：扫描 / 选曲 / 铺轨")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        make_wav(base / "track.wav", seconds=3.0)
        tracks = music_lib.scan_music(
            base, cache_path=base / "cache.json", log=lambda _m: None)
        check("扫描到 1 首", len(tracks) == 1, str(len(tracks)))
        check("时长可读", abs(tracks[0].duration - 3.0) < 0.1,
              str(tracks[0].duration))
        check("响度可读", tracks[0].loudness_lufs is not None,
              str(tracks[0].loudness_lufs))
        cached = music_lib.scan_music(
            base, cache_path=base / "cache.json", log=lambda _m: None)
        check("二次扫描命中缓存",
              cached[0].loudness_lufs == tracks[0].loudness_lufs)

        pick = music_lib.choose_track(tracks, 15.0, target_lufs=-12.0)
        check("选曲非空", pick is not None)
        check("匹配分可计算",
              music_lib.match_score(pick, -12.0) >= 0.0)

        plan = build_imitation(load_profile(), topic="手机摄影",
                               duration=15.0, music=True)
        mapped = map_variant(
            plan, retriever=FileRetriever(base / "clips"))
        ir = attach_captions(
            mapped.ir, plan.variants[0].beats, plan.target)
        doc, info = music_lib.apply_music(ir, pick, 15.0)
        V2Plan.from_dict(doc).validate()
        audio_tracks = [t for t in doc["tracks"] if t["kind"] == "audio"]
        check("新增音频轨", len(audio_tracks) == 1, str(doc["tracks"]))
        check("音量在安全范围", 0.06 <= info["volume"] <= 0.5,
              str(info["volume"]))
        check("3s 曲目循环铺满 15s", info["loops"] == 5, str(info["loops"]))
        music_clips = [c for c in doc["clips"]
                       if c["track"] == audio_tracks[0]["id"]]
        check("音频片段首尾贴合",
              music_clips[0]["tlIn"] == 0
              and abs(music_clips[-1]["tlIn"]
                      + music_clips[-1]["srcOut"] - 15.0) < 1e-3,
              str([(c["tlIn"], c["srcOut"]) for c in music_clips]))
        check("首尾淡入淡出",
              music_clips[0].get("fadeIn", 0) > 0
              and music_clips[-1].get("fadeOut", 0) > 0)
        check("媒体指向本地曲目", any(
            m["path"] == pick.path for m in doc["media"]))


def test_auto_pipeline() -> None:
    print("\n[6] 服务层一键管线与交付目录")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile = load_profile()
        profile_path = base / "ref.reference.json"
        profile_path.write_text(
            json.dumps(profile.to_dict(), ensure_ascii=False),
            encoding="utf-8")
        out = base / "delivery"
        music_dir = base / "music"
        make_wav(music_dir / "bgm.wav", seconds=3.0)
        result = auto_service.auto(
            Settings(home=base / "home"), profile_path,
            topic="手机摄影", out_dir=out, duration=15.0,
            music_dir=music_dir,
            retriever=FileRetriever(base / "clips"),
            adapter_factory=lambda: AutoAdapter(["video", "audio"]),
            export=True, preview=False, log=lambda _m: None,
        )
        check("整体通过", result["ok"],
              str(result["checks"]["issues"]))
        check("参考拆解已写出", (out / "reference-profile.json").is_file())
        check("成片已写出", (out / "out.mp4").is_file())
        check("工程 IR 已写出",
              (out / "project.agentcut" / "project.ir.json").is_file())
        check("工程内计划已写出",
              (out / "project.agentcut" / "imitation-plan.json").is_file())
        check("交付报告已写出", (out / "imitation-report.json").is_file())

        report = json.loads(
            (out / "imitation-report.json").read_text(encoding="utf-8"))
        check("报告 kind", report["kind"] == "auto_delivery_report",
              report.get("kind"))
        check("报告记录整体结果", report.get("ok") is True,
              str(report.get("ok")))
        check("报告记录出片耗时",
              float((report.get("timing") or {}).get("elapsedSeconds", 0)) > 0,
              str(report.get("timing")))
        check("报告记录违规为空", report.get("violations") == [],
              str(report.get("violations")))
        check("默认极简交付",
              report.get("deliveryMode") == "minimal",
              str(report.get("deliveryMode")))
        check("运行时质量门通过",
              (report.get("qualityGate") or {}).get("ok") is True,
              str(report.get("qualityGate")))
        check("报告含自检", report["checks"]["kind"] == "auto_quality_check")
        check("报告含映射统计",
              report["mapping"]["stats"]["slots"] == 8,
              str(report["mapping"]["stats"]))
        decisions = {d["decision"] for d in report["decisions"]}
        check("自动决策齐全",
              {"autoDuration", "materialSource", "music", "selfCheck"}
              <= decisions, str(decisions))
        check("报告记录背景音乐",
              (report.get("music") or {}).get("mode") == "local-library",
              str(report.get("music")))
        music_decision = next(
            d for d in report["decisions"] if d["decision"] == "music")
        check("音乐决策为本地曲库",
              music_decision["value"] == "local-library", str(music_decision))

        ir = json.loads(
            (out / "project.agentcut" / "project.ir.json")
            .read_text(encoding="utf-8"))
        V2Plan.from_dict(ir).validate()
        check("工程 IR 含字幕", len(ir["captions"]) > 0,
              str(len(ir["captions"])))
        audio_tracks = [t for t in ir["tracks"] if t["kind"] == "audio"]
        check("工程 IR 含音频轨", len(audio_tracks) == 1, str(ir["tracks"]))
        video_clips = [c for c in ir["clips"]
                       if c["track"] != audio_tracks[0]["id"]]
        check("视频片段仍在 v1 轨",
              all(c["track"] == "v1" for c in video_clips))
        check("成片内容来自导出",
              (out / "out.mp4").read_bytes() == b"fake-mp4")


def test_runtime_gate() -> None:
    print("\n[7] 运行时质量门")
    good = evaluate_runtime(self_check_issues=0, render_issues=0,
                            violations=0, elapsed_seconds=5.0,
                            policy=QualityPolicy(mode="strict"))
    check("达标走极简", good["ok"] and good["deliveryMode"] == "minimal",
          str(good))

    bad = evaluate_runtime(self_check_issues=2, render_issues=0,
                           violations=0, elapsed_seconds=5.0,
                           policy=QualityPolicy(mode="strict"))
    check("自检问题转复核",
          not bad["ok"] and bad["deliveryMode"] == "review", str(bad))
    check("原因包含 self_check",
          any(r["kind"] == "self_check" for r in bad["reasons"]),
          str(bad["reasons"]))

    warn = evaluate_runtime(self_check_issues=1, render_issues=0,
                            violations=0, elapsed_seconds=5.0,
                            policy=QualityPolicy(mode="warn"))
    check("warn 模式仍标记复核",
          not warn["ok"] and warn["deliveryMode"] == "review",
          str(warn))

    off = evaluate_runtime(self_check_issues=9, render_issues=9,
                           violations=9, elapsed_seconds=99.0,
                           policy=QualityPolicy(mode="off"))
    check("off 模式始终极简",
          off["ok"] and off["deliveryMode"] == "minimal", str(off))

    allow = evaluate_runtime(self_check_issues=9, render_issues=0,
                             violations=0, elapsed_seconds=5.0,
                             project="demo",
                             policy=QualityPolicy(mode="strict",
                                                  allowlist=("demo",)))
    check("白名单跳过判定",
          allow["ok"] and allow["mode"] == "allowlist"
          and allow["deliveryMode"] == "minimal", str(allow))

    slow = evaluate_runtime(self_check_issues=0, render_issues=0,
                            violations=0, elapsed_seconds=12.0,
                            policy=QualityPolicy(mode="strict",
                                                 max_elapsed_seconds=10.0))
    check("耗时超限转复核",
          not slow["ok"] and any(r["kind"] == "elapsed"
                                 for r in slow["reasons"]), str(slow))


def test_auto_quality_modes() -> None:
    print("\n[8] auto 接入质量门")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        profile_path = base / "ref.reference.json"
        profile_path.write_text(
            json.dumps(load_profile().to_dict(), ensure_ascii=False),
            encoding="utf-8")
        make_wav(base / "music" / "bgm.wav", seconds=3.0)

        def run(name: str, **kwargs) -> dict:
            return auto_service.auto(
                Settings(home=base / "home"), profile_path,
                topic="手机摄影", out_dir=base / name, duration=15.0,
                music_dir=base / "music",
                retriever=FileRetriever(base / "clips"),
                adapter_factory=lambda: AutoAdapter(["video", "audio"]),
                export=True, preview=False, log=lambda _m: None,
                **kwargs)

        strict = run("strict", quality_mode="strict",
                     max_elapsed_seconds=0.001)
        check("strict 不达标 ok=False", strict["ok"] is False,
              str(strict["ok"]))
        check("strict 转人工复核",
              strict["deliveryMode"] == "review", strict["deliveryMode"])
        report = json.loads(
            (base / "strict" / "imitation-report.json")
            .read_text(encoding="utf-8"))
        check("报告记录 deliveryMode",
              report["deliveryMode"] == "review", report["deliveryMode"])
        check("报告记录 technicalOk",
              report["technicalOk"] is True, str(report["technicalOk"]))
        evaluated = evaluate_auto(report)
        check("复核模式不计入完成",
              evaluated["metrics"]["completed"] is False,
              str(evaluated["metrics"]))

        warn = run("warn", quality_mode="warn",
                   max_elapsed_seconds=0.001)
        check("warn 不达标仍 ok=True", warn["ok"] is True, str(warn["ok"]))
        check("warn 仍标记复核",
              warn["deliveryMode"] == "review", warn["deliveryMode"])

        off = run("off", quality_mode="off", max_elapsed_seconds=0.001)
        check("off 始终极简",
              off["ok"] is True and off["deliveryMode"] == "minimal",
              str(off["deliveryMode"]))

        allow = run("allow", quality_mode="strict", quality_allowlist="ref",
                    max_elapsed_seconds=0.001)
        check("白名单项目走极简",
              allow["ok"] is True
              and allow["deliveryMode"] == "minimal"
              and allow["qualityGate"]["mode"] == "allowlist",
              str(allow["qualityGate"]))


def main() -> None:
    test_defaults()
    test_captions()
    test_checks_pass()
    test_checks_fail_and_repair()
    test_music_library()
    test_auto_pipeline()
    test_runtime_gate()
    test_auto_quality_modes()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
