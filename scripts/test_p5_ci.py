"""P5-5 CI 构建与发布回归。

    python scripts/test_p5_ci.py

覆盖：
  1. CI 工作流：触发条件、Windows runner、关键测试步骤齐全；
  2. 发布工作流：tag 触发、写权限、sidecar/前端/NSIS 顺序、Release 上传；
  3. .gitignore 不泄漏运行数据与构建产物；
  4. 发布说明脚本：真实哈希、阈值指纹、已知问题、beta 声明；
  5. 版本号三处一致（desktop/web/发布说明）；
  6. 文档与状态同步。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402  (CI 环境已安装 pyyaml)

from agentcut.eval.quality import thresholds_fingerprint  # noqa: E402

CI = ROOT / ".github" / "workflows" / "ci.yml"
REL = ROOT / ".github" / "workflows" / "release.yml"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def _steps_text(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False)


def test_ci_workflow() -> None:
    print("\n[1] ci.yml")
    check("文件存在", CI.is_file())
    doc = yaml.safe_load(CI.read_text(encoding="utf-8"))
    # YAML 里 on 会被解析成布尔 True，两种都接受
    triggers = doc.get("on") if "on" in doc else doc.get(True)
    check("支持 push 与 pull_request",
          "push" in str(triggers) and "pull_request" in str(triggers),
          str(triggers)[:120])
    text = _steps_text(doc)
    check("使用 windows-latest", "windows-latest" in text)
    check("Python 3.12", "3.12" in text)
    check("Node 24", '"24"' in text or "24" in text)
    for script in ("test_p5_compliance.py", "test_p5_readme.py",
                   "test_p5_models.py", "test_p5_public_eval.py",
                   "test_ir_v2.py"):
        check(f"运行 {script}", script in text)
    check("前端构建", "npm run build" in text)
    check("桌面单测", "node --test" in text and "tests/*.test.mjs" in text)
    check("使用 actions/checkout@v4", "actions/checkout@v4" in text)
    check("安装依赖缓存", '"cache"' in text and "pip" in text)


def test_release_workflow() -> None:
    print("\n[2] release.yml")
    check("文件存在", REL.is_file())
    doc = yaml.safe_load(REL.read_text(encoding="utf-8"))
    triggers = doc.get("on") if "on" in doc else doc.get(True)
    check("tag v* 触发", "v*" in str(triggers), str(triggers)[:120])
    check("contents: write",
          str(doc.get("permissions", {})).find("write") >= 0,
          str(doc.get("permissions")))
    text = _steps_text(doc)
    check("构建 sidecar", "build_sidecar.py" in text)
    check("打包 NSIS", "electron-builder --win nsis" in text)
    check("计算 SHA256", "Get-FileHash" in text and "SHA256SUMS" in text)
    check("生成发布说明", "release_notes.py" in text)
    check("冒烟 --smoke", "--smoke" in text)
    check("上传 Release", "action-gh-release@v2" in text)
    check("上传 exe", "desktop/release/*.exe" in text)
    check("body_path 指向发布说明", "body_path" in text)

    # 顺序：sidecar 在前端/打包之前
    order = [text.find("build_sidecar.py"), text.find("electron-builder")]
    check("先 sidecar 后 NSIS", order[0] >= 0 and order[0] < order[1],
          str(order))


def test_gitignore() -> None:
    print("\n[3] .gitignore")
    path = ROOT / ".gitignore"
    check("文件存在", path.is_file())
    text = path.read_text(encoding="utf-8")
    for pattern in (".agentcut/", "node_modules/", "desktop/release/",
                    "web/dist/", "__pycache__/", "*.log", ".env",
                    "*.onnx"):
        check(f"忽略 {pattern}", pattern in text)


def test_release_notes() -> None:
    print("\n[4] 发布说明脚本")
    with tempfile.TemporaryDirectory(prefix="agentcut-p55-") as tmp:
        artifact = Path(tmp) / "AgentCut-Setup-0.1.0.exe"
        artifact.write_bytes(b"fake-installer-bytes")
        out = Path(tmp) / "notes.md"
        result = subprocess.run(
            [sys.executable, "scripts/release_notes.py",
             "--version", "v0.1.0", "--artifact", str(artifact),
             "--out", str(out)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        check("退出码 0", result.returncode == 0,
              (result.stdout + result.stderr)[-300:])
        text = out.read_text(encoding="utf-8")
        import hashlib
        expect = hashlib.sha256(b"fake-installer-bytes").hexdigest()
        check("含真实 SHA256", expect in text)
        check("含阈值指纹", thresholds_fingerprint()[:12] in text)
        check("beta 声明", "beta" in text)
        check("SmartScreen 说明", "仍要运行" in text)
        check("质量结论", "质量结论" in text)
        check("主观质量标注为未校准", "未校准" in text)
        check("已知问题", "已知问题" in text)
        check("下一步", "下一步" in text)


def test_versions() -> None:
    print("\n[5] 版本号一致")
    desktop = json.loads((ROOT / "desktop" / "package.json")
                         .read_text(encoding="utf-8"))
    web = json.loads((ROOT / "web" / "package.json")
                     .read_text(encoding="utf-8"))
    check("desktop 0.1.0", desktop.get("version") == "0.1.0",
          str(desktop.get("version")))
    check("web 0.1.0", web.get("version") == "0.1.0",
          str(web.get("version")))
    notes = ROOT / "docs" / "releases" / "v0.1.0.md"
    check("v0.1.0 发布说明存在", notes.is_file())
    check("发布说明含版本标题",
          "# AgentCut v0.1.0" in notes.read_text(encoding="utf-8"))


def test_docs() -> None:
    print("\n[6] 文档与状态同步")
    check("P5-5 实施文档",
          (ROOT / "docs" / "p5-05-ci-release.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-5 完成", "P5-5 CI 与 0.1.0 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-5", "P5-5" in status)


def main() -> None:
    test_ci_workflow()
    test_release_workflow()
    test_gitignore()
    test_release_notes()
    test_versions()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
