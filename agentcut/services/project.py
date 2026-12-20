"""项目包服务：`.agentcut/` 目录的创建、打开、保存、快照与恢复。

项目包结构（P3-2）：

    <名称>.agentcut/
    ├─ project.json          # 元信息与正常退出标记
    ├─ timeline.ir.json      # IR v2，唯一时间线真相
    ├─ ui.json               # 播放头/缩放/选中，可重建
    ├─ snapshots/            # 自动保存环形快照（保留最近 5 份）
    └─ renders/              # 最近导出指针（可不放成片）

约束：
  · 所有写入都是「临时文件 + os.replace」原子替换；
  · 保存前必须通过 V2Plan.validate()，不合法时不覆盖磁盘版本；
  · 素材只存路径，不复制进项目；打开时列出缺失素材并允许重链；
  · 同名包自动加 `-2`、`-3` 后缀，不覆盖已有项目。
"""

from __future__ import annotations

import copy
import datetime
import json
import os
from pathlib import Path
from typing import Any

from .. import migrate
from ..ir import PlanError
from ..ir_v2 import V2Plan
from ..library import db as libdb

SUFFIX = ".agentcut"
SCHEMA_VERSION = 1
PROJECT_FILE = "project.json"
TIMELINE_FILE = "timeline.ir.json"
UI_FILE = "ui.json"
SNAPSHOT_DIR = "snapshots"
RENDERS_DIR = "renders"
RECENT_FILE = "recent-projects.json"
SNAPSHOT_KEEP = 5
RECENT_LIMIT = 12
PROJECTS_DIR = "projects"
CONCAT_IR = "project.ir.json"
MEDIA_ROOTS_FILE = "media-roots.json"
MEDIA_ROOTS_LIMIT = 50
_TIMESTAMP_FMT = "%Y%m%d-%H%M%S-%f"
_INVALID_NAME_CHARS = '<>:"/\\|?*'


class ProjectError(ValueError):
    """项目包操作失败（路径、格式、IR 校验等）。"""


# ---------------------------------------------------------------- 基础工具

def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _parse_iso(value: str | None) -> datetime.datetime | None:
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        return None


def _stamp() -> str:
    return datetime.datetime.now().strftime(_TIMESTAMP_FMT)[:-3]


def _safe_name(name: str, fallback: str = "未命名项目") -> str:
    cleaned = "".join(
        "-" if ch in _INVALID_NAME_CHARS or ord(ch) < 32 else ch
        for ch in (name or "")
    ).strip().strip(".")
    cleaned = cleaned[:80].strip()
    return cleaned or fallback


def _package_name(package: Path) -> str:
    name = package.name
    if name.lower().endswith(SUFFIX):
        name = name[: -len(SUFFIX)]
    return name or "未命名项目"


def _unique_package(parent: Path, name: str) -> Path:
    base = _safe_name(name)
    candidate = parent / f"{base}{SUFFIX}"
    index = 2
    while candidate.exists():
        candidate = parent / f"{base}-{index}{SUFFIX}"
        index += 1
    return candidate


def _unique_dir(parent: Path, name: str) -> Path:
    base = _safe_name(name)
    candidate = parent / base
    index = 2
    while candidate.exists():
        candidate = parent / f"{base}-{index}"
        index += 1
    return candidate


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_json(path: Path, doc: Any) -> None:
    _atomic_write(path, json.dumps(doc, ensure_ascii=False, indent=2))


def _load_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise ProjectError(f"{label}不存在：{path}")
    try:
        # utf-8-sig 兼容 Windows 工具写出的 BOM（外部 Concat 工程常见）。
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProjectError(f"{label}不是合法 JSON：{path}（{exc}）") from exc


