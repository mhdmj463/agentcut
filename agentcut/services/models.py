"""模型与素材管理（P4-3）。

职责：
  · 检测本机 ASR / 文本向量 / 视觉向量 / 标点模型是否已下载；
  · 按需加载模型（首次会触发下载），任务内汇报阶段与目录大小；
  · 重建素材索引（镜头卡 + 文本向量 + 视觉向量）；
  · 保存并扫描本地音乐目录。

模型都由上游库懒加载，本模块只做检测与触发，不打包模型文件。
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

from ..library import cards as cards_mod
from ..library import db as libdb
from ..library import embed, indexer, music as music_lib, punct, visual
from . import model_manifest
from .config import Settings

CONFIG_NAME = "settings.json"
MUSIC_DEFAULT_DIR = "music"
_MB = 1024 * 1024
_SIZE_TTL = 5.0
_size_cache: dict[str, tuple[float, int]] = {}

MODEL_DEFS = (
    {
        "id": "asr-base",
        "kind": "asr",
        "label": "语音识别",
        "model": "faster-whisper base",
        "expectedMb": 145,
        "note": "转写口播时使用；首次加载会下载约 150 MB",
    },
    {
        "id": "text-bge",
        "kind": "text",
        "label": "文本向量",
        "model": "BGE-small-zh-v1.5",
        "expectedMb": 95,
        "note": "语义检索使用；缺失时自动降级为关键词",
    },
    {
        "id": "visual-siglip2",
        "kind": "visual",
        "label": "视觉向量",
        "model": "SigLIP2 base",
        "expectedMb": 1500,
        "note": "视觉召回与融合重排使用；首次加载会下载约 1.5 GB",
    },
    {
        "id": "punct-ct",
        "kind": "punct",
        "label": "标点恢复",
        "model": "CT-Transformer ONNX",
        "expectedMb": 275,
        "note": "模型来自 ModelScope；缺失时跳过标点恢复",
    },
)


# ---------------------------------------------------------------- 路径与检测

def _fastembed_cache() -> Path:
    env = os.environ.get("FASTEMBED_CACHE_PATH")
    if env:
        return Path(env).expanduser()
    return Path(tempfile.gettempdir()) / "fastembed_cache"


def _hf_hub() -> Path:
    home = os.environ.get("HF_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".cache" / "huggingface"
    return base / "hub"


def _find_dir(root: Path, needle: str) -> Path | None:
    if not root.is_dir():
        return None
    needle = needle.lower()
    for child in root.iterdir():
        if child.is_dir() and not child.name.startswith(".") \
                and needle in child.name.lower():
            return child
    return None


def _dir_size(path: Path | None) -> int:
    if path is None or not path.exists():
        return 0
    key = str(path)
    now = time.time()
    hit = _size_cache.get(key)
    if hit and now - hit[0] < _SIZE_TTL:
        return hit[1]
    total = 0
    try:
        for file in path.rglob("*"):
            if file.is_file():
                total += file.stat().st_size
    except OSError:
        total = 0
    _size_cache[key] = (now, total)
    return total


def _detect(kind: str) -> Path | None:
    if kind == "text":
        return _find_dir(_fastembed_cache(), "bge-small-zh")
    if kind == "visual":
        return _find_dir(_fastembed_cache(), "siglip2")
    if kind == "asr":
        return _find_dir(_hf_hub(), "faster-whisper-base")
    if kind == "punct":
        return punct.model_dir()
    return None


def _manifest_entries() -> dict[str, dict]:
    """读取 models.json；缺失或损坏时返回空表，不影响模型检测。"""
    try:
        doc = model_manifest.load()
    except (OSError, ValueError):
        return {}
    return {item.get("id"): item for item in doc.get("models") or []}


def _model_info(defn: dict) -> dict:
    path = _detect(defn["kind"])
    size = _dir_size(path)
    manif = _manifest_entries().get(defn["id"]) or {}
    return {
        **defn,
        "installed": path is not None,
        "path": str(path) if path else None,
        "sizeMb": round(size / _MB, 1),
        "license": manif.get("license"),
        "licenseUrl": manif.get("licenseUrl"),
        "sourceUrl": (manif.get("source") or {}).get("url"),
        "manifestStatus": manif.get("status") or "unverified",
        "manifestCheckedAt": manif.get("checkedAt"),
        "licenseAllowed": (model_manifest.license_allowed(
            str(manif.get("license") or "")) if manif else False),
    }


# ---------------------------------------------------------------- 音乐目录

def config_path(settings: Settings) -> Path:
    return settings.library_home() / CONFIG_NAME


def load_config(settings: Settings) -> dict:
    path = config_path(settings)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_config(settings: Settings, patch: dict) -> dict:
    doc = load_config(settings)
    doc.update(patch)
    path = config_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, path)
    return doc


def _cached_paths(settings: Settings) -> list[str]:
    path = settings.library_home() / music_lib.CACHE_NAME
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    tracks = raw.get("tracks")
    if not isinstance(tracks, dict):
        return []
    return [str(item.get("path")) for item in tracks.values()
            if isinstance(item, dict) and item.get("path")]


def music_dir(settings: Settings) -> Path:
    raw = load_config(settings).get("musicDir")
    if raw:
        return Path(str(raw)).expanduser()
    # 没有配置时，用缓存曲目的共同父目录，避免已扫描过却显示未配置。
    parents = {Path(p).parent for p in _cached_paths(settings)}
    if len(parents) == 1:
        return next(iter(parents))
    return settings.library_home() / MUSIC_DEFAULT_DIR


def _music_cache(home: Path) -> tuple[int, int]:
    path = home / music_lib.CACHE_NAME
    if not path.is_file():
        return 0, 0
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0, 0
    tracks = raw.get("tracks")
    if not isinstance(tracks, dict):
        return 0, 0
    usable = sum(1 for item in tracks.values()
                 if float((item or {}).get("duration") or 0) > 0)
    return len(tracks), usable


def music_status(settings: Settings) -> dict:
    folder = music_dir(settings)
    cached, usable = _music_cache(settings.library_home())
    return {
        "dir": str(folder),
        "exists": folder.is_dir(),
        "cachedTracks": cached,
        "usableTracks": usable,
        "cache": str(settings.library_home() / music_lib.CACHE_NAME),
    }


def scan_music_dir(settings: Settings, folder: str | None = None,
                   refresh: bool = True, log=print, progress=None) -> dict:
    target = Path(folder).expanduser() if folder else music_dir(settings)
    if not target.is_dir():
        raise music_lib.MusicError(f"音乐目录不存在：{target}")
    home = settings.library_home()
    save_config(settings, {"musicDir": str(target.resolve())})
    if progress:
        progress(0.2)
    tracks = music_lib.scan_music(
        target, cache_path=home / music_lib.CACHE_NAME,
        refresh=refresh, log=log)
    usable = [t for t in tracks if t.duration > 0]
    if progress:
        progress(0.95)
    return {
        "dir": str(target.resolve()),
        "total": len(tracks),
        "usable": len(usable),
        "tracks": [
            {
                "name": t.name,
                "duration": round(t.duration, 2),
                "loudnessLufs": (
                    round(t.loudness_lufs, 2) if t.loudness_lufs is not None
                    else None
                ),
            }
            for t in usable[:50]
        ],
    }


# ---------------------------------------------------------------- 总览

def _manifest_summary() -> dict:
    try:
        doc = model_manifest.load()
    except (OSError, ValueError) as exc:
        return {"error": str(exc), "models": []}
    return model_manifest.summary(doc)


def status(settings: Settings) -> dict:
    home = settings.library_home()
    stats = indexer.stats(home)
    try:
        vstats = visual.stats(home)
    except Exception:  # noqa: BLE001 - 状态读取失败不影响模型列表
        vstats = {"model": visual.current_model(), "shots": 0, "vectors": 0,
                  "libraryShots": stats["shots"]}
    return {
        "home": str(home),
        "models": [_model_info(d) for d in MODEL_DEFS],
        "manifest": _manifest_summary(),
        "music": music_status(settings),
        "library": {
            "media": stats["media"],
            "shots": stats["shots"],
            "mediaSeconds": stats["media_seconds"],
            "visualShots": vstats.get("shots", 0),
            "visualVectors": vstats.get("vectors", 0),
        },
    }


# ---------------------------------------------------------------- 下载 / 加载

def _watch_size(path_fn, expected_mb: int, log, progress, start=0.15,
                span=0.7) -> threading.Event:
    """加载期间按模型目录体积估算下载进度（无字节回调时的兜底）。"""
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(1.5):
            path = path_fn()
            size_mb = _dir_size(path) / _MB if path else 0.0
            ratio = min(1.0, size_mb / max(1.0, float(expected_mb)))
            if log:
                log(f"已下载约 {size_mb:.0f} MB")
            if progress:
                progress(start + span * ratio)

    threading.Thread(target=loop, daemon=True).start()
    return stop


def _license_gate(model_id: str) -> None:
    """清单许可闸门：缺许可或含非商用限制时直接拒绝。"""
    manif = _manifest_entries().get(model_id)
    if manif is None:
        return
    lic = str(manif.get("license") or "")
    if model_manifest.license_allowed(lic):
        return
    label = next((d["label"] for d in MODEL_DEFS if d["id"] == model_id),
                 model_id)
    raise RuntimeError(
        f"{label} 的许可证未通过校验（{lic or '缺失'}），"
        "请改用许可允许商用的模型并更新 models.json")


def ensure_model(model_id: str, settings: Settings, log=print,
                 progress=None) -> dict:
    defn = next((d for d in MODEL_DEFS if d["id"] == model_id), None)
    if defn is None:
        raise ValueError(f"未知模型：{model_id}")

    # 许可闸门：避免把不可分发的模型带进产品链路。
    _license_gate(model_id)

    kind = defn["kind"]
    if progress:
        progress(0.05)
    log(f"检查 {defn['label']}（{defn['model']}）")

    if kind == "asr":
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"faster-whisper 未安装：{exc}") from exc
        stop = _watch_size(lambda: _detect("asr"), defn["expectedMb"],
                           log, progress)
        try:
            log(f"下载/加载 {defn['model']}（约 {defn['expectedMb']} MB）")
            model = WhisperModel(
                "base",
                device=os.environ.get("AGENTCUT_ASR_DEVICE", "cpu"),
                compute_type="int8")
            del model
        finally:
            stop.set()
    elif kind == "text":
        stop = _watch_size(lambda: _detect("text"), defn["expectedMb"],
                           log, progress)
        try:
            log("下载/加载 BGE 文本向量")
            vecs = embed.embed_texts(["模型检测"])
            if vecs is None:
                raise RuntimeError("文本模型加载失败，请检查网络或 fastembed")
        finally:
            stop.set()
    elif kind == "visual":
        stop = _watch_size(lambda: _detect("visual"), defn["expectedMb"],
                           log, progress, span=0.75)
        try:
            log(f"下载/加载 {visual.current_model()}（约 1.5 GB）")
            visual._get_image_model()
            log("加载视觉文本塔")
            visual._get_text_model()
        finally:
            stop.set()
    elif kind == "punct":
        if not punct.available():
            raise RuntimeError(
                "标点模型未安装：请放到 ModelScope 缓存，或用 "
                "AGENTCUT_PUNC_MODEL 指定模型目录")
        punct._load()
    else:
        raise ValueError(f"不支持的模型类型：{kind}")

    if progress:
        progress(0.95)
    info = _model_info(defn)
    log(f"{defn['label']} 就绪（{info['sizeMb']} MB）")
    if progress:
        progress(1.0)
    return info


# ---------------------------------------------------------------- 重建索引

def reindex(settings: Settings, log=print, progress=None) -> dict:
    home = settings.library_home()

    def step(message: str, value: float) -> None:
        log(message)
        if progress:
            progress(value)

    step("刷新镜头卡（景别/画质）", 0.05)
    updated = cards_mod.refresh(home, log=log)

    step("补齐文本向量", 0.3)
    text_stats = embed.embed_missing(home, log=log)

    step("补齐视觉向量", 0.62)
    visual_stats = visual.ensure_index(home, log=log)

    step("汇总索引状态", 0.95)
    stats = indexer.stats(home)
    if progress:
        progress(1.0)
    return {
        "cardsUpdated": updated,
        "text": text_stats,
        "visual": visual_stats,
        "library": {
            "media": stats["media"],
            "shots": stats["shots"],
            "mediaSeconds": stats["media_seconds"],
        },
    }


__all__ = [
    "MODEL_DEFS", "status", "ensure_model", "reindex",
    "music_dir", "music_status", "scan_music_dir",
    "load_config", "save_config",
]