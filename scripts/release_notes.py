"""生成发布说明（release notes）。

    python scripts/release_notes.py --version v0.1.0
    python scripts/release_notes.py --version v0.1.0 `
        --artifact desktop/release/AgentCut-Setup-0.1.0.exe `
        --out docs/releases/v0.1.0.md

内容来源全部可追溯：
  · 阈值版本/指纹 ← agentcut/eval/quality.py
  · 公开评测结论 ← eval/public/report.json（存在时）
  · 发布评测结论 ← .agentcut/eval/release/release-report.json（存在时）
  · 安装包哈希   ← --artifact 实际计算
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.eval.quality import (  # noqa: E402
    THRESHOLDS_VERSION, thresholds_fingerprint,
)

KNOWN_ISSUES = [
    "安装包未做代码签名，SmartScreen 会提示「更多信息 → 仍要运行」。",
    "首次构建需要联网下载 Concat 0.2.12（约 97 MB，AGPL-3.0）；内网可改用离线包。",
    "主观质量（美学/usability/technical/景别）尚无人工校准：单人两轮自一致性 "
    "κ 0.34/0.39、ICC 0.33/0.56 未达门槛，本版只作参考，不计入发布结论。",
    "合成评测片段无声轨，基线 lowConfidenceRatio 超阈值属预期，不代表模型准确率。",
    "仅提供 Windows 10/11 x64 安装包；macOS/Linux 未验证。",
]

DELIVERED = [
    "项目主页与原生对话框：新建/打开/导入向导，双击 `.agentcut` 直接打开。",
    "任务持久化与重试：崩溃后标记「已中断」，任务中心可一键重试。",
    "模型与素材管理：检测/下载/索引重建、音乐目录扫描。",
    "导出链路：IR v2 → Concat → MP4/SRT/FCPXML，带自动备份与恢复。",
    "发布质量：阈值冻结 + 指纹、发布评测集、导出页质量结论面板。",
    "安全基线：sidecar 仅 127.0.0.1 + 一次性 token，Electron 隔离开启。",
]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _verdict_line(report: dict, label: str) -> list[str]:
    if not report:
        return [f"- {label}：报告未入库（运行 `scripts/build_release_eval.py` "
                "生成，口径见 `docs/quality-gate-0.1.md`）。"]
    verdict = report.get("verdict") or {}
    state = "通过" if verdict.get("ok") else "未通过"
    lines = [f"- {label}：**{state}**"]
    for reason in verdict.get("reasons") or []:
        lines.append(f"  - {reason}")
    return lines


def _subjective_lines(report: dict) -> list[str]:
    """主观质量的如实声明：当前一律按参考处理，不计入发布结论。"""
    ann = (report or {}).get("annotations") or {}
    if not ann:
        return ["- 主观质量：**未校准**（缺人工标注），仅作参考，不计入结论。"]
    if ann.get("mode") == "none":
        return ["- 主观质量：**未校准**（未提供人工标注，主观项按参考处理，"
                "不计入结论）。"]
    if ann.get("ok") and ann.get("gate"):
        return ["- 主观质量：已校准（κ/ICC 达标，计入结论）。"]
    issues = "；".join(ann.get("issues") or []) or "一致性未达标"
    return [f"- 主观质量：**未校准**（{issues}），仅作参考，不计入结论。"]


def build(version: str, artifact: Path | None = None,
          sha256: str = "", size_bytes: int = 0) -> str:
    fp = thresholds_fingerprint()
    public_report = _load_json(ROOT / "eval" / "public" / "report.json")
    release_report = _load_json(
        ROOT / "eval" / "release" / "release-report.json")
    if not release_report:
        release_report = _load_json(
            ROOT / ".agentcut" / "eval" / "release" / "release-report.json")

    lines = [
        f"# AgentCut {version}",
        "",
        f"> 发布状态：**beta** ｜ 构建日期：{date.today().isoformat()} ｜ "
        "许可证：AGPL-3.0",
        "",
        "本地优先的 AI 自动剪辑桌面应用。素材、索引、渲染全部在本机完成，"
        "不上传任何内容。",
        "",
        "## 本次交付",
        "",
    ]
    lines += [f"- {item}" for item in DELIVERED]

    lines += ["", "## 安装", "",
              "1. 下载 `AgentCut-Setup.exe`；",
              "2. Windows 若提示「已保护你的电脑」，点 **更多信息 → 仍要运行**"
              "（未签名安装包的常规提示）；",
              "3. 按向导安装（单用户、无需管理员权限，可自选目录）；",
              "4. 首次构建或导出时按提示下载 Concat 渲染引擎（AGPL-3.0，"
              "SHA256 校验）。",
              "",
              "## 质量结论", "",
              f"- 阈值版本：`{THRESHOLDS_VERSION}`，指纹 "
              f"`{fp[:12]}…`（完整值见报告）"]
    lines += _verdict_line(public_report, "公开评测集")
    lines += _verdict_line(release_report, "内部发布评测")
    lines += _subjective_lines(public_report)

    lines += ["", "## 性能基线", "",
              "- 打包态冷启动（热缓存）：约 2.4 s；",
              "- 首次安装后启动：约 10 s（解压与注册开销）；",
              "- 120 s 工程导出：≤ 120 s（P3 验收口径）。"]

    lines += ["", "## 已知问题", ""]
    lines += [f"- {item}" for item in KNOWN_ISSUES]

    lines += ["", "## 校验", ""]
    digest = sha256.strip().lower()
    size = size_bytes
    name = (artifact.name if artifact
            else f"AgentCut-Setup-{version.lstrip('v')}.exe")
    if artifact and artifact.is_file():
        digest = digest or _sha256(artifact)
        size = artifact.stat().st_size
    if digest:
        lines.append(f"- 文件：`{name}`")
        if size:
            lines.append(f"- 大小：{size:,} 字节")
        lines.append(f"- SHA256：`{digest}`")
        lines.append("- 同目录 `SHA256SUMS.txt` 为 CI 生成的校验清单。")
    else:
        lines.append("- 安装包哈希由 CI 在构建后写入 `SHA256SUMS.txt` 并附在 Release。")

    lines += ["", "## 下一步", "",
              "- 补齐双人标注（≥20 镜头）并把发布质量结论转正；",
              "- 模型清单补齐 text/visual 的 SHA256（下载后运行 "
              "`scripts/verify_models_manifest.py --write`）；",
              "- 评估代码签名证书；",
              "- P5-6：Issue 模板、ROADMAP、最小插件接口。", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成发布说明")
    parser.add_argument("--version", required=True, help="版本号，如 v0.1.0")
    parser.add_argument("--artifact", help="安装包路径，用于计算哈希")
    parser.add_argument("--sha256", default="",
                        help="安装包 SHA256（无本地安装包时直接指定）")
    parser.add_argument("--bytes", type=int, default=0,
                        help="安装包字节数（配合 --sha256）")
    parser.add_argument("--out", help="输出路径（默认 docs/releases/<版本>.md）")
    args = parser.parse_args()

    version = args.version if args.version.startswith("v") else f"v{args.version}"
    artifact = Path(args.artifact) if args.artifact else None
    out = Path(args.out) if args.out else ROOT / "docs" / "releases" / f"{version}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = build(version, artifact, sha256=args.sha256, size_bytes=args.bytes)
    out.write_text(text, encoding="utf-8")
    print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