def _load_package(package: str | Path) -> Path:
    pkg = Path(package).expanduser()
    if pkg.is_file():
        raise ProjectError(f"项目包必须是目录，而不是文件：{pkg}")
    if not (pkg / PROJECT_FILE).is_file():
        hint = ""
        if (pkg / "project.ir.json").is_file():
            hint = "（这是 Concat 工程目录，不是 AgentCut 项目包）"
        raise ProjectError(f"不是有效的项目包：{pkg}{hint}")
    return pkg


def _normalize_timeline(doc: dict[str, Any]) -> dict[str, Any]:
    """迁移旧 IR 到 v2，并做保存前的强校验。"""
    out = copy.deepcopy(doc)
    if migrate.needs_migration(out):
        out = migrate.migrate_doc(out, validate=False)
    try:
        V2Plan.from_dict(out).validate()
    except PlanError as exc:
        raise ProjectError(f"IR 不合法：{exc}") from exc
    return out


def default_ui() -> dict[str, Any]:
    return {
        "playhead": 0.0,
        "zoom": 1.0,
        "scroll": 0.0,
        "selected": [],
        "activeTrack": None,
        "panelHeights": {},
        "savedAt": now_iso(),
    }


def empty_timeline(name: str, width: int = 1920, height: int = 1080,
                   fps: float = 30) -> dict[str, Any]:
    return {
        "irVersion": "2.0",
        "project": {
            "name": name,
            "fps": int(fps),
            "width": int(width),
            "height": int(height),
            "colorSpace": "sdr",
            "audioSampleRate": 48000,
        },
        "media": [],
        "tracks": [],
        "clips": [],
        "titles": [],
        "captions": [],
        "markers": [],
        "render": {},
        "overrides": [],
    }


def _timeline_duration(doc: dict[str, Any]) -> float:
    try:
        return round(V2Plan.from_dict(doc).duration, 3)
    except (PlanError, KeyError, TypeError, ValueError):
        ends = [
            float(c.get("tlIn") or 0) + float(c.get("duration") or 0)
            for c in doc.get("clips") or []
        ]
        ends += [float(t.get("tlOut") or 0) for t in doc.get("titles") or []]
        return round(max(ends) if ends else 0.0, 3)


def _quality_badge(package: Path) -> str | None:
    report = package / "imitation-report.json"
    if not report.is_file():
        return None
    try:
        doc = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    gate = doc.get("qualityGate") or {}
    mode = gate.get("deliveryMode") or doc.get("deliveryMode")
    return mode if mode in ("minimal", "review") else None


def summary(package: str | Path, project: dict | None = None,
            timeline: dict | None = None) -> dict[str, Any]:
    pkg = Path(package)
    proj = project if project is not None else _load_json(
        pkg / PROJECT_FILE, "project.json")
    doc = timeline if timeline is not None else _load_json(
        pkg / TIMELINE_FILE, "timeline.ir.json")
    p = doc.get("project") or {}
    return {
        "package": str(pkg),
        "name": proj.get("name") or _package_name(pkg),
        "width": int(p.get("width") or proj.get("width") or 0),
        "height": int(p.get("height") or proj.get("height") or 0),
        "fps": p.get("fps") or proj.get("fps"),
        "duration": _timeline_duration(doc),
        "clips": len(doc.get("clips") or []),
        "tracks": len(doc.get("tracks") or []),
        "media": len(doc.get("media") or []),
        "quality": _quality_badge(pkg),
        "updatedAt": proj.get("updatedAt"),
        "createdAt": proj.get("createdAt"),
    }


# ---------------------------------------------------------------- 新建 / 打开

