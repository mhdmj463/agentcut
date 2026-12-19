"""合成 E3 口播测试夹具（edge-tts 中文神经语音）。

刻意加入三类「该剪掉」的内容，用来验证 cut list：
  · 语气词：嗯 / 那个 / 呃
  · 长停顿：句间静音 0.9–2.8 秒，首尾各 1.5 秒
  · 重复：连说两次「我们我们」，以及一句整句重录

画面：每句一个纯色背景，颜色切换对齐句子，便于肉眼确认剪辑点。
输出：<workspace>/.agentcut/lecture-test/lecture.mp4
"""
import re
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

ROOT = Path(r"C:\Users\moyu\Documents\Trae-CN\temp_20261126_01\.agentcut\lecture-test")
ROOT.mkdir(parents=True, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
EDGE_TTS = shutil.which("edge-tts") or "edge-tts"
VOICE = "zh-CN-XiaoxiaoNeural"
LEAD = 1.5  # 开头静音

# (台词, 这句之后的静音秒数)
LINES = [
    ("大家好，嗯，今天我们来聊聊人工智能。", 1.2),
    ("那个，人工智能这两年发展得非常快。", 1.0),
    ("我们我们先把最基本的概念说清楚。", 2.8),
    ("很多人以为人工智能就是机器人。", 0.9),
    ("很多人以为人工智能就是机器人。", 2.2),  # 整句重录，保留后一次
    ("呃，其实它更像是一套会学习的算法。", 1.5),
    ("好，今天就先讲到这里，下期再见。", 1.5),  # 末尾静音
]
COLORS = [(196, 150, 62), (40, 96, 140), (60, 120, 80),
          (140, 60, 70), (90, 70, 130), (120, 100, 50), (50, 50, 60)]


def ff(args):
    r = subprocess.run([FFMPEG, "-y", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + r.stderr[-1500:])


def duration_of(path: Path) -> float:
    r = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r.stderr)
    if not m:
        raise RuntimeError("无法读取时长：" + str(path))
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


# 1. 逐句语音 → 16k mono wav，并补静音到「本句 + 句后间隔」
segments = []  # (wav_path, segment_duration)
for i, (text, gap) in enumerate(LINES):
    mp3 = ROOT / f"line{i}.mp3"
    subprocess.run([EDGE_TTS, "--voice", VOICE, "--text", text,
                    "--write-media", str(mp3)], check=True)
    raw = ROOT / f"line{i}.wav"
    ff(["-i", str(mp3), "-ar", "16000", "-ac", "1", str(raw)])
    seg = duration_of(raw) + gap
    padded = ROOT / f"seg{i}.wav"
    ff(["-i", str(raw), "-af", "apad", "-ar", "16000", "-ac", "1",
        "-t", f"{seg:.3f}", str(padded)])
    segments.append((padded, seg))
    print(f"line{i}: {seg:.2f}s  {text}")

# 2. 开头静音
lead = ROOT / "lead.wav"
ff(["-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", str(LEAD), str(lead)])

# 3. 音频拼接
audio = ROOT / "lecture.wav"
inputs = ["-i", str(lead)]
for wav, _ in segments:
    inputs += ["-i", str(wav)]
n = len(segments) + 1
chain = "".join(f"[{k}:a]" for k in range(n)) + f"concat=n={n}:v=0:a=1[a]"
ff([*inputs, "-filter_complex", chain, "-map", "[a]", str(audio)])
total = duration_of(audio)

# 4. 画面：开头一色 + 每句一色，时长与音频段严格一致
durations = [LEAD] + [d for _, d in segments]
colors = [(30, 30, 30)] + COLORS[:len(segments)]
for i, rgb in enumerate(colors):
    Image.new("RGB", (640, 360), rgb).save(ROOT / f"c{i}.png")

video = ROOT / "lecture-video.mp4"
v_inputs, v_pads = [], ""
for i, d in enumerate(durations):
    v_inputs += ["-loop", "1", "-t", f"{d:.3f}", "-i", str(ROOT / f"c{i}.png")]
    v_pads += f"[{i}:v]"
chain = v_pads + f"concat=n={len(durations)}:v=1:a=0[v]"
ff([*v_inputs, "-filter_complex", chain, "-map", "[v]", "-r", "30",
    "-pix_fmt", "yuv420p", str(video)])

# 5. 封装
out = ROOT / "lecture.mp4"
ff(["-i", str(video), "-i", str(audio), "-c:v", "copy", "-c:a", "aac",
    "-shortest", str(out)])
video.unlink(missing_ok=True)  # 中间文件不留在素材目录，避免被误索引
for pattern in ("line*.mp3", "line*.wav", "seg*.wav", "c*.png"):
    for p in ROOT.glob(pattern):
        p.unlink(missing_ok=True)
for p in (lead, audio):
    p.unlink(missing_ok=True)
print(f"OK -> {out}  ({total:.2f}s)")
