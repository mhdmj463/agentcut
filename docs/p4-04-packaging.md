# P4-4 打包与分发

> 日期：2026-12-10
> 前置：P4-3 模型与素材管理已完成（`docs/p4-03-models-materials.md`）。
> 目标：把 Electron 壳、Web 构建、Python sidecar 与 Concat 下载串成
> 可安装的 Windows 包；安装后不依赖本机 Python/Node，数据写入 userData。

## 1. 安装包结构

```
AgentCut-Setup-0.1.0.exe (NSIS, 单用户)
└─ 安装目录/
   ├─ AgentCut.exe
   ├─ resources/
   │  ├─ app.asar            # electron/** + package.json
   │  ├─ web/                # web/dist
   │  ├─ sidecar/            # PyInstaller onedir
   │  │  ├─ agentcut-server.exe
   │  │  └─ _internal/
   │  └─ concat-manifest.json
   └─ ...
用户目录（%APPDATA%/AgentCut）
├─ home/                    # AGENTCUT_HOME：素材库、jobs.json、settings.json
│  ├─ library.db
│  ├─ jobs.json
│  ├─ settings.json
│  └─ music-library.json
├─ concat/                  # 首次下载的 Concat（带 .installed.json）
└─ logs/                    # sidecar 日志
```

启动顺序：Electron → 设置 `AGENTCUT_HOME=userData/home` → 解析 sidecar
（优先 `resources/sidecar/agentcut-server.exe`）→ 找空闲端口 → spawn
`serve` → token + 健康检查 → 加载 `resources/web`。

## 2. sidecar 打包

| 文件 | 作用 |
|---|---|
| `desktop/packaging/sidecar_main.py` | PyInstaller 入口，argv 原样交给 CLI |
| `desktop/packaging/agentcut-sidecar.spec` | onedir 配置，收集业务包与重依赖 |
| `scripts/build_sidecar.py` | `--check` 检查配置；默认构建 |

- 产物：`desktop/dist/sidecar/agentcut-server.exe`；
- `collect_all` 收集 `agentcut / fastembed / faster_whisper / onnxruntime /
  cv2 / av / numpy / scipy / opencc / fastapi / uvicorn / pydantic`，
  缺包时跳过，保证按需降级；
- 补 `uvicorn.*` 动态导入与 `sqlite3`；
- 模型不打包，首次使用时下载到用户目录；
- ffmpeg 运行库由 PyAV wheel 自带，不额外附带二进制。

构建：

```
cd web && npm run build
cd ..
python scripts/build_sidecar.py --check   # 检查工具链
python scripts/build_sidecar.py           # 产出 desktop/dist/sidecar
```

## 3. Electron 打包

`desktop/package.json` 的 `build`：

- `appId=com.agentcut.desktop`，`productName=AgentCut`，asar 开启；
- `files`: `electron/**/*` + `package.json`；
- `extraResources`: `web/dist → web`、`dist/sidecar → sidecar`、
  `concat-manifest.json → concat-manifest.json`；
- `win.target`: NSIS x64，产物 `AgentCut-Setup-${version}.exe`；
- `nsis`: 非 oneClick、允许改安装目录、卸载保留用户数据；
- `build/installer.nsh`: 文件夹右键菜单「用 AgentCut 打开」；
  `.agentcut` 是目录包，不能像普通文件那样双击关联。

构建：

```
cd desktop
npm install
npm run dist        # sidecar + NSIS 安装包
npm run dist:dir    # 只产出未打包目录，便于快速验证
```

## 4. Concat 首次下载

- 清单：`desktop/packaging/concat-manifest.json`；
- 安装包中只带清单，不带二进制（AGPL-3.0）；
- 模型页 Concat 行提供「下载 Concat / 校验更新」，进度通过 IPC
  `agentcut:concatProgress` 推给渲染进程；
- 下载完成校验 SHA256，通过后才解压/落盘并写 `.installed.json`；
- 成功后设置 `CONCAT_BIN` 并重启 sidecar；
- 支持离线包：`url` 可以是本地路径或 `file://`；
- 环境变量覆盖：`AGENTCUT_CONCAT_MANIFEST`、`AGENTCUT_CONCAT_URL_OVERRIDE`、
  `AGENTCUT_CONCAT_SHA256`、`AGENTCUT_CONCAT_ARCHIVE`。

清单格式：

```json
{
  "version": "0.2.12",
  "executable": "concat.exe",
  "files": [
    {
      "url": "https://example.com/concat-0.2.12-win64.zip",
      "sha256": "<64 位十六进制>",
      "archive": "zip",
      "size": 12345678
    }
  ]
}
```

安全：缺少 sha256、校验失败、解压后找不到可执行文件都会终止，
不执行任何未校验内容。

## 5. 版本与日志

- 窗口版本来自 `desktop/package.json`，`agentcut:info` 同时返回 sidecar 端口；
- 服务版本来自 `agentcut.__version__`，`/api/health` 可见；
- sidecar 日志：`userData/logs/sidecar-*.log`，菜单「打开日志目录」；
- 安装包不包含用户路径或明文密钥；token 每次启动随机生成。

## 6. 验证

`python scripts/test_p4_packaging.py`：

- 静态：electron-builder/NSIS/extraResources、右键菜单、spec/入口、
  安装包 webDir、userData home、Concat IPC、模型页入口、清单字段；
- Node 单测：`resolveBackend` 优先 sidecar、Concat 安装/校验失败/空清单；
- `build_sidecar.py --check`：spec/入口/前端构建/agentcut 导入；
- PyAV 版本与 `npm run build`。

本机实建（2026-12-10）：

- `python scripts/build_sidecar.py --clean` 成功，产出
  `desktop/dist/sidecar/agentcut-server.exe`，onedir 合计 589.4 MB；
- `agentcut-server.exe --help` 与 `serve --help` 退出码 0；
- 用打包 exe 启动 `serve`，`/api/health` 返回 `AgentCut 0.1.0`，
  说明 FastAPI/uvicorn/sqlite 等依赖已正确收集；
- `npx electron-builder --win nsis` 产出
  `desktop/release/AgentCut-Setup-0.1.0.exe`（285.9 MB），
  `release/win-unpacked/resources` 同时包含 `web/`、`sidecar/` 与
  `concat-manifest.json`；
- 打包目录运行 `AgentCut.exe --smoke` 退出码 0（sidecar 启动 + 健康检查）。

注意：Electron 45 在 `electron.exe .` 下 `app.isPackaged` 可能为 true，
因此改用 `resources/app.asar` 是否存在判定打包态。

回归：

- `python scripts/test_desktop_shell.py`（开发态 sidecar 路径未变）；
- `python scripts/test_p4_models.py`（模型页仍可用）。

## 7. 已知限制与后续

- 干净 Win11 安装后的 10s 导出验收放在 P4-6（需要真实安装包与 Concat 下载）；
- `concat-manifest.json` 的下载地址需发布方填写，仓库中默认为空；
- 未配置代码签名证书，SmartScreen 可能提示「更多信息 → 仍要运行」；
- PyInstaller sidecar 体积较大（依赖 opencv/onnxruntime/ctranslate2）；
- 目录右键菜单为全目录注册，打开非 `.agentcut` 目录时由主进程报错；
- 模型不进安装包，首次使用仍需联网下载，离线部署需额外提供模型目录。