def new_project(parent: str | Path, name: str = "未命名项目",
                timeline: dict | None = None, width: int = 1920,
                height: int = 1080, fps: float = 30,
                material_root: str | None = None,
                ui: dict | None = None,
                home: str | Path | None = None) -> dict:
    """在 parent 下创建 `<name>.agentcut/`，同名自动加序号。"""
    base = Path(parent).expanduser()
    base.mkdir(parents=True, exist_ok=True)
    # 统一成规范路径（展开 8.3 短名与 junction）：否则同一个工程会以
    # `RUNNER~1` / `runneradmin` 两种字符串出现在接口返回与最近项目里。
    base = base.resolve()
    safe = _safe_name(name)
    package = _unique_package(base, safe)

    if timeline is None:
        doc = empty_timeline(safe, width=width, height=height, fps=fps)
    else:
        doc = _normalize_timeline(timeline)
        doc.setdefault("project", {})
        doc["project"]["name"] = safe
        doc["project"]["width"] = int(doc["project"].get("width") or width)
        doc["project"]["height"] = int(doc["project"].get("height") or height)
        doc["project"]["fps"] = doc["project"].get("fps") or fps

    package.mkdir(parents=True)
    (package / SNAPSHOT_DIR).mkdir()
    (package / RENDERS_DIR).mkdir()

    ts = now_iso()
    project = {
        "schemaVersion": SCHEMA_VERSION,
        "name": safe,
        "createdAt": ts,
        "updatedAt": ts,
        "openedAt": ts,
        "sessionStartedAt": ts,
        "lastCleanExitAt": None,
        "app": "AgentCut",
        "width": int(doc["project"].get("width") or width),
        "height": int(doc["project"].get("height") or height),
        "fps": doc["project"].get("fps") or fps,
        "materialRoot": str(material_root) if material_root else None,
    }
    ui_doc = ui or default_ui()
    _atomic_json(package / TIMELINE_FILE, doc)
    _atomic_json(package / UI_FILE, ui_doc)
    _atomic_json(package / PROJECT_FILE, project)

    if home is not None:
        touch_recent(package, home=home, project=project, timeline=doc)
    return {
        "package": str(package),
        "project": project,
        "timeline": doc,
        "ui": ui_doc,
        "summary": summary(package, project, doc),
    }


def open_project(package: str | Path, home: str | Path | None = None,
                 validate: bool = True) -> dict:
    """读取项目包；迁移旧 IR，记录会话开始并返回缺失素材。"""
    pkg = _load_package(package)
    project = _load_json(pkg / PROJECT_FILE, "project.json")
    timeline = _load_json(pkg / TIMELINE_FILE, "timeline.ir.json")
    ui = _load_json(pkg / UI_FILE, "ui.json") if (pkg / UI_FILE).is_file() \
        else default_ui()

    migrated = migrate.needs_migration(timeline)
    if migrated:
        timeline = migrate.migrate_doc(timeline, validate=False)
    if validate:
        timeline = _normalize_timeline(timeline)

    recovery = status(pkg)
    ts = now_iso()
    project.update({
        "schemaVersion": SCHEMA_VERSION,
        "openedAt": ts,
        "sessionStartedAt": ts,
        "lastCleanExitAt": None,
        "updatedAt": project.get("updatedAt") or ts,
    })
    p = timeline.get("project") or {}
    project["width"] = int(p.get("width") or project.get("width") or 0)
    project["height"] = int(p.get("height") or project.get("height") or 0)
    project["fps"] = p.get("fps") or project.get("fps")
    _atomic_json(pkg / PROJECT_FILE, project)

    if home is not None:
        touch_recent(pkg, home=home, project=project, timeline=timeline)

    return {
        "package": str(pkg),
        "project": project,
        "timeline": timeline,
        "ui": ui,
        "migrated": migrated,
        "recovery": recovery,
        "missingMedia": missing_media(timeline, pkg),
        "snapshots": list_snapshots(pkg),
        "summary": summary(pkg, project, timeline),
    }


def close_project(package: str | Path) -> dict:
    """标记正常退出；之后启动不会误报崩溃恢复。"""
    pkg = _load_package(package)
    project = _load_json(pkg / PROJECT_FILE, "project.json")
    ts = now_iso()
    project["lastCleanExitAt"] = ts
    project["sessionStartedAt"] = None
    project["updatedAt"] = ts
    _atomic_json(pkg / PROJECT_FILE, project)
    return project


# ---------------------------------------------------------------- 保存

