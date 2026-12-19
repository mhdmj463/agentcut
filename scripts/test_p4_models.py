"""P4-3 模型与素材管理回归。

    python scripts/test_p4_models.py

覆盖：
  1. 模型/索引/音乐的前后端静态检查；
  2. HTTP：模型状态、模型加载任务、重建索引、音乐目录保存与扫描；
  3. 错误路径：未知模型 404、音乐目录不存在时任务失败；
  4. `npm run build`（可用 AGENTCUT_SKIP_WEB_BUILD=1 跳过）。
"""

from __future__ import annotations

import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TOKEN = "p4-3-test-token"
MODEL_IDS = {"asr-base", "text-bge", "visual-siglip2", "punct-ct"}


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http(url: str, method: str = "GET", payload: dict | None = None,
         token: str | None = TOKEN) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json",
        **({"X-AgentCut-Token": token} if token else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8") or "{}")
        except json.JSONDecodeError:
            body = {}
        return exc.code, body


def wait_job(base: str, job_id: str, timeout: float = 90.0) -> dict:
    started = time.time()
    last: dict = {}
    while time.time() - started < timeout:
        status, last = http(f"{base}/api/jobs/{job_id}")
        if status == 200 and last.get("status") in (
                "done", "failed", "cancelled", "interrupted"):
            return last
        time.sleep(0.3)
    return last


def test_static() -> None:
    print("\n[1] 模型/索引/音乐接入")
    service = (ROOT / "agentcut" / "services" / "models.py").read_text(
        encoding="utf-8")
    app = (ROOT / "agentcut" / "server" / "app.py").read_text(encoding="utf-8")
    view = (WEB / "src" / "views" / "ModelsView.tsx").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")
    types = (WEB / "src" / "types.ts").read_text(encoding="utf-8")
    job_panel = (WEB / "src" / "components" / "JobPanel.tsx").read_text(
        encoding="utf-8")

    check("模型定义齐全",
          all(f'"{mid}"' in service for mid in MODEL_IDS))
    check("模型检测", "def _detect(" in service and "FASTEMBED_CACHE_PATH" in service)
    check("模型加载任务", "def ensure_model(" in service)
    check("重建索引", "def reindex(" in service)
    check("音乐配置与扫描",
          "def music_dir(" in service and "def scan_music_dir(" in service)
    check("服务端接口",
          '"/api/models"' in app and '"/api/models/{model_id}/ensure"' in app
          and '"/api/library/reindex"' in app and '"/api/music/scan"' in app)
    check("任务工厂", '"models.ensure"' in app and '"music.scan"' in app
          and '"library.reindex"' in app)
    check("前端 api", "models:" in api and "ensureModel:" in api
          and "reindexLibrary:" in api and "scanMusic:" in api)
    check("模型页操作",
          "下载并加载" in view and "重建索引" in view and "保存并扫描" in view)
    check("模型类型", "interface ModelsStatus" in types and "ModelInfo" in types)
    check("任务面板中断文案", "interrupted" in job_panel)


def write_wav(path: Path, seconds: float = 1.0, rate: int = 8000) -> None:
    frames = b"".join(
        struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / rate)))
        for i in range(int(rate * seconds))
    )
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)


def test_http(tmp: Path) -> None:
    print("\n[2] HTTP 模型 / 索引 / 音乐")
    home = tmp / "home"
    music = tmp / "music"
    music.mkdir(parents=True)
    write_wav(music / "demo.wav")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(home), "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN],
        cwd=str(ROOT), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, text=True)
    try:
        started = time.time()
        while time.time() - started < 25:
            try:
                if http(base + "/api/health")[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)

        status, _ = http(base + "/api/models", token=None)
        check("无 token 返回 401", status == 401, str(status))

        status, info = http(base + "/api/models")
        check("模型状态 200", status == 200, str(status))
        ids = {m["id"] for m in info["models"]}
        check("返回四类模型", ids == MODEL_IDS, str(ids))
        check("模型字段完整",
              all({"installed", "path", "sizeMb", "expectedMb"} <= set(m)
                  for m in info["models"]))
        check("素材库统计", info["library"]["shots"] >= 0)
        check("音乐初始未配置", info["music"]["dir"].endswith("music")
              or info["music"]["exists"] is False, str(info["music"]))

        status, job = http(base + "/api/library/reindex", "POST")
        check("重建索引任务创建", status == 200, str(status))
        done = wait_job(base, job["id"])
        check("重建索引完成", done.get("status") == "done", str(done))
        result = done.get("result") or {}
        check("重建索引返回统计",
              {"cardsUpdated", "text", "visual", "library"} <= set(result),
              str(result))

        status, job = http(base + "/api/music/scan", "POST",
                           {"dir": str(music)})
        check("音乐扫描任务创建", status == 200, str(status))
        done = wait_job(base, job["id"])
        check("音乐扫描完成", done.get("status") == "done", str(done))
        music_result = done.get("result") or {}
        check("扫描到曲目", music_result.get("usable") == 1,
              str(music_result))

        status, info = http(base + "/api/models")
        check("音乐目录已保存", info["music"]["dir"].lower()
              == str(music.resolve()).lower(), str(info["music"]))
        check("音乐缓存已更新", info["music"]["cachedTracks"] == 1,
              str(info["music"]))
        config = home / "settings.json"
        check("设置文件落盘", config.is_file()
              and str(music.resolve()).lower() in
              json.loads(config.read_text(encoding="utf-8"))["musicDir"].lower())

        status, job = http(base + "/api/models/text-bge/ensure", "POST")
        check("文本模型任务创建", status == 200, str(status))
        done = wait_job(base, job["id"], timeout=180)
        if done.get("status") == "done":
            check("文本模型已安装",
                  (done.get("result") or {}).get("installed") is True,
                  str(done.get("result")))
        else:
            # 断网或模型下载失败时按「跳过」处理（P5-4：断网可跳过），
            # 只要有明确错误信息即可，不把网络问题算作回归失败。
            err = str(done.get("error") or "")
            offline = any(k in err for k in
                          ("fastembed", "下载", "timed out", "timeout",
                           "ConnectionError", "SSL"))
            print(f"  - 文本模型不可用，跳过加载断言：{err[:120]}")
            check("断网/下载失败时有明确错误", offline, err[:200])

        status, _ = http(base + "/api/models/nope/ensure", "POST")
        check("未知模型 404", status == 404, str(status))

        status, job = http(base + "/api/music/scan", "POST",
                           {"dir": str(tmp / "missing")})
        check("不存在目录仍创建任务", status == 200, str(status))
        done = wait_job(base, job["id"])
        check("不存在目录任务失败", done.get("status") == "failed", str(done))
        check("失败原因明确", "音乐目录不存在" in str(done.get("error")),
              str(done.get("error"))[:200])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_build() -> None:
    print("\n[3] TypeScript 与 Vite 构建")
    if os.environ.get("AGENTCUT_SKIP_WEB_BUILD") == "1":
        print("  - AGENTCUT_SKIP_WEB_BUILD=1，跳过")
        return
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        print("  - 未安装 npm，跳过")
        return
    result = subprocess.run(
        f'"{npm}" run build', cwd=str(WEB), shell=True,
        capture_output=True, text=True, timeout=300)
    output = result.stdout + result.stderr
    check("npm run build 退出码 0", result.returncode == 0, output[-1500:])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p43-"))
    try:
        test_static()
        test_http(tmp)
        test_build()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
