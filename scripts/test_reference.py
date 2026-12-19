"""ReferenceProfile v1 回归测试。

    python scripts/test_reference.py

覆盖：模型序列化/校验、节奏与结构启发、视觉与音频指标、接入错误。
不依赖 ASR 模型与真实 Concat（测试素材由 cv2 / wave 现场生成）。
"""

from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.library.asr import Word  # noqa: E402
from agentcut.reference import ReferenceProfileError  # noqa: E402
from agentcut.reference.analyze import (  # noqa: E402
    _analyze_pacing, _analyze_structure, analyze_reference,
)
from agentcut.reference.audio import analyze_audio  # noqa: E402
from agentcut.reference.ingest import ingest_local  # noqa: E402
from agentcut.reference.model import ReferenceProfile  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def sample_doc() -> dict:
    return {
        "version": "1.0",
        "source": {
            "kind": "local", "path": "D:/media/ref.mp4", "duration": 10.0,
            "fps": 30.0, "width": 1080, "height": 1920,
            "language": "zh", "hasAudio": True,
        },
        "structure": {
            "roleSequence": ["hook", "point", "cta"],
            "beats": [
                {"id": "b1", "role": "hook", "start": 0.0, "end": 2.0,
                 "text": "为什么剪辑这么慢？", "shotIds": [0], "intent": "制造好奇"},
                {"id": "b2", "role": "point", "start": 2.0, "end": 7.0,
                 "text": "先把结构拆出来。", "shotIds": [1], "intent": "给出论点"},
                {"id": "b3", "role": "cta", "start": 7.0, "end": 10.0,
                 "text": "关注我。", "shotIds": [2], "intent": "引导行动"},
            ],
        },
        "pacing": {
            "cutsPerMinute": 18.0, "medianShot": 3.0,
            "shotLengths": [2.0, 5.0, 3.0],
            "fastestWindow": [0.0, 10.0], "silenceRatio": 0.1,
        },
        "visual": {
            "shotSizeDistribution": {"特写": 0.2, "近景": 0.3,
                                     "中景": 0.3, "全景": 0.2},
            "motion": {"static": 0.5, "handheld": 0.3, "push": 0.2},
            "palette": ["#1b1b1b", "#e8d7b8", "#c0392b"],
            "brightness": 0.52, "contrast": 0.38,
            "transitions": {"cut": 1.0},
            "captions": {"present": True, "position": "bottom",
                         "style": "word-highlight"},
            "brollRatio": 0.35,
        },
        "audio": {
            "speechRate": 5.2, "music": True, "beatsPerMinute": 120.0,
            "loudnessLufs": -14.0, "sfxDensity": 0.2,
        },
        "script": {
            "hookPattern": "question", "medianSentenceLength": 9.0,
            "cta": "follow", "tone": "direct",
        },
        "styleEmbedding": {
            "model": "google/siglip2-base-patch16-224", "ref": None,
        },
        "confidence": {"structure": 0.8, "pacing": 0.95,
                       "visual": 0.7, "audio": 0.9},
        "constraints": {"copyright": "reference-only",
                        "reuse": "structure/style only, not content"},
    }


def expect_error(label: str, mutate, needle: str = "") -> None:
    doc = sample_doc()
    mutate(doc)
    try:
        ReferenceProfile.from_dict(doc).validate()
    except ReferenceProfileError as exc:
        check(label, needle in str(exc) if needle else True, str(exc))
        return
    check(label, False, "没有抛错")


def test_model_roundtrip() -> None:
    print("\n[1] ReferenceProfile 序列化 / 校验")
    doc = sample_doc()
    profile = ReferenceProfile.from_dict(doc)
    profile.validate()
    check("roundtrip 一致", profile.to_dict() == doc,
          str(profile.to_dict()))
    check("节拍角色顺序一致",
          profile.structure.role_sequence
          == [b.role for b in profile.structure.beats])


def test_validation() -> None:
    print("\n[2] 校验规则")
    expect_error("未知版本被拒绝",
                 lambda d: d.update({"version": "2.0"}), "version")
    expect_error("节拍结束必须大于开始",
                 lambda d: d["structure"]["beats"][0].update({"end": 0.0}),
                 "end")
    expect_error("节拍不能重叠",
                 lambda d: d["structure"]["beats"][1].update({"start": 1.0}),
                 "重叠")
    expect_error("roleSequence 必须与 beats 一致",
                 lambda d: d["structure"].update({"roleSequence": ["hook"]}),
                 "roleSequence")
    expect_error("置信度必须在 0–1",
                 lambda d: d["confidence"].update({"pacing": 1.2}),
                 "0–1")
    expect_error("景别分布之和必须为 1",
                 lambda d: d["visual"].update(
                     {"shotSizeDistribution": {"特写": 0.5, "近景": 0.2}}),
                 "之和")
    expect_error("无效调色板颜色",
                 lambda d: d["visual"].update({"palette": ["red"]}),
                 "#rrggbb")
    expect_error("节拍超出视频时长",
                 lambda d: d["structure"]["beats"][-1].update({"end": 12.0}),
                 "超出")