def save_project(package: str | Path, timeline: dict,
                 ui: dict | None = None, meta: dict | None = None,
                 snapshot: bool = False, keep: int = SNAPSHOT_KEEP) -> dict:
    """校验后原子写 timeline.ir.json；不合法时不覆盖磁盘版本。"""
    pkg = _load_package(package)
    doc = _normalize_timeline(timeline)
    project = _load_json(pkg / PROJECT_FILE, "project.json")

    _atomic_json(pkg / TIMELINE_FILE, doc)
    ui_doc = None
    if ui is not None:
        ui_doc = dict(ui)
        ui_doc["savedAt"] = now_iso()
        _atomic_json(pkg / UI_FILE, ui_doc)

    ts = now_iso()
    p = doc.get("project") or {}
    project["updatedAt"] = ts
    project["schemaVersion"] = SCHEMA_VERSION
    project["width"] = int(p.get("width") or project.get("width") or 0)
    project["height"] = int(p.get("height") or project.get("height") or 0)
    project["fps"] = p.get("fps") or project.get("fps")
    for key in ("name", "materialRoot"):
        if meta and key in meta and meta[key] is not None:
            project[key] = meta[key]
    _atomic_json(pkg / PROJECT_FILE, project)

    snap = None
    if snapshot:
        snap = save_snapshot(pkg, doc, ui=ui_doc, keep=keep)
    return {
        "package": str(pkg),
        "savedAt": ts,
        "snapshot": snap,
        "summary": summary(pkg, project, doc),
    }


def save_as(package: str | Path, target_dir: str | Path,
            name: str | None = None,
            home: str | Path | None = None) -> dict:
    """另存为新的项目包；目标同名时自动加序号，绝不覆盖。"""
    src = _load_package(package)
    project = _load_json(src / PROJECT_FILE, "project.json")
    timeline = _load_json(src / TIMELINE_FILE, "timeline.ir.json")
    ui = _load_json(src / UI_FILE, "ui.json") if (src / UI_FILE).is_file() \
        else default_ui()

    dest_parent = Path(target_dir).expanduser()
    dest_parent.mkdir(parents=True, exist_ok=True)
    dest_parent = dest_parent.resolve()
    new_name = _safe_name(name or project.get("name") or _package_name(src))
    dest = _unique_package(dest_parent, new_name)
    dest.mkdir(parents=True)
    (dest / SNAPSHOT_DIR).mkdir()
    (dest / RENDERS_DIR).mkdir()

    ts = now_iso()
    project = dict(project)
    project.update({
        "schemaVersion": SCHEMA_VERSION,
        "name": new_name,
        "createdAt": ts,
        "updatedAt": ts,
        "openedAt": ts,
        "sessionStartedAt": ts,
        "lastCleanExitAt": None,
        "copiedFrom": str(src),
    })
    p = timeline.get("project") or {}
    project["width"] = int(p.get("width") or project.get("width") or 0)
    project["height"] = int(p.get("height") or project.get("height") or 0)
    project["fps"] = p.get("fps") or project.get("fps")

    doc = _normalize_timeline(timeline)
    doc.setdefault("project", {})["name"] = new_name
    _atomic_json(dest / TIMELINE_FILE, doc)
    _atomic_json(dest / UI_FILE, ui)
    _atomic_json(dest / PROJECT_FILE, project)

    if home is not None:
        touch_recent(dest, home=home, project=project, timeline=doc)
    return {
        "package": str(dest),
        "project": project,
        "timeline": doc,
        "ui": ui,
        "summary": summary(dest, project, doc),
    }


# ---------------------------------------------------------------- 快照与恢复

