"""PyInstaller 入口：把 argv 原样交给 AgentCut CLI。

Electron 会用 `agentcut-server.exe serve --host ... --port ...` 启动，
因此不做任何参数改写。
"""

from agentcut.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