def test_pacing_and_structure() -> None:
    print("\n[3] 节奏与结构启发")
    shots = [(0.0, 2.0), (2.0, 3.0), (3.0, 7.0)]
    words = [
        Word("大家好", 0.0, 0.5), Word("为什么", 0.6, 1.0),
        Word("要剪辑", 1.0, 1.6), Word("？", 1.6, 1.7),
        Word("第一", 2.2, 2.5), Word("比如", 2.6, 2.9),
        Word("案例", 2.9, 3.2), Word("。", 3.2, 3.3),
        Word("最后", 5.0, 5.3), Word("关注", 5.4, 5.8),
        Word("我", 5.8, 5.9),
    ]
    structure = _analyze_structure(shots, words, 7.0)
    roles = [b.role for b in structure.beats]
    check("首个节拍是 hook", roles[0] == "hook", str(roles))
    check("末个节拍识别 CTA", roles[-1] == "cta", str(roles))
    check("中段识别 proof", "proof" in roles, str(roles))
    check("节拍贴到镜头", any(b.shot_ids for b in structure.beats))

    pacing = _analyze_pacing(shots, 7.0, words, 0.2)
    check("切点/分钟正确", abs(pacing.cuts_per_minute - 2 / 7 * 60) < 0.01,
          str(pacing.cuts_per_minute))
    check("中位镜头 2s", abs(pacing.median_shot - 2.0) < 1e-6,
          str(pacing.median_shot))
    check("镜头长度齐全", pacing.shot_lengths == [2.0, 1.0, 4.0],
          str(pacing.shot_lengths))
    check("静音比例在 0–1", 0.0 <= pacing.silence_ratio <= 1.0,
          str(pacing.silence_ratio))
    check("最快窗口是 10s 或全长",
          pacing.fastest_window == [0.0, 7.0], str(pacing.fastest_window))


def test_visual_and_full_analysis() -> None:
    print("\n[4] 视觉指标与完整拆解")
    with tempfile.TemporaryDirectory() as tmp:
        video = Path(tmp) / "synthetic.mp4"
        _make_video(video)
        profile = analyze_reference(
            str(video), use_asr=False, concat_bin=str(Path(tmp) / "no-concat.exe"),
            log=lambda _msg: None)
        check("拆解通过校验", profile.source.duration > 1.5,
              str(profile.source.duration))
        check("调色板 1–3 个去重颜色",
              1 <= len(profile.visual.palette) <= 3
              and len(set(profile.visual.palette)) == len(profile.visual.palette),
              str(profile.visual.palette))
        check("运动分布归一",
              abs(sum(profile.visual.motion.values()) - 1.0) < 0.02,
              str(profile.visual.motion))
        check("景别分布归一",
              abs(sum(profile.visual.shot_size_distribution.values()) - 1.0)
              < 0.02, str(profile.visual.shot_size_distribution))
        check("亮度在 0–1", 0.0 <= (profile.visual.brightness or -1) <= 1.0,
              str(profile.visual.brightness))
        check("无音轨时响度为空", profile.audio.loudness_lufs is None,
              str(profile.audio.loudness_lufs))
        check("无台词结构仍有节拍", bool(profile.structure.beats))
        check("参考片只做风格约束",
              profile.constraints["copyright"] == "reference-only")


def test_audio_metrics() -> None:
    print("\n[5] 音频指标")
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "tone.wav"
        _make_wav(wav)
        metrics = analyze_audio(str(wav), [], duration=2.0, has_audio=True)
        check("响度可读", metrics.loudness_lufs is not None
              and metrics.loudness_lufs < 0, str(metrics.loudness_lufs))
        check("静音比例约 0.4",
              metrics.silence_ratio is not None
              and 0.3 <= metrics.silence_ratio <= 0.5,
              str(metrics.silence_ratio))
        check("无台词有声时猜测音乐", metrics.music is True, str(metrics.music))
        check("无词时语速为空", metrics.speech_rate is None)


def test_ingest_errors() -> None:
    print("\n[6] 接入错误")
    try:
        ingest_local("https://example.com/a.mp4")
    except ReferenceProfileError as exc:
        check("URL 被拒绝", "URL" in str(exc), str(exc))
    try:
        ingest_local("D:/nope/not-here.mp4")
    except ReferenceProfileError as exc:
        check("缺失文件被拒绝", "不存在" in str(exc), str(exc))
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "a.txt"
        bad.write_text("x", encoding="utf-8")
        try:
            ingest_local(str(bad))
        except ReferenceProfileError as exc:
            check("不支持格式被拒绝", "格式" in str(exc), str(exc))


def _make_video(path: Path) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 30.0, (320, 180))
    for i in range(60):
        frame = np.full((180, 320, 3), 24, dtype=np.uint8)
        x = 20 + i * 3
        cv2.rectangle(frame, (x, 50), (x + 60, 120), (240, 220, 180), -1)
        writer.write(frame)
    writer.release()


def _make_wav(path: Path) -> None:
    rate = 16000
    samples = []
    for i in range(rate * 2):
        value = 0.0
        if i < int(rate * 1.2):
            value = 0.5 * math.sin(2 * math.pi * 440 * i / rate)
        samples.append(int(max(-1.0, min(1.0, value)) * 32767))
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes(struct.pack("<" + "h" * len(samples), *samples))


def test_schema() -> None:
    print("\n[7] JSON Schema")
    path = ROOT / "schema" / "reference-profile.v1.schema.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    check("schema 可解析", doc.get("$defs", {}).get("beat") is not None)
    check("required 含 structure", "structure" in doc.get("required", []))


def main() -> None:
    test_model_roundtrip()
    test_validation()
    test_pacing_and_structure()
    test_visual_and_full_analysis()
    test_audio_metrics()
    test_ingest_errors()
    test_schema()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