def save_snapshot(package: str | Path, timeline: dict,
                  ui: dict | None = None, keep: int = SNAPSHOT_KEEP) -> dict:
    """写一份自动保存快照，并环形清理到 keep 份。"""
    pkg = _load_package(package)
    folder = pkg / SNAPSHOT_DIR
    folder.mkdir(exist_ok=True)
    stamp = _stamp()
    name = f"{stamp}.timeline.ir.json"
    index = 1
    while (folder / name).exists():
        name = f"{stamp}-{index}.timeline.ir.json"
        index += 1
    path = folder / name
    _atomic_json(path, timeline)
    if ui is not None:
        _atomic_json(folder / name.replace(".timeline.ir.json", ".ui.json"), ui)
    pruned = prune_snapshots(pkg, keep=keep)
    return {
        "name": name,
        "path": str(path),
        "savedAt": now_iso(),
        "pruned": pruned,
    }


def list_snapshots(package: str | Path) -> list[dict]:
    pkg = Path(package)
    folder = pkg / SNAPSHOT_DIR
    if not folder.is_dir():
        return []
    items = []
    for f in sorted(folder.glob("*.timeline.ir.json"), reverse=True):
        stat = f.stat()
        items.append({
            "name": f.name,
            "path": str(f),
            "size": stat.st_size,
            "savedAt": datetime.datetime.fromtimestamp(
                stat.st_mtime).astimezone().isoformat(timespec="seconds"),
        })
    return items


def snapshot_current(package: str | Path, keep: int = SNAPSHOT_KEEP) -> dict:
    """对磁盘上的当前时间线与 UI 打一份快照。"""
    pkg = _load_package(package)
    timeline = _load_json(pkg / TIMELINE_FILE, "timeline.ir.json")
    ui = _load_json(pkg / UI_FILE, "ui.json") if (pkg / UI_FILE).is_file() \
        else None
    return save_snapshot(pkg, timeline, ui=ui, keep=keep)


def prune_snapshots(package: str | Path, keep: int = SNAPSHOT_KEEP) -> list[str]:
    pkg = Path(package)
    folder = pkg / SNAPSHOT_DIR
    if not folder.is_dir():
        return []
    snaps = sorted(folder.glob("*.timeline.ir.json"), reverse=True)
    removed = []
    for old in snaps[max(0, keep):]:
        old.unlink(missing_ok=True)
        old.with_name(old.name.replace(".timeline.ir.json", ".ui.json")) \
            .unlink(missing_ok=True)
        removed.append(old.name)
    return removed


def status(package: str | Path) -> dict:
    """判断上次是否正常退出，并列出可用于恢复的快照。"""
    pkg = Path(package)
    project_path = pkg / PROJECT_FILE
    if not project_path.is_file():
        raise ProjectError(f"project.json 不存在：{pkg}")
    project = _load_json(project_path, "project.json")
    snaps = list_snapshots(pkg)
    last_clean = _parse_iso(project.get("lastCleanExitAt"))
    latest = _parse_iso(snaps[0]["savedAt"]) if snaps else None
    needs = bool(snaps) and (last_clean is None or (
        latest is not None and latest > last_clean))
    return {
        "package": str(pkg),
        "needsRecovery": needs,
        "lastCleanExitAt": project.get("lastCleanExitAt"),
        "sessionStartedAt": project.get("sessionStartedAt"),
        "latestSnapshot": snaps[0] if snaps else None,
        "snapshots": snaps,
    }


def read_snapshot(package: str | Path, name: str | None = None) -> dict:
    pkg = _load_package(package)
    folder = pkg / SNAPSHOT_DIR
    if name:
        path = folder / name
        if path.resolve().parent != folder.resolve():
            raise ProjectError("快照名称不能包含路径")
        candidates = [path]
    else:
        candidates = sorted(folder.glob("*.timeline.ir.json"), reverse=True)[:1]
    if not candidates or not candidates[0].is_file():
        raise ProjectError(f"快照不存在：{name or '（无快照）'}")
    path = candidates[0]
    timeline = _load_json(path, "快照")
    ui_path = path.with_name(path.name.replace(".timeline.ir.json", ".ui.json"))
    ui = _load_json(ui_path, "快照 UI") if ui_path.is_file() else None
    return {"name": path.name, "path": str(path),
            "timeline": timeline, "ui": ui}


