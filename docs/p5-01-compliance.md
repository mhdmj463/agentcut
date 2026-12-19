# P5-1 合规与许可

> 日期：2026-12-12
> 前置：P5-0 就绪（`docs/p5-00-readiness.md`）
> 回归：`python scripts/test_p5_compliance.py`

## 1. 目标

让仓库具备开源合规底座：明确的许可证、贡献规则、可追溯的第三方依赖与
模型许可清单。退出条件：每个模型/依赖可追溯到许可证；非商用模型不打包。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `LICENSE` | AGPL-3.0 官方完整文本（34.5 KB，来自 gnu.org），与 Concat 上游一致 |
| `CONTRIBUTING.md` | 范围铁律、开发环境、代码结构、提交要求、测试清单、安全约定、许可证与 CLA |
| `THIRD_PARTY.md` | 运行时组件、22 个随包 Python 依赖、前端/桌面依赖、5 类模型清单、分发原则与更新流程 |
| `scripts/test_p5_compliance.py` | 7 组检查：LICENSE、CONTRIBUTING、模型与代码一致、依赖覆盖、模型不随包、Electron 许可文件、文档同步 |
| `docs/p5-01-compliance.md` | 本文 |

## 3. 关键事实与决策

### 3.1 许可证选择

项目采用 **AGPL-3.0**，与执行层 Concat 保持一致。Electron 壳通过 stdio/HTTP
调用独立进程，不把 AGPL 代码静态链进主程序，但为降低合规歧义，整体按
AGPL-3.0 开源。

### 3.2 模型不随包分发

所有模型（ASR/文本向量/视觉向量/标点）首次使用按需下载到用户目录，
断网可跳过。回归脚本会扫描 sidecar，发现 `.safetensors/.pt/.pth/.ckpt/
.gguf/.onnx` 等权重文件即失败，防止模型被误打包。

### 3.3 FFmpeg 的 GPL 注意（重要）

PyAV wheel 附带的 FFmpeg 构建包含 x264/x265，属 GPL 组件。THIRD_PARTY 已
如实声明：该 FFmpeg 二进制整体按 GPL-2.0-or-later 理解分发，本项目仅通过
PyAV 公开 API 动态调用、未修改源码。后续如需要更宽松形态，可切换为不含
GPL 组件的 LGPL 构建（待办，不影响当前合规）。

### 3.4 模型许可核对结果

| 模型 | 许可证 | 可否商用 |
|---|---|---|
| faster-whisper base（Whisper 权重） | MIT | 是 |
| BAAI/bge-small-zh-v1.5 | MIT | 是 |
| google/siglip2-base-patch16-224 | Apache-2.0 | 是 |
| iic/punc_ct-transformer_zh-cn-common-vocab272727-onnx | Apache-2.0 | 是 |
| OpenCV haarcascade_frontalface_default.xml | 随 OpenCV（Apache-2.0） | 是 |

以上模型均允许商用；替换模型前必须重新核对模型卡并更新 THIRD_PARTY。

## 4. 验收结果

| 项 | 结果 |
|---|---|
| LICENSE 为 AGPL-3.0 完整文本（含 §13 网络交互条款） | ✅ |
| CONTRIBUTING 含铁律/测试/文档/安全/CLA | ✅ |
| THIRD_PARTY 覆盖代码实际引用的模型 ID | ✅（正则回读源码校验） |
| 关键依赖与版本和打包产物一致 | ✅ 抽查 fastapi/av/onnxruntime |
| sidecar 无模型权重文件 | ✅ |
| 安装包保留 Electron/Chromium 许可文件 | ✅ |

## 5. 使用与维护

```bash
python scripts/test_p5_compliance.py   # 合规回归
```

依赖或模型变更后：重建 sidecar → 重新导出依赖表 → 更新 THIRD_PARTY →
重跑回归。新增依赖若与 AGPL-3.0 不兼容，直接不予引入。

## 6. 遗留

- README、examples 的 10 分钟跑通路径在 P5-2 完成；
- 公开评测集素材授权记录随 P5-3 落地；
- FFmpeg LGPL 构建替换为可选优化，不阻塞发布；
- 代码签名证书仍未采购，README（P5-2）需写 SmartScreen 说明。
