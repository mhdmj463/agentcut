"""合成可控语音测试视频（edge-tts 中文神经语音）。

画面：红/绿/蓝三段纯色各 5 秒 → 镜头切分对齐旁白段落。
音频：三段中文旁白各占 5 秒（不足补静音）。
输出：<workspace>/.agentcut/asr-test/speech.mp4
"""
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

ROOT = Path(r"C:\Users\moyu\Documents\Trae-CN\temp_20261126_01\.agentcut\asr-test")
ROOT.mkdir(parents=True, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
EDGE_TTS = shutil.which("edge-tts") or "edge-tts"
VOICE = "zh-CN-XiaoxiaoNeural"

PHRASES = [
    "欢迎收看本期历史小讲堂",
    "今天我们来讲林则徐虎门销烟的故事",
    "感谢观看我们下期再见",
]
COLORS = [(200, 40, 40), (40, 180, 40), (40, 60, 200)]
SLOT = 5.0

# 1. 三段语音 mp3
for i, text in enumerate(PHRASES):
    out = ROOT / f"phrase{i}.mp3"
    subprocess.run([EDGE_TTS, "--voice", VOICE, "--text", text,
                    "--write-media", str(out)], check=True)
    print("wrote", out.name)

# 2. 三段纯色图
for i, rgb in enumerate(COLORS):
    Image.new("RGB", (640, 360), rgb).save(ROOT / f"c{i}.png")


def ff(args):
    r = subprocess.run([FFMPEG, "-y", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + r.stderr[-1500:])


# 3. 每段补静音到 SLOT 秒，并统一为 16k/mono 方便 whisper
pads = []
for i in range(3):
    p = ROOT / f"p{i}.wav"
    ff(["-i", str(ROOT / f"phrase{i}.mp3"), "-af", "apad",
        "-ar", "16000", "-ac", "1", "-t", str(SLOT), str(p)])
    pads.append(str(p))

# 4. 拼接音频
audio = ROOT / "audio.wav"
ff(["-i", pads[0], "-i", pads[1], "-i", pads[2],
    "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
    "-map", "[a]", str(audio)])

# 5. 拼接画面
video = ROOT / "video.mp4"
ff(["-loop", "1", "-t", str(SLOT), "-i", str(ROOT / "c0.png"),
    "-loop", "1", "-t", str(SLOT), "-i", str(ROOT / "c1.png"),
    "-loop", "1", "-t", str(SLOT), "-i", str(ROOT / "c2.png"),
    "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
    "-map", "[v]", "-r", "30", "-pix_fmt", "yuv420p", str(video)])

# 6. 封装
out = ROOT / "speech.mp4"
ff(["-i", str(video), "-i", str(audio),
    "-c:v", "copy", "-c:a", "aac", "-shortest", str(out)])
print("OK ->", out)