def recover_project(package: str | Path, snapshot: str | None = None,
                    target_dir: str | Path | None = None,
                    home: str | Path | None = None) -> dict:
    """把指定快照另存为 `<名称>-recovered.agentcut`，不改原项目。"""
    src = _load_package(package)
    snap = read_snapshot(src, snapshot)
    doc = _normalize_timeline(snap["timeline"])
    ui = snap["ui"] if snap["ui"] is not None else (
        _load_json(src / UI_FILE, "ui.json")
        if (src / UI_FILE).is_file() else default_ui())

    parent = Path(target_dir).expanduser() if target_dir else src.parent
    parent.mkdir(parents=True, exist_ok=True)
    # 与 new_project 一致：父目录先规范化，返回值与最近项目里才不会出现
    # `RUNNER~1` / `runneradmin` 两种写法。
    parent = parent.resolve()
    dest = _unique_package(parent, f"{_package_name(src)}-recovered")

    old_project = _load_json(src / PROJECT_FILE, "project.json")
    ts = now_iso()
    project = dict(old_project)
    project.update({
        "schemaVersion": SCHEMA_VERSION,
        "name": _package_name(dest),
        "createdAt": ts,
        "updatedAt": ts,
        "openedAt": ts,
        "sessionStartedAt": ts,
        "lastCleanExitAt": None,
        "recoveredFrom": {
            "package": str(src),
            "snapshot": snap["name"],
            "at": ts,
        },
    })
    doc.setdefault("project", {})["name"] = project["name"]

    dest.mkdir(parents=True)
    (dest / SNAPSHOT_DIR).mkdir()
    (dest / RENDERS_DIR).mkdir()
    _atomic_json(dest / TIMELINE_FILE, doc)
    _atomic_json(dest / UI_FILE, ui)
    _atomic_json(dest / PROJECT_FILE, project)

    if home is not None:
        touch_recent(dest, home=home, project=project, timeline=doc)
    return {
        "package": str(dest),
        "project": project,
        "timeline": doc,
        "ui": ui,
        "recoveredFrom": project["recoveredFrom"],
        "summary": summary(dest, project, doc),
    }


# ---------------------------------------------------------------- 导入自动交付工程

def default_projects_dir(home: str | Path | None = None) -> Path:
    """默认项目存放目录：`<素材库 home>/projects`。"""
    base = Path(home).expanduser() if home else libdb.home()
    folder = base / PROJECTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def media_roots_path(home: str | Path | None = None) -> Path:
    base = Path(home).expanduser() if home else libdb.home()
    return base / MEDIA_ROOTS_FILE


def load_media_roots(home: str | Path | None = None) -> list[Path]:
    """读取已登记的素材根目录（导入的 Concat 工程目录等）。"""
    path = media_roots_path(home)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    items = raw if isinstance(raw, list) else []
    return [Path(str(item)) for item in items if str(item).strip()]


def register_media_root(root: str | Path,
                        home: str | Path | None = None) -> list[str]:
    """登记一个素材根目录，供媒体预览接口按白名单放行。"""
    path = media_roots_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    value = str(Path(root).expanduser().resolve())
    items = [str(p) for p in load_media_roots(home)]
    items = [p for p in items if os.path.normcase(p) != os.path.normcase(value)]
    items.insert(0, value)
    items = items[:MEDIA_ROOTS_LIMIT]
    _atomic_json(path, items)
    return items


def _resolve_import_source(source: str | Path) -> tuple[Path, Path]:
    """定位 Concat 工程目录及其 `project.ir.json`。

    支持三种来源：
      · 工程目录（含 `project.ir.json`）；
      · 工程目录（含唯一 `*.ir.json`）；
      · 直接指向某个 IR JSON 文件。
    """
    raw = Path(source).expanduser()
    if raw.is_dir():
        ir = raw / CONCAT_IR
        if ir.is_file():
            return raw, ir
        candidates = sorted(raw.glob("*.ir.json"))
        if len(candidates) == 1:
            return raw, candidates[0]
        raise ProjectError(f"目录中没有 {CONCAT_IR}：{raw}")
    if raw.is_file():
        return raw.parent, raw
    raise ProjectError(f"导入来源不存在：{raw}")


