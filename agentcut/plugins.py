"""最小插件接口：IR 后处理钩子。

设计取舍：
  · 只开放一个钩子 `post_assemble`——插件接收 IR v2 JSON，返回修改后的
    IR v2 JSON；不接触渲染、网络、素材上传，边界最小；
  · 插件必须带 `plugin.json` 清单（id/name/version/entry/hook），入口
    必须在插件目录内，禁止 `..` 穿越；
  · 输入输出都要通过 IR v2 校验，非法输出直接拒绝；
  · 只执行本地用户自己放置的插件，不做自动下载与静默安装。

目录约定：
  examples/plugins/<id>/plugin.json   仓库自带示例
  $AGENTCUT_HOME/plugins/<id>/plugin.json   用户安装
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .ir_v2 import V2Plan

MANIFEST_NAME = "plugin.json"
HOOKS = ("post_assemble",)
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
DEFAULT_TIMEOUT = 30


class PluginError(RuntimeError):
    """插件清单或执行失败。"""


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def plugin_dirs() -> list[Path]:
    """插件搜索目录，按优先顺序去重。"""
    dirs = [
        Path(os.environ.get("AGENTCUT_PLUGINS_DIR", "")) if
        os.environ.get("AGENTCUT_PLUGINS_DIR") else None,
        _root() / "examples" / "plugins",
        Path(os.environ.get("AGENTCUT_HOME", Path.home() / ".agentcut"))
        / "plugins",
    ]
    out: list[Path] = []
    for item in dirs:
        if item and item.is_dir() and item not in out:
            out.append(item)
    return out


def validate_manifest(raw: dict, folder: Path) -> list[str]:
    """返回问题列表；空表示合法。"""
    issues: list[str] = []
    if not isinstance(raw, dict):
        return ["plugin.json 必须是对象"]
    pid = str(raw.get("id") or "")
    if not ID_PATTERN.match(pid):
        issues.append("id 必须是小写字母/数字/._-，长度 2~64")
    for key in ("name", "version", "entry", "hook"):
        if not raw.get(key):
            issues.append(f"缺少 {key}")
    hook = str(raw.get("hook") or "")
    if hook and hook not in HOOKS:
        issues.append(f"不支持的 hook：{hook}（仅 {', '.join(HOOKS)}）")
    entry = str(raw.get("entry") or "")
    if entry:
        target = (folder / entry).resolve()
        try:
            target.relative_to(folder.resolve())
        except ValueError:
            issues.append("entry 不能指到插件目录之外")
        else:
            if not target.is_file():
                issues.append(f"entry 不存在：{entry}")
    if raw.get("network"):
        issues.append("插件不得声明网络访问（当前接口不支持）")
    return issues


def discover() -> list[dict[str, Any]]:
    """扫描所有插件目录，返回合法插件（附带问题清单）。"""
    found: dict[str, dict] = {}
    for base in plugin_dirs():
        for manifest in sorted(base.glob(f"*/{MANIFEST_NAME}")):
            folder = manifest.parent
            try:
                raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                found[f"invalid:{folder.name}"] = {
                    "id": folder.name, "name": folder.name, "valid": False,
                    "issues": [f"清单解析失败：{exc}"],
                    "dir": str(folder),
                }
                continue
            issues = validate_manifest(raw, folder)
            pid = str(raw.get("id") or folder.name)
            entry = {
                "id": pid,
                "name": raw.get("name"),
                "version": raw.get("version"),
                "hook": raw.get("hook"),
                "description": raw.get("description") or "",
                "author": raw.get("author") or "",
                "license": raw.get("license") or "",
                "dir": str(folder),
                "entry": str((folder / str(raw.get("entry") or "")).resolve()),
                "valid": not issues,
                "issues": issues,
            }
            # 同 id 时仓库示例优先（先扫到的覆盖后者）
            found.setdefault(pid, entry)
    return list(found.values())


def get(plugin_id: str) -> dict:
    for item in discover():
        if item["id"] == plugin_id:
            if not item["valid"]:
                raise PluginError(
                    f"插件 {plugin_id} 清单不合法：" + "；".join(item["issues"]))
            return item
    raise PluginError(f"未找到插件 {plugin_id}")


def _load_plan(path: Path) -> V2Plan:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    plan = V2Plan.from_dict(raw)
    plan.validate()
    return plan


def run(plugin_id: str, ir_path: str | Path, out_path: str | Path,
        *, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """执行插件钩子；返回 {ok, plugin, out, changed, heldMs}。"""
    item = get(plugin_id)
    source = Path(ir_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    _load_plan(source)  # 输入必须是合法 IR v2

    entry = Path(item["entry"])
    command = ([sys.executable, str(entry)] if entry.suffix.lower() == ".py"
               else [str(entry)])
    try:
        result = subprocess.run(
            command + [str(source)], cwd=item["dir"],
            capture_output=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PluginError(f"插件 {plugin_id} 超时（>{timeout}s）") from exc

    if result.returncode != 0:
        detail = (result.stderr or b"").decode("utf-8", "ignore")[-500:]
        raise PluginError(f"插件 {plugin_id} 退出码 {result.returncode}：{detail}")
    if len(result.stdout) > MAX_OUTPUT_BYTES:
        raise PluginError(f"插件输出过大（>{MAX_OUTPUT_BYTES} 字节）")

    try:
        payload = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise PluginError(f"插件输出不是合法 JSON：{exc}") from exc

    plan = V2Plan.from_dict(payload)
    plan.validate()  # 输出必须是合法 IR v2，否则拒绝

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(plan.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    before = json.loads(source.read_text(encoding="utf-8-sig"))
    after = json.loads(target.read_text(encoding="utf-8"))
    return {"ok": True, "plugin": plugin_id, "out": str(target),
            "changed": before != after}


__all__ = ["PluginError", "HOOKS", "plugin_dirs", "validate_manifest",
           "discover", "get", "run"]
