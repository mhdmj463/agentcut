# 第三方依赖与许可清单

本项目以 **AGPL-3.0** 发布（见 `LICENSE`）。本文件登记全部直接依赖、运行时
组件与 AI 模型的来源、版本、许可证及分发方式。

版本号以打包产物 `desktop/release/win-unpacked/resources/sidecar/_internal/`
的 dist-info 与各 `package.json` 为准；升级依赖后必须同步更新本文件。

## 1. 分发原则

1. **模型一律不随安装包分发**：首次使用按需下载到用户目录，断网可跳过；
2. 许可证不明或含非商用（NC）限制的模型/素材，不进入安装包与公开评测集；
3. Concat（AGPL-3.0）不静默打包，首次构建时按清单下载并校验 SHA256；
4. 安装包内保留 Electron/Chromium 的许可文件（`LICENSE.electron.txt`、
   `LICENSES.chromium.html`）。

## 2. 运行时组件

| 组件 | 版本 | 许可证 | 分发方式 |
|---|---|---|---|
| Electron | 45.x | MIT（含 Chromium 等组件，见包内许可文件） | 随安装包 |
| Concat | 0.2.12 | AGPL-3.0 | **不随包**，首次下载 + SHA256 校验 |
| Python 运行时 | 3.12 | PSF-2.0 | 由 PyInstaller 随 sidecar 收集 |
| PyInstaller | 6.x | GPL-2.0（bootloader 例外，允许打包分发） | 仅构建期使用 |

### FFmpeg 注意

随 PyAV（`av`）wheel 带入的 FFmpeg 动态库位于 `sidecar/_internal/av.libs/`。
该构建包含 **x264/x265 等 GPL 组件**，因此这套 FFmpeg 二进制整体按
**GPL-2.0-or-later** 理解并分发：

- FFmpeg 本身 LGPL-2.1-or-later；x264 为 GPL-2.0-or-later；
- 我们只通过 PyAV 的公开 API 动态调用，未修改其源码；
- 对应源码可从 FFmpeg 官方与各库上游获取；如需更宽松的分发形态，后续可
  切换到不含 GPL 组件的 LGPL 构建（已记录为待办，不影响当前合规声明）。

## 3. Python 依赖（随 sidecar 分发）

| 包 | 版本 | 许可证 |
|---|---|---|
| fastapi | 0.165.0 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |
| pydantic | 2.14.3 | MIT |
| av（PyAV） | 12.3.0 | BSD（附带的 FFmpeg 见 §2） |
| faster-whisper | 1.2.1 | MIT |
| fastembed | 0.9.1 | Apache-2.0 |
| onnxruntime | 1.32.0 | MIT |
| opencv-contrib-python | 4.10.0.84 | Apache-2.0 |
| opencv-python | 5.1.0.95 | Apache-2.0 |
| scenedetect（PySceneDetect） | 0.7.3 | BSD-3-Clause |
| numpy | 2.3.5 | BSD-3-Clause |
| attrs | 26.1.0 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| opencc-python-reimplemented | 0.1.7 | Apache-2.0 |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |
| websockets | 17.4 | BSD-3-Clause |
| httpcore2 / httpx2 | 2.16.0 | BSD-3-Clause |
| opentelemetry-api / sdk / exporter-otlp-proto-grpc | 1.45.2 | Apache-2.0 |

间接依赖（由上述包带入）以其各自 dist-info 中的许可证为准；目前已知均为
MIT/BSD/Apache-2.0 系列，无 Copyleft 冲突。

## 4. 前端与桌面依赖

| 包 | 版本 | 许可证 | 用途 |
|---|---|---|---|
| react / react-dom | 19.x | MIT | 编辑器 UI |
| vite | 8.x | MIT | 前端构建 |
| typescript | 5.9 | Apache-2.0 | 类型检查 |
| @vitejs/plugin-react | 6.x | MIT | 构建插件 |
| electron | 45.x | MIT | 桌面壳 |
| electron-builder | 26.x | MIT | NSIS 打包 |

前端依赖经 Vite 打包进 `web/dist`，许可证文本由各自包保留。

## 5. AI 模型清单（不随包分发）

机器可读的清单见根目录 `models.json`（含来源、许可证、大小与本地文件
SHA256），由 `python scripts/verify_models_manifest.py` 校验与回写。

| 用途 | 模型 | 来源 | 许可证 | 说明 |
|---|---|---|---|---|
| ASR 转写 | faster-whisper `base`（可切 small） | Systran/faster-whisper-*（OpenAI Whisper 权重） | MIT | 词级时间戳；首次索引时下载 |
| 文本向量 | BAAI/bge-small-zh-v1.5 | HuggingFace / fastembed | MIT | 512 维中文检索向量 |
| 视觉向量 | google/siglip2-base-patch16-224 | HuggingFace / fastembed | Apache-2.0 | 768 维多帧嵌入 |
| 中文标点 | iic/punc_ct-transformer_zh-cn-common-vocab272727-onnx | ModelScope | Apache-2.0 | ONNX 推理，断句前置 |
| 人脸景别 | haarcascade_frontalface_default.xml | 随 OpenCV 分发 | 随 OpenCV（Apache-2.0） | 传统 Haar 特征，非神经网络 |
| VAD（库自带） | silero_vad_v6.onnx | 随 faster-whisper 包分发 | MIT（Silero VAD） | 仅静音检测小模型，随库携带 |
| 引擎测试模型 | onnxruntime/datasets/*.onnx | 随 onnxruntime 包分发 | MIT | KB 级测试样例，非业务模型 |

约束：

- 以上模型均可商用；如替换为其他模型，必须先核对模型卡许可证并更新本表；
- 模型缓存位置：fastembed 缓存目录与 HuggingFace 缓存目录（用户目录），
  卸载应用不删除；
- 评测集使用的素材不属于本表，授权记录见 `eval/` 对应说明（P5-3 补齐）。

## 6. 参考但不复用代码的项目

| 项目 | 许可证 | 关系 |
|---|---|---|
| OpenFilm | MIT | 仅参考桌面骨架/IPC 设计，不整体 fork |
| OpenMontage | AGPL-3.0 | 仅参考交互与流程，不复制代码 |
| Concat | AGPL-3.0 | 作为独立进程的执行层，经 stdio 调用 |

## 7. 更新流程

1. 修改依赖或模型后，重新构建 sidecar；
2. 重新导出 §3 表格（读取各 dist-info 的 `License-Expression`）；
3. 更新本文件并在 PR 中说明许可证变化；
4. `python scripts/test_p5_compliance.py` 校验清单完整性。