def _import_name(root: Path, doc: dict, requested: str | None) -> str:
    if requested and requested.strip():
        return _safe_name(requested)
    name = (doc.get("project") or {}).get("name")
    if name:
        return _safe_name(name)
    derived = _package_name(root)
    if derived.lower() in ("project", "agentcut", "out", "output"):
        derived = root.parent.name or "导入项目"
    return _safe_name(derived)


def import_project(source: str | Path, name: str | None = None,
                   parent: str | Path | None = None,
                   home: str | Path | None = None) -> dict:
    """把 Concat 工程的 `project.ir.json` 导入为 `.agentcut` 项目。

    · 旧 IR 自动迁移到 v2；
    · 相对素材路径按工程目录解析为绝对路径（不复制素材）；
    · 默认落在 `<素材库 home>/projects`，同名自动加序号。
    """
    root, ir_path = _resolve_import_source(source)
    doc = _load_json(ir_path, CONCAT_IR)
    if not isinstance(doc, dict):
        raise ProjectError(f"{CONCAT_IR} 必须是 JSON 对象：{ir_path}")
    if migrate.needs_migration(doc):
        doc = migrate.migrate_doc(doc, validate=False)

    for media in doc.get("media") or []:
        for key in ("path", "proxy"):
            raw = media.get(key)
            if not raw:
                continue
            target = Path(raw).expanduser()
            if not target.is_absolute():
                media[key] = str((root / target).resolve())

    doc = _normalize_timeline(doc)
    project_name = _import_name(root, doc, name)
    target_parent = Path(parent).expanduser() if parent \
        else default_projects_dir(home)
    # 导入工程的素材通常在任意目录；登记后媒体预览才可按白名单读取。
    register_media_root(root, home=home)

    info = new_project(
        target_parent, name=project_name, timeline=doc,
        material_root=str(root), home=home)
    opened = open_project(info["package"], home=home)
    opened["importedFrom"] = {
        "source": str(root),
        "ir": str(ir_path),
        "name": project_name,
    }
    return opened


# ---------------------------------------------------------------- 缺失素材

def _media_ok(package: Path | None, raw: str | None) -> bool:
    if not raw:
        return False
    p = Path(raw).expanduser()
    if not p.is_absolute() and package is not None:
        p = package / p
    return p.exists()


def missing_media(timeline: dict, package: str | Path | None = None) -> list[dict]:
    """列出时间线里指向不存在文件的素材（path 与 proxy 都缺失）。"""
    pkg = Path(package) if package else None
    items = []
    for m in timeline.get("media") or []:
        path = m.get("path")
        proxy = m.get("proxy")
        if _media_ok(pkg, path) or _media_ok(pkg, proxy):
            continue
        items.append({
            "id": m.get("id"),
            "path": path,
            "proxy": proxy,
            "basename": Path(path).name if path else "",
        })
    return items


def relink_media(package: str | Path, mapping: dict[str, str]) -> dict:
    """按 media id 或旧路径重链素材，写回前重新校验 IR。"""
    pkg = _load_package(package)
    timeline = _load_json(pkg / TIMELINE_FILE, "timeline.ir.json")
    doc = copy.deepcopy(timeline)
    changed = []
    for m in doc.get("media") or []:
        mid = str(m.get("id"))
        old = m.get("path") or ""
        new = mapping.get(mid) or mapping.get(old)
        if not new:
            continue
        target = Path(new).expanduser()
        if not target.exists():
            raise ProjectError(f"重链目标不存在：{new}")
        m["path"] = str(target)
        if m.get("proxy") and not _media_ok(None, m.get("proxy")):
            m.pop("proxy", None)
        changed.append({"id": mid, "from": old, "to": str(target)})
    if not changed:
        raise ProjectError("没有匹配到要重链的素材（用 media id 或旧路径作键）")

    doc = _normalize_timeline(doc)
    _atomic_json(pkg / TIMELINE_FILE, doc)
    project = _load_json(pkg / PROJECT_FILE, "project.json")
    project["updatedAt"] = now_iso()
    _atomic_json(pkg / PROJECT_FILE, project)
    return {
        "package": str(pkg),
        "changed": changed,
        "missingMedia": missing_media(doc, pkg),
        "timeline": doc,
        "summary": summary(pkg, project, doc),
    }


