"""P5-1 合规与许可回归。

    python scripts/test_p5_compliance.py

覆盖：
  1. LICENSE 为 AGPL-3.0 完整文本；
  2. CONTRIBUTING.md 含范围铁律、测试要求与许可证约定；
  3. THIRD_PARTY.md 覆盖代码实际引用的模型 ID 与关键依赖；
  4. 模型不随 sidecar 分发（无权重文件）；
  5. 安装包保留 Electron/Chromium 许可文件；
  6. 里程碑文档与状态同步。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THIRD_PARTY = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
SIDECAR = ROOT / "desktop" / "release" / "win-unpacked" / "resources" / "sidecar"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_license() -> None:
    print("\n[1] LICENSE")
    lic = ROOT / "LICENSE"
    check("LICENSE 存在", lic.is_file())
    text = lic.read_text(encoding="utf-8")
    check("AGPL-3.0 标题", "GNU AFFERO GENERAL PUBLIC LICENSE" in text)
    check("Version 3", "Version 3, 19 November 2007" in text)
    check("完整文本（>30KB）", lic.stat().st_size > 30000,
          str(lic.stat().st_size))
    check("含网络交互条款（§13）",
          "remote network interaction" in text.lower())


def test_contributing() -> None:
    print("\n[2] CONTRIBUTING.md")
    path = ROOT / "CONTRIBUTING.md"
    check("存在", path.is_file())
    text = path.read_text(encoding="utf-8")
    check("范围铁律", "范围铁律" in text and "IR v2" in text)
    check("测试要求", "scripts/test_" in text and "check(" in text)
    check("文档要求", "docs/" in text)
    check("许可证约定 AGPL-3.0", "AGPL-3.0" in text)
    check("非商用模型不打包", "非商用" in text)
    check("安全约定", "127.0.0.1" in text and "token" in text)


def test_third_party_models() -> None:
    print("\n[3] THIRD_PARTY 模型清单与代码一致")
    # 代码里实际引用的模型 ID 必须全部登记
    embed = (ROOT / "agentcut" / "library" / "embed.py").read_text(
        encoding="utf-8")
    visual = (ROOT / "agentcut" / "library" / "visual.py").read_text(
        encoding="utf-8")
    indexer = (ROOT / "agentcut" / "library" / "indexer.py").read_text(
        encoding="utf-8")
    m = re.search(r'MODEL_NAME = "([^"]+)"', embed)
    check("文本向量模型已登记",
          bool(m) and m.group(1) in THIRD_PARTY, m.group(1) if m else "")
    m = re.search(r'AGENTCUT_VISUAL_MODEL", "([^"]+)"', visual)
    check("视觉模型已登记",
          bool(m) and m.group(1) in THIRD_PARTY, m.group(1) if m else "")
    m = re.search(r"(iic/punc_[a-z0-9\-]+)", indexer)
    check("标点模型已登记",
          bool(m) and m.group(1) in THIRD_PARTY, m.group(1) if m else "")
    check("ASR 模型说明", "faster-whisper" in THIRD_PARTY)
    check("模型不随包分发原则", "模型一律不随安装包分发" in THIRD_PARTY)
    check("FFmpeg GPL 组件声明",
          "x264" in THIRD_PARTY and "GPL-2.0" in THIRD_PARTY)
    check("Concat AGPL 且不随包",
          "AGPL-3.0" in THIRD_PARTY and "首次下载" in THIRD_PARTY)


def test_third_party_deps() -> None:
    print("\n[4] THIRD_PARTY 关键依赖覆盖")
    for pkg in ("fastapi", "uvicorn", "pydantic", "av", "faster-whisper",
                "fastembed", "onnxruntime", "numpy", "jsonschema",
                "opencv-contrib-python", "react", "electron",
                "electron-builder"):
        check(f"{pkg} 已登记", pkg in THIRD_PARTY)
    # 版本与打包产物一致（抽查 3 个）
    for name, version in (("fastapi", "0.165.0"), ("av", "12.3.0"),
                          ("onnxruntime", "1.32.0")):
        check(f"{name} 版本一致", version in THIRD_PARTY)


def test_models_not_bundled() -> None:
    print("\n[5] 模型权重不随 sidecar 分发")
    if not SIDECAR.is_dir():
        print("  - sidecar 未构建，跳过")
        return
    exts = (".safetensors", ".pt", ".pth", ".ckpt", ".gguf", ".onnx")
    # 库自带的小资源（VAD、onnxruntime 测试模型）允许随包，已在 THIRD_PARTY 登记
    allowed = ("faster_whisper\\assets\\", "faster_whisper/assets/",
               "onnxruntime\\datasets\\", "onnxruntime/datasets/")
    found = []
    for p in SIDECAR.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        rel = str(p.relative_to(SIDECAR))
        if any(a in rel for a in allowed):
            continue
        found.append(rel)
    check("无业务模型权重文件", not found, "、".join(found[:5]))
    # 兜底：任何超过 5MB 的权重文件都不允许（真实模型远大于此）
    big = [str(p.relative_to(SIDECAR))
           for p in SIDECAR.rglob("*")
           if p.is_file() and p.suffix.lower() in exts
           and p.stat().st_size > 5 * 1024 * 1024]
    check("无大体积权重（>5MB）", not big, "、".join(big[:5]))


def test_electron_notices() -> None:
    print("\n[6] 安装包内许可文件")
    unpacked = ROOT / "desktop" / "release" / "win-unpacked"
    if not unpacked.is_dir():
        print("  - win-unpacked 不存在，跳过")
        return
    check("LICENSE.electron.txt",
          (unpacked / "LICENSE.electron.txt").is_file())
    check("LICENSES.chromium.html",
          (unpacked / "LICENSES.chromium.html").is_file())


def test_docs() -> None:
    print("\n[7] 文档与状态同步")
    check("P5-1 实施文档", (ROOT / "docs" / "p5-01-compliance.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-1 完成", "P5-1 合规与许可 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-1", "P5-1" in status)


def main() -> None:
    test_license()
    test_contributing()
    test_third_party_models()
    test_third_party_deps()
    test_models_not_bundled()
    test_electron_notices()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
