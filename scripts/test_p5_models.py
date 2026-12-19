"""P5-4 模型清单与 Concat 下载来源回归。

    python scripts/test_p5_models.py

覆盖：
  1. models.json 结构与许可合法（仅商用友好许可证）；
  2. 清单里每个模型都能被代码里的 MODEL_DEFS 对上（反之亦然）；
  3. 已安装模型的 SHA256 可核验，且与登记一致；
  4. 改一个字节会被判为 mismatch（防伪造）；
  5. 非商用许可会被拒绝（不允许进入清单/加载）；
  6. 服务层 status 暴露 license/source/manifestStatus；
  7. Concat 清单：status/files/mirrors/offline 结构合法，且
     无来源时能用同目录离线包；
  8. 文档与状态同步。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.services import model_manifest, models  # noqa: E402

MANIFEST = ROOT / "models.json"
CONCAT_MANIFEST = ROOT / "desktop" / "packaging" / "concat-manifest.json"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_manifest_valid() -> None:
    print("\n[1] models.json 结构与许可")
    doc = model_manifest.load()
    issues = model_manifest.validate(doc)
    check("结构校验通过", not issues, "；".join(issues[:5]))
    check("至少 4 个模型", len(doc["models"]) >= 4)
    for item in doc["models"]:
        check(f"{item['id']} 许可允许商用",
              model_manifest.license_allowed(item["license"]),
              item["license"])
        check(f"{item['id']} 有来源地址",
              bool((item.get("source") or {}).get("url")))


def test_ids_match_code() -> None:
    print("\n[2] 清单与代码 MODEL_DEFS 对齐")
    doc = model_manifest.load()
    manifest_ids = {m["id"] for m in doc["models"]}
    code_ids = {d["id"] for d in models.MODEL_DEFS}
    check("清单 ID 与代码一致", manifest_ids == code_ids,
          f"仅清单 {sorted(manifest_ids - code_ids)}；"
          f"仅代码 {sorted(code_ids - manifest_ids)}")


def test_installed_verified() -> None:
    print("\n[3] 已安装模型的 SHA256 核验")
    doc = model_manifest.load()
    results = {r["id"]: r for r in
               (model_manifest.verify_entry(m, models._detect)
                for m in doc["models"])}
    installed = [m for m in doc["models"]
                 if models._detect(m["kind"]) is not None]
    if not installed:
        # CI/干净环境没有模型缓存，跳过本组（清单本身仍由 [1] 校验）
        print("  - 本机未安装任何模型，跳过 SHA256 核验（CI 正常现象）")
        verified = [m for m in doc["models"] if m.get("status") == "verified"]
        check("清单中已登记过 SHA256", bool(verified),
              str([m["id"] for m in doc["models"]]))
        return
    for item in installed:
        info = results[item["id"]]
        if not info["checked"]:
            print(f"  - {item['id']} 尚未登记文件（缓存为空），跳过")
            continue
        check(f"{item['id']} 核验无差异", info["status"] == "verified",
              "；".join(info["mismatches"][:3]))
    verified = [m for m in doc["models"] if m.get("status") == "verified"]
    check("清单中至少一个模型已登记 SHA256", bool(verified),
          str([m["id"] for m in doc["models"]]))


def test_tamper_detected() -> None:
    print("\n[4] 篡改检测")
    with tempfile.TemporaryDirectory(prefix="agentcut-p54-") as tmp:
        base = Path(tmp)
        folder = base / "model"
        folder.mkdir()
        file = folder / "weights.bin"
        file.write_bytes(b"original-bytes")
        item = {
            "id": "probe", "kind": "text",
            "files": model_manifest.collect_files(folder),
        }
        check("登记成功", len(item["files"]) == 1)
        ok = model_manifest.verify_entry(
            item, lambda kind: folder if kind == "text" else None)
        check("未被改动时 verified", ok["status"] == "verified", ok["status"])
        file.write_bytes(b"tampered-bytes")
        bad = model_manifest.verify_entry(
            item, lambda kind: folder if kind == "text" else None)
        check("改动后 mismatch", bad["status"] == "mismatch", bad["status"])


def test_license_gate() -> None:
    print("\n[5] 非商用许可拦截")
    check("MIT 允许", model_manifest.license_allowed("MIT"))
    check("Apache-2.0 允许", model_manifest.license_allowed("Apache-2.0"))
    check("CC-BY-4.0 允许", model_manifest.license_allowed("CC-BY-4.0"))
    check("NC 拒绝", not model_manifest.license_allowed("CC-BY-NC-4.0"))
    check("unknown 拒绝", not model_manifest.license_allowed("unknown"))
    check("空许可拒绝", not model_manifest.license_allowed(""))

    doc = {
        "kind": "agentcut_model_manifest",
        "models": [{
            "id": "bad", "kind": "asr", "label": "坏模型",
            "model": "x", "license": "CC-BY-NC-4.0",
            "source": {"url": "https://example.com"}, "sizeMb": 1,
            "files": [],
        }],
    }
    issues = model_manifest.validate(doc)
    check("校验能拦下 NC 模型",
          any("许可证不允许" in x for x in issues), "；".join(issues))

    # 服务层加载闸门（只测闸门本身，不真正加载模型）
    original = models._manifest_entries
    models._manifest_entries = lambda: {"asr-base": {"license": "CC-BY-NC-4.0"}}
    try:
        try:
            models._license_gate("asr-base")
        except RuntimeError as exc:
            check("加载闸门拒绝 NC 模型", "许可证" in str(exc), str(exc))
        else:
            check("加载闸门拒绝 NC 模型", False, "未抛错")
        models._manifest_entries = lambda: {"asr-base": {"license": "MIT"}}
        models._license_gate("asr-base")
        check("加载闸门放行 MIT 模型", True)
    finally:
        models._manifest_entries = original


def test_service_status() -> None:
    print("\n[6] 服务层 status 暴露清单字段")
    summary = models._manifest_summary()
    check("summary 有 models", bool(summary.get("models")))
    first = summary["models"][0]
    for key in ("license", "licenseUrl", "sourceUrl", "manifestStatus"):
        check(f"包含 {key}", key in first)
    check("许可判定为 True", all(m["licenseAllowed"] for m in summary["models"]))


def test_concat_manifest() -> None:
    print("\n[7] Concat 清单与离线包")
    doc = json.loads(CONCAT_MANIFEST.read_text(encoding="utf-8"))
    check("版本 0.2.12", doc.get("version") == "0.2.12")
    check("声明 AGPL-3.0", doc.get("license") == "AGPL-3.0")
    check("status=ready", doc.get("status") == "ready", str(doc.get("status")))
    check("files/mirrors 为数组",
          isinstance(doc.get("files"), list)
          and isinstance(doc.get("mirrors"), list))
    files = doc.get("files") or []
    check("至少一个下载来源", bool(files))
    official = "02d15bed7961d6174d8c2c58b9748187051c332dbc749b8faee1ef39e8f9ad06"
    entry = files[0]
    check("来源指向官方 v0.2.12 安装器",
          entry.get("url") == "https://github.com/jub0t/Concat/releases/"
          "download/v0.2.12/Concat-0.2.12-windows-x86_64-setup.exe",
          str(entry.get("url"))[:100])
    check("SHA256 与官方 SHA256SUMS 一致",
          entry.get("sha256") == official, str(entry.get("sha256")))
    check("类型为 installer", entry.get("archive") == "installer")
    check("声明官方校验值地址", "SHA256SUMS" in str(doc.get("checksums")))
    check("声明 release 页面", "jub0t/Concat/releases" in
          str(doc.get("releasePage")))
    offline = doc.get("offline") or {}
    check("保留离线包字段", "archive" in offline)
    for item in files + (doc.get("mirrors") or []):
        check("来源带合法 sha256",
              isinstance(item.get("sha256"), str)
              and len(item["sha256"]) == 64, str(item)[:80])

    # 离线包能被 Node 端识别（用 node 跑一次最小脚本）
    import subprocess
    script = (
        "import {ensureConcat} from './electron/concat.mjs';"
        "import fs from 'node:fs';import path from 'node:path';"
        "import os from 'node:os';import crypto from 'node:crypto';"
        "const root=fs.mkdtempSync(path.join(os.tmpdir(),'ac54-'));"
        "const off=path.join(root,'concat-0.2.12-win64.bin');"
        "fs.writeFileSync(off,'offline-binary');"
        "const sha=crypto.createHash('sha256').update(fs.readFileSync(off))"
        ".digest('hex');"
        "fs.writeFileSync(path.join(root,'concat-manifest.json'),"
        "JSON.stringify({version:'0.2.12',executable:'concat.exe',"
        "status:'unset',files:[],mirrors:[],offline:{"
        "archive:'concat-0.2.12-win64.bin',format:'none',sha256:sha}}));"
        "const r=await ensureConcat({manifestPath:path.join(root,"
        "'concat-manifest.json'),targetDir:path.join(root,'target')});"
        "console.log('RESULT',r.ok,fs.readFileSync(r.binary,'utf-8'));"
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(ROOT / "desktop"), capture_output=True, text=True,
        timeout=120)
    check("离线包安装成功",
          result.returncode == 0 and "RESULT true offline-binary"
          in result.stdout, (result.stdout + result.stderr)[-400:])


def test_docs() -> None:
    print("\n[8] 文档与状态同步")
    check("P5-4 实施文档",
          (ROOT / "docs" / "p5-04-models-concat.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-4 完成", "P5-4 模型与 Concat 清单 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-4", "P5-4" in status)
    third = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    check("THIRD_PARTY 指向 models.json", "models.json" in third)


def main() -> None:
    test_manifest_valid()
    test_ids_match_code()
    test_installed_verified()
    test_tamper_detected()
    test_license_gate()
    test_service_status()
    test_concat_manifest()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
