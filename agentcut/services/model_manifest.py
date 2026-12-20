"""模型清单（models.json）：来源、许可证与本地文件校验。

职责边界：
  · 只登记「模型从哪来、许可是否允许商用、本地文件是否与登记一致」；
  · 下载仍由上游库（faster-whisper / fastembed / modelscope）负责，
    本模块不实现 HTTP 下载，也不打包模型；
  · 未安装的模型保持 `status=unverified`，不伪造 SHA256。

`models.json` 位于工程根，字段说明见 `docs/p5-04-models-concat.md`。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_NAME = "models.json"

# 允许的许可证前缀（与 THIRD_PARTY.md 的判定一致）
ALLOWED_LICENSES = ("MIT", "Apache-2.0", "BSD", "CC0", "CC-BY", "MPL-2.0")
# 出现即拒绝：非商用/研究限制/来源不明
BLOCKED_HINTS = ("noncommercial", "non-commercial", "nc-", "research only",
                 "unknown", "proprietary")

Resolver = Callable[[str], "Path | None"]


def manifest_path(base: Path | None = None) -> Path:
    return (base or ROOT) / MANIFEST_NAME


def load(path: Path | None = None) -> dict:
    file = path or manifest_path()
    if not file.is_file():
        raise FileNotFoundError(f"缺少模型清单：{file}")
    doc = json.loads(file.read_text(encoding="utf-8-sig"))
    if doc.get("kind") != "agentcut_model_manifest":
        raise ValueError(f"{file} 不是 agentcut_model_manifest")
    return doc


def entry(doc: dict, model_id: str) -> dict:
    for item in doc.get("models") or []:
        if item.get("id") == model_id:
            return item
    raise KeyError(f"清单中没有模型 {model_id}")


def license_allowed(license_text: str) -> bool:
    text = (license_text or "").strip()
    if not text:
        return False
    low = text.lower()
    # 按非字母数字切词，避免 "CC-BY-NC-4.0" 这类写法漏检
    tokens = [t for t in re.split(r"[^a-z0-9]+", low) if t]
    if "nc" in tokens or "noncommercial" in tokens:
        return False
    if "researchonly" in tokens or "research" in tokens and "only" in tokens:
        return False
    if any(hint in low for hint in ("proprietary", "unknown")):
        return False
    return any(text.upper().startswith(x.upper()) for x in ALLOWED_LICENSES)


def validate(doc: dict) -> list[str]:
    """结构 + 许可校验；返回问题列表，空表示通过。"""
    issues: list[str] = []
    models = doc.get("models")
    if not isinstance(models, list) or not models:
        return ["models 必须是非空数组"]
    seen: set[str] = set()
    for item in models:
        mid = item.get("id")
        if not mid:
            issues.append("存在缺少 id 的模型")
            continue
        if mid in seen:
            issues.append(f"{mid} 重复")
        seen.add(mid)
        for key in ("kind", "label", "model", "license", "source", "sizeMb"):
            if not item.get(key):
                issues.append(f"{mid} 缺少 {key}")
        lic = str(item.get("license") or "")
        if lic and not license_allowed(lic):
            issues.append(f"{mid} 许可证不允许：{lic}")
        source = item.get("source") or {}
        if source and not (source.get("url") or source.get("repo")):
            issues.append(f"{mid} 缺少来源地址")
        files = item.get("files")
        if not isinstance(files, list):
            issues.append(f"{mid} files 必须是数组")
        for f in files or []:
            sha = f.get("sha256")
            if sha is not None and not (isinstance(sha, str) and len(sha) == 64):
                issues.append(f"{mid} 文件 {f.get('path')} 的 sha256 非法")
    return issues


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_files(folder: Path, *, limit: int = 400) -> list[dict]:
    """列出模型目录中的文件及其 SHA256（跳过缓存元数据与空文件）。"""
    out: list[dict] = []
    for file in sorted(folder.rglob("*")):
        if not file.is_file() or file.stat().st_size == 0:
            continue
        rel = file.relative_to(folder)
        # 只跳过模型目录内部的缓存元数据；祖先路径里含 .cache 是正常的。
        # files_metadata.json 是 fastembed 的下载索引，随下载批次/文件增减变化，
        # 不是模型权重，纳入哈希会让清单无谓失效。
        if (".cache" in rel.parts or file.name.endswith(".lock")
                or file.name == "files_metadata.json"):
            continue
        out.append({
            "path": rel.as_posix(),
            "bytes": file.stat().st_size,
            "sha256": _sha256_file(file),
        })
        if len(out) >= limit:
            break
    return out


def verify_entry(item: dict, resolve: Resolver) -> dict:
    """对照清单核验一个模型：installed / verified / mismatch / missing。"""
    folder = resolve(item.get("kind") or "")
    result = {
        "id": item.get("id"),
        "installed": folder is not None,
        "dir": str(folder) if folder else None,
        "status": "missing",
        "checked": 0,
        "mismatches": [],
    }
    if folder is None:
        return result

    declared = {f["path"]: f for f in (item.get("files") or [])
                if f.get("sha256")}
    if not declared:
        result["status"] = "unverified"
        return result

    root = Path(folder)
    result["checked"] = len(declared)
    for rel, spec in declared.items():
        file = root / rel
        if not file.is_file():
            result["mismatches"].append(f"{rel} 缺失")
            continue
        if file.stat().st_size != spec.get("bytes", file.stat().st_size):
            result["mismatches"].append(f"{rel} 大小不符")
            continue
        if _sha256_file(file) != spec["sha256"]:
            result["mismatches"].append(f"{rel} sha256 不符")
    result["status"] = "mismatch" if result["mismatches"] else "verified"
    return result


def refresh(doc: dict, resolve: Resolver, *, write: bool = False,
            path: Path | None = None, log=print) -> dict:
    """把本机已安装模型的文件与 SHA256 回写到清单。"""
    checked_at = datetime.now().isoformat(timespec="seconds")
    summary = {"verified": 0, "unverified": 0, "missing": 0, "mismatch": 0}
    for item in doc.get("models") or []:
        folder = resolve(item.get("kind") or "")
        if folder is None:
            item["status"] = "missing"
            item["checkedAt"] = checked_at
            summary["missing"] += 1
            log(f"  {item['id']}：未安装，跳过")
            continue
        files = collect_files(Path(folder))
        item["files"] = files
        item["status"] = "verified" if files else "unverified"
        item["checkedAt"] = checked_at
        summary[item["status"]] += 1
        log(f"  {item['id']}：{len(files)} 个文件已登记")

    doc["updatedAt"] = checked_at[:10]
    doc["verification"] = {
        "checkedAt": checked_at,
        "summary": summary,
    }
    if write:
        target = path or manifest_path()
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        log(f"  已写入 {target}")
    return summary


def summary(doc: dict) -> dict:
    """只读的清单概览，供服务与 UI 使用（不做哈希计算）。"""
    models = []
    for item in doc.get("models") or []:
        models.append({
            "id": item.get("id"),
            "label": item.get("label"),
            "model": item.get("model"),
            "license": item.get("license"),
            "licenseUrl": item.get("licenseUrl"),
            "sourceUrl": (item.get("source") or {}).get("url"),
            "sizeMb": item.get("sizeMb"),
            "manifestStatus": item.get("status") or "unverified",
            "checkedAt": item.get("checkedAt"),
            "fileCount": len(item.get("files") or []),
            "licenseAllowed": license_allowed(str(item.get("license") or "")),
        })
    return {"version": doc.get("version"), "models": models}


__all__ = [
    "MANIFEST_NAME", "ALLOWED_LICENSES", "manifest_path", "load", "entry",
    "license_allowed", "validate", "collect_files", "verify_entry",
    "refresh", "summary",
]
