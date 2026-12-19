"""P4-5 质量闭环回归。

    python scripts/test_p4_quality.py

覆盖：
  1. 阈值冻结版本/指纹、发布报告、导出页面板的静态检查；
  2. 本机发布报告：10 条评测、覆盖三类、人工标注状态、阈值无漂移；
  3. HTTP：未评测 / 已评测 / 阈值漂移三种状态；
  4. `npm run build`。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TOKEN = "p4-5-test-token"
sys.path.insert(0, str(ROOT))

from agentcut.eval.quality import (  # noqa: E402
    THRESHOLDS_VERSION, thresholds_fingerprint)


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http(url: str) -> tuple[int, dict]:
    req = urllib.request.Request(url, headers={"X-AgentCut-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def test_static() -> None:
    print("\n[1] 阈值冻结与导出页接入")
    quality = (ROOT / "agentcut" / "eval" / "quality.py").read_text(
        encoding="utf-8")
    service = (ROOT / "agentcut" / "services" / "quality.py").read_text(
        encoding="utf-8")
    app = (ROOT / "agentcut" / "server" / "app.py").read_text(encoding="utf-8")
    view = (WEB / "src" / "views" / "ExportView.tsx").read_text(encoding="utf-8")
    api = (WEB / "src" / "api.ts").read_text(encoding="utf-8")
    script = (ROOT / "scripts" / "build_release_eval.py").read_text(
        encoding="utf-8")

    check("阈值版本冻结", 'THRESHOLDS_VERSION = "2026.12-p4.5"' in quality)
    check("阈值指纹", "def thresholds_fingerprint" in quality)
    check("报告含阈值", '"thresholds"' in quality and '"fingerprint"' in quality)
    check("发布状态服务", "def release_status" in service)
    check("质量接口", '"/api/quality/release"' in app)
    check("导出页面板",
          "发布质量结论" in view and "冻结阈值" in view
          and "人工标注" in view and "未评测" in view)
    check("前端接口", "qualityRelease:" in api)
    check("评测集脚本", "coverage_for" in script and "annotation_status" in script)
    check("评测集 10–30", "10 <= args.count <= 30" in script)


def test_report() -> None:
    print("\n[2] 本机发布报告")
    report_path = ROOT / ".agentcut" / "eval" / "release" / "release-report.json"
    check("报告存在", report_path.is_file(), str(report_path))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    check("报告类型", report.get("kind") == "release_quality_report")
    suite = report.get("suite") or {}
    check("评测集 10 条", suite.get("cases") == 10, str(suite.get("cases")))
    coverage = suite.get("coverage") or {}
    check("覆盖口播/混剪/竖屏",
          all(coverage.get(key) for key in ("口播", "混剪", "竖屏")),
          str(coverage))
    annotations = report.get("annotations") or {}
    check("人工标注目标 20", annotations.get("target") == 20)
    check("人工标注状态可读",
          isinstance(annotations.get("completeA"), int)
          and isinstance(annotations.get("targetMet"), bool))
    frozen = report.get("thresholds") or {}
    check("阈值版本一致", frozen.get("version") == THRESHOLDS_VERSION)
    check("阈值指纹无漂移",
          frozen.get("fingerprint") == thresholds_fingerprint())
    verdict = report.get("verdict") or {}
    check("结论与原因可读",
          isinstance(verdict.get("ok"), bool)
          and isinstance(verdict.get("reasons"), list))


def test_http(tmp: Path) -> None:
    print("\n[3] HTTP 未评测 / 已评测 / 漂移")
    home = tmp / "home"
    home.mkdir(parents=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "agentcut", "--home", str(home), "serve",
         "--host", "127.0.0.1", "--port", str(port), "--token", TOKEN],
        cwd=str(ROOT), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, text=True)
    try:
        started = time.time()
        while time.time() - started < 25:
            try:
                if http(base + "/api/health")[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)

        status, body = http(base + "/api/quality/release")
        check("未评测状态", status == 200 and body.get("status") == "missing",
              str(body))

        report_dir = home / "eval" / "release"
        report_dir.mkdir(parents=True)
        report = {
            "kind": "release_quality_report",
            "generatedAt": "2026-12-10T00:00:00",
            "suite": {"cases": 10, "coverage": {"口播": 2}},
            "annotations": {"completeA": 20, "target": 20, "targetMet": True},
            "thresholds": {"version": THRESHOLDS_VERSION,
                           "fingerprint": thresholds_fingerprint()},
            "verdict": {"ok": True, "reasons": []},
        }
        (report_dir / "release-report.json").write_text(
            json.dumps(report, ensure_ascii=False), encoding="utf-8")

        status, body = http(base + "/api/quality/release")
        check("已评测状态", body.get("status") == "ready", str(body))
        check("报告内容返回", (body.get("report") or {}).get("suite", {})
              .get("cases") == 10)
        check("阈值无漂移", body.get("drift") is False, str(body.get("drift")))

        report["thresholds"]["fingerprint"] = "0" * 64
        (report_dir / "release-report.json").write_text(
            json.dumps(report, ensure_ascii=False), encoding="utf-8")
        status, body = http(base + "/api/quality/release")
        check("阈值漂移检测", body.get("drift") is True, str(body.get("drift")))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    check("服务已退出", proc.poll() is not None)


def test_build() -> None:
    print("\n[4] TypeScript 与 Vite 构建")
    if os.environ.get("AGENTCUT_SKIP_WEB_BUILD") == "1":
        print("  - AGENTCUT_SKIP_WEB_BUILD=1，跳过")
        return
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        print("  - 未安装 npm，跳过")
        return
    result = subprocess.run(f'"{npm}" run build', cwd=str(WEB), shell=True,
                            capture_output=True, text=True, timeout=300)
    check("npm run build 退出码 0", result.returncode == 0,
          (result.stdout + result.stderr)[-1500:])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentcut-p45-"))
    try:
        test_static()
        test_report()
        test_http(tmp)
        test_build()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。")


if __name__ == "__main__":
    main()
