"""P5-6 社区化回归。

    python scripts/test_p5_community.py

覆盖：
  1. Issue 模板：bug/feature/question 三套字段齐全且必填项存在；
  2. ROADMAP：正在做/计划/明确不做三段与「如何判断是否实现」；
  3. 插件接口：发现、清单校验、IR 钩子真实执行、非法输出被拒；
  4. 插件安全边界：entry 穿越、network 声明、未知 hook 均被拒；
  5. 上游协作记录：Concat 版本/许可证/升级流程可追溯；
  6. 文档与状态同步。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from agentcut import plugins  # noqa: E402

TEMPLATES = ROOT / ".github" / "ISSUE_TEMPLATE"


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def test_issue_templates() -> None:
    print("\n[1] Issue 模板")
    expect = {
        "bug_report.yml": ("version", "steps", "expected", "actual", "confirm"),
        "feature_request.yml": ("scenario", "proposal", "scope", "confirm"),
        "question.yml": ("stage", "question", "confirm"),
    }
    for name, fields in expect.items():
        path = TEMPLATES / name
        check(f"{name} 存在", path.is_file())
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        check(f"{name} 可解析", isinstance(doc, dict))
        check(f"{name} 有 name/description/body",
              all(k in doc for k in ("name", "description", "body")))
        ids = {item.get("id") for item in doc.get("body") or []
               if isinstance(item, dict) and item.get("id")}
        for field in fields:
            check(f"{name} 含 {field}", field in ids, str(sorted(ids)))
        check(f"{name} 要求脱敏或已读文档",
              "脱敏" in str(doc) or "FAQ" in str(doc)
              or "ROADMAP" in str(doc))
    config = TEMPLATES / "config.yml"
    check("config.yml 存在", config.is_file())
    doc = yaml.safe_load(config.read_text(encoding="utf-8"))
    check("禁用空白 Issue", doc.get("blank_issues_enabled") is False)
    check("提供联系入口", bool(doc.get("contact_links")))


def test_roadmap() -> None:
    print("\n[2] ROADMAP")
    path = ROOT / "ROADMAP.md"
    check("存在", path.is_file())
    text = path.read_text(encoding="utf-8")
    check("正在做", "正在做" in text)
    check("计划", "## 计划" in text)
    check("明确不做", "明确的边界" in text and "不会做" in text)
    check("说明如何判断需求是否实现",
          "accepted" in text and "默认不会被实现" in text)
    for item in ("生成式", "云端", "AGPL", "参考片"):
        check(f"边界含 {item}", item in text)


def test_plugin_list() -> None:
    print("\n[3] 插件发现与清单校验")
    items = {item["id"]: item for item in plugins.discover()}
    check("示例插件被识别", "subtitle-prefix" in items, str(list(items)))
    sample = items["subtitle-prefix"]
    check("清单合法", sample["valid"], str(sample.get("issues")))
    check("hook 为 post_assemble", sample["hook"] == "post_assemble")

    cli = subprocess.run(
        [sys.executable, "-m", "agentcut", "plugin", "list"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    check("CLI list 退出码 0", cli.returncode == 0, cli.stderr[-300:])
    check("CLI list 输出示例插件", "subtitle-prefix" in cli.stdout, cli.stdout)


def test_plugin_run() -> None:
    print("\n[4] 插件真实执行（IR 钩子）")
    with tempfile.TemporaryDirectory(prefix="agentcut-p56-") as tmp:
        out = Path(tmp) / "ir.out.json"
        result = plugins.run("subtitle-prefix",
                             ROOT / "examples" / "demo.json", out)
        check("执行成功", result["ok"])
        check("标记有变化", result["changed"] is True)
        doc = json.loads(out.read_text(encoding="utf-8"))
        captions = doc.get("captions") or []
        check("字幕非空", bool(captions))
        check("全部加上前缀",
              all(str(c.get("text", "")).startswith("[P]") for c in captions),
              str(captions[:1]))
        # 输出仍是合法 IR v2
        from agentcut.ir_v2 import V2Plan
        V2Plan.from_dict(doc).validate()
        check("输出通过 IR v2 校验", True)


def test_plugin_security() -> None:
    print("\n[5] 插件安全边界")
    with tempfile.TemporaryDirectory(prefix="agentcut-p56-") as tmp:
        folder = Path(tmp)
        base = {"id": "x", "name": "x", "version": "0.1.0",
                "hook": "post_assemble", "entry": "main.py"}
        (folder / "main.py").write_text("print('{}')", encoding="utf-8")

        issues = plugins.validate_manifest(
            {**base, "entry": "../../evil.py"}, folder)
        check("拒绝目录穿越", any("之外" in x for x in issues), str(issues))

        issues = plugins.validate_manifest(
            {**base, "network": True}, folder)
        check("拒绝 network 声明", any("网络" in x for x in issues), str(issues))

        issues = plugins.validate_manifest(
            {**base, "hook": "post_export"}, folder)
        check("拒绝未知 hook", any("不支持" in x for x in issues), str(issues))

        issues = plugins.validate_manifest(
            {**base, "id": "Bad ID!"}, folder)
        check("拒绝非法 id", any("id" in x for x in issues), str(issues))

        # 非法输出：打印非 JSON 的插件必须被拒绝
        bad_dir = folder / "bad"
        bad_dir.mkdir()
        (bad_dir / "main.py").write_text(
            "print('not-json')", encoding="utf-8")
        (bad_dir / "plugin.json").write_text(json.dumps(
            {**base, "id": "bad-json"}), encoding="utf-8")
        old = plugins.plugin_dirs
        plugins.plugin_dirs = lambda: [folder]
        try:
            try:
                plugins.run("bad-json", ROOT / "examples" / "demo.json",
                            folder / "out.json")
            except plugins.PluginError as exc:
                check("非法输出被拒", "JSON" in str(exc), str(exc))
            else:
                check("非法输出被拒", False, "未抛错")
        finally:
            plugins.plugin_dirs = old


def test_upstream_doc() -> None:
    print("\n[6] 上游协作记录")
    path = ROOT / "docs" / "upstream-collaboration.md"
    check("存在", path.is_file())
    text = path.read_text(encoding="utf-8")
    check("记录 Concat 仓库", "jub0t/Concat" in text)
    check("记录版本与许可证",
          "0.2.12" in text and "AGPL-3.0" in text)
    check("记录独立进程集成", "独立进程" in text)
    check("记录升级流程", "升级流程" in text and "SHA256SUMS" in text)
    check("记录不复制代码", "不复制代码" in text or "代码自写" in text)


def test_docs() -> None:
    print("\n[7] 文档与状态同步")
    check("P5-6 实施文档",
          (ROOT / "docs" / "p5-06-community.md").is_file())
    check("插件示例说明",
          (ROOT / "examples" / "plugins" / "README.md").is_file())
    ready = (ROOT / "docs" / "p5-00-readiness.md").read_text(encoding="utf-8")
    check("p5-00 标记 P5-6 完成", "P5-6 社区化 ✅" in ready)
    status = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
    check("PROJECT_STATUS 记录 P5-6", "P5-6" in status)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    check("README 指向 ROADMAP", "ROADMAP" in readme)


def main() -> None:
    test_issue_templates()
    test_roadmap()
    test_plugin_list()
    test_plugin_run()
    test_plugin_security()
    test_upstream_doc()
    test_docs()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
