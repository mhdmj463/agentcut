# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir 配置：产出 desktop/dist/sidecar/agentcut-server.exe。

构建（项目根目录）：
    python scripts/build_sidecar.py

模型不打包；首次使用时由 sidecar 按需下载到用户目录。
ffmpeg 依赖由 PyAV 的 wheel 自带，不需要额外二进制。
"""

import os

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = os.path.dirname(os.path.dirname(SPECPATH))

datas = []
binaries = []
hiddenimports = []

# 业务包与重依赖：能收集多少收多少，缺包时跳过（按需降级）。
for package in (
    "agentcut",
    "fastembed",
    "faster_whisper",
    "onnxruntime",
    "cv2",
    "av",
    "numpy",
    "scipy",
    "opencc",
    "fastapi",
    "uvicorn",
    "pydantic",
):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# 标注工作台等静态资源。
try:
    datas += collect_data_files("agentcut")
except Exception:
    pass

hiddenimports += [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "sqlite3",
]

a = Analysis(
    [os.path.join(ROOT, "desktop", "packaging", "sidecar_main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="agentcut-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="sidecar",
)