# ---------------------------------------------------------------- 最近项目

def recent_path(home: str | Path | None = None) -> Path:
    base = Path(home).expanduser() if home else libdb.home()
    base.mkdir(parents=True, exist_ok=True)
    return base / RECENT_FILE


def load_recent(home: str | Path | None = None, limit: int = RECENT_LIMIT) -> dict:
    path = recent_path(home)
    items: list[dict] = []
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = [i for i in raw if isinstance(i, dict)]
        except (OSError, json.JSONDecodeError):
            items = []
    for item in items:
        item["missing"] = not (Path(item.get("package") or "") /
                               PROJECT_FILE).is_file()
    items.sort(key=lambda i: i.get("openedAt") or "", reverse=True)
    return {"home": str(path.parent), "file": str(path),
            "items": items[:limit]}


def _save_recent(path: Path, items: list[dict]) -> None:
    _atomic_json(path, items)


def touch_recent(package: str | Path, home: str | Path | None = None,
                 project: dict | None = None,
                 timeline: dict | None = None) -> dict:
    """把项目写入最近列表（去重后置顶）。"""
    pkg = Path(package).expanduser().resolve()
    data = summary(pkg, project, timeline)
    path = recent_path(home)
    raw = []
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                raw = [i for i in loaded if isinstance(i, dict)]
        except (OSError, json.JSONDecodeError):
            raw = []
    key = os.path.normcase(str(pkg))
    raw = [i for i in raw
           if os.path.normcase(str(Path(i.get("package") or ""))) != key]
    item = {
        "package": str(pkg),
        "name": data["name"],
        "width": data["width"],
        "height": data["height"],
        "fps": data["fps"],
        "duration": data["duration"],
        "quality": data["quality"],
        "updatedAt": data["updatedAt"],
        "openedAt": now_iso(),
    }
    raw.insert(0, item)
    _save_recent(path, raw[:RECENT_LIMIT])
    return item


def remove_recent(package: str | Path,
                  home: str | Path | None = None) -> dict:
    pkg = Path(package).expanduser().resolve()
    path = recent_path(home)
    key = os.path.normcase(str(pkg))
    items = []
    removed = 0
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                items = [i for i in loaded if isinstance(i, dict)]
        except (OSError, json.JSONDecodeError):
            items = []
    kept = []
    for item in items:
        if os.path.normcase(str(Path(item.get("package") or ""))) == key:
            removed += 1
        else:
            kept.append(item)
    _save_recent(path, kept)
    return {"removed": removed, "items": kept}


__all__ = [
    "ProjectError", "SUFFIX", "SCHEMA_VERSION", "SNAPSHOT_KEEP",
    "new_project", "open_project", "close_project", "save_project",
    "save_as", "save_snapshot", "snapshot_current", "list_snapshots",
    "prune_snapshots", "status", "read_snapshot", "recover_project",
    "missing_media", "relink_media", "recent_path", "load_recent",
    "touch_recent", "remove_recent", "summary", "default_ui",
    "empty_timeline", "now_iso", "default_projects_dir", "import_project",
    "media_roots_path", "load_media_roots", "register_media_root",
    "PROJECTS_DIR", "CONCAT_IR", "MEDIA_ROOTS_FILE",
]
