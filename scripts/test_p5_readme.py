"""P5-2 README 与 10 分钟跑通示例回归。

    python scripts/test_p5_readme.py

覆盖：
  1. README 章节与边界声明齐全（含 SmartScreen 说明）；
  2. README 中的相对文档链接真实存在；
  3. quickstart 示例文件齐全；
  4. 示例脚本可被 CLI 真实解析为语义单元；
  5. quickstart 文档中的 CLI 子命令均已注册；
  6. 里程碑文档与状态同步。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
QUICKSTART = ROOT / "examples" / "quickstart"
QS_README = (QUICKSTART / "README.md").read_text(encoding="utf-8")


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_readme_sections() -> None:
    print("\n[1] README 章节与边界")
    check("能做什么/不能做什么", "能做什么 / 不能做什么" in README)
    check("不生成 B-roll 边界", "不生成 B-roll" in README)
    check("不复制参考片边界", "不复制参考片的画面" in README)
    check("架构图", "Concat 0.2.12" in README and "IR v2 是唯一时间线合同" in README)
    check("SmartScreen 说明",
          "仍要运行" in README and "未" in README and "签名" in README)
    check("10 分钟路径", "快速开始 A" in README and "10 分钟" in README)
    check("开发者路径", "快速开始 B" in README and "npm run build" in README)
    check("FAQ 模型镜像", "HF_ENDPOINT" in README)
    check("FAQ 数据不上传", "不会。索引" in README)
    check("FAQ 卸载保留数据", "%APPDATA%\\AgentCut\\home" in README)
    check("beta 状态声明", "beta" in README)
    check("AGPL 许可", "AGPL-3.0" in README)


def test_readme_links() -> None:
    print("\n[2] README 相对链接有效")
    links = re.findall(r"\]\(([^)]+)\)", README)
    local = [x for x in links
             if not x.startswith(("http://", "https://", "#"))]
    check("至少有 6 个本地链接", len(local) >= 6, str(local))
    for rel in local:
        target = (ROOT / rel.split("#")[0]).resolve()
        check(f"链接存在：{rel}", target.exists())


def test_quickstart_files() -> None:
    print("\n[3] quickstart 示例文件")
    check("README 存在", (QUICKSTART / "README.md").is_file())
    script = QUICKSTART / "script.txt"
    check("示例脚本存在", script.is_file())
    text = script.read_text(encoding="utf-8")
    check("脚本非空且为中文口播", len(text) > 100 and "素材" in text)
    check("quickstart 含 GUI 路径", "路径 A：图形界面" in QS_README)
    check("quickstart 含 CLI 路径", "路径 B：命令行" in QS_README)
    check("quickstart 含排错表", "排错" in QS_README)


def test_script_parses() -> None:
    print("\n[4] 示例脚本真实解析（CLI）")
    with tempfile.TemporaryDirectory(prefix="agentcut-p52-") as tmp:
        out = Path(tmp) / "units.json"
        result = subprocess.run(
            [sys.executable, "-m", "agentcut", "script",
             str(QUICKSTART / "script.txt"), "--out", str(out)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        check("script 命令退出码 0", result.returncode == 0,
              (result.stdout + result.stderr)[-600:])
        check("产出 units.json", out.is_file())
        data = json.loads(out.read_text(encoding="utf-8"))
        units = data.get("units") if isinstance(data, dict) else data
        check("包含语义单元数组", isinstance(units, list) and len(units) >= 3,
              str(type(data)) + " " + str(len(units) if units else 0))
        print(f"  · 解析出 {len(units)} 个语义单元")


def test_cli_commands_exist() -> None:
    print("\n[5] quickstart 中的 CLI 命令均已注册")
    cli = (ROOT / "agentcut" / "cli.py").read_text(encoding="utf-8")
    registered = set(re.findall(r'add_parser\("([a-z0-9-]+)"', cli))
    used = set(re.findall(r"python -m agentcut ([a-z0-9-]+)", QS_README))
    used |= set(re.findall(r"python -m agentcut ([a-z0-9-]+)", README))
    check("文档用到的命令非空", bool(used))
    missing = sorted(used - registered)
    check("命令全部已注册", not missing,
          f"缺失 {missing}；文档 {sorted(used)}")


def test_docs() -> None:
    print("\n[6] 文档与状态同步")
    check("P5-2 实施文档",
          (ROOT / "docs" / "p5-02-readme-quickstart.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-2 完成", "P5-2 README 与示例 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-2", "P5-2" in status)


def main() -> None:
    test_readme_sections()
    test_readme_links()
    test_quickstart_files()
    test_script_parses()
    test_cli_commands_exist()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
