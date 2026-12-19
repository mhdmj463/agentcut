# P5-4 模型清单与 Concat 下载来源

> 日期：2026-12-17
> 前置：P5-3 公开评测集（`docs/p5-03-public-eval.md`）
> 回归：`python scripts/test_p5_models.py`

## 1. 目标

把「模型从哪来、许可是否允许商用、文件是否被篡改」从口头约定变成可
校验的清单；把 Concat 的分发收敛到「清单 + SHA256 + 离线包」三条路径，
断网也能装。

退出条件：干净环境按提示下载后可用；断网可跳过。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `models.json` | 模型清单：来源/许可证/大小/本地文件 SHA256，4 个模型 |
| `agentcut/services/model_manifest.py` | 清单加载、许可校验、文件核验、SHA256 回写 |
| `agentcut/services/models.py` | 模型状态附带许可/来源/清单状态；加载前过许可闸门 |
| `scripts/verify_models_manifest.py` | 校验并回写（`--write`）、机器可读（`--json`） |
| `desktop/packaging/concat-manifest.json` | status/files/mirrors/offline 四段式清单 |
| `desktop/electron/concat.mjs` | 支持 mirrors 与同目录离线包，全部走 SHA256 |
| `desktop/tests/concat.test.mjs` | 新增「离线包安装」用例（4 项全过） |
| `scripts/test_p5_models.py` | 8 组回归 |

## 3. models.json

### 3.1 登记内容

| 模型 | 运行时 ID | 许可证 | 来源 |
|---|---|---|---|
| asr-base | Systran/faster-whisper-base | MIT | huggingface |
| text-bge | BAAI/bge-small-zh-v1.5 | MIT | huggingface |
| visual-siglip2 | google/siglip2-base-patch16-224 | Apache-2.0 | huggingface |
| punct-ct | iic/punc_ct-transformer…onnx | Apache-2.0 | modelscope |

分发策略不变：**模型不随安装包分发**，由上游库首次使用时下载；清单只
登记来源与校验值。

### 3.2 许可闸门

- 允许：MIT / Apache-2.0 / BSD / CC0 / CC-BY / MPL-2.0；
- 拒绝：含 `NC`、`non-commercial`、`research only`、`unknown`、
  `proprietary` 或空许可；
- 两道检查：`validate()` 在清单层拦，`ensure_model()` 在加载层再拦一次，
  防止改清单绕过。

### 3.3 SHA256 回写（真实数据）

```bash
python scripts/verify_models_manifest.py --write
```

本机实测（4/4 全部 verified）：

| 模型 | 状态 | 登记文件 | 体积 |
|---|---|---|---|
| asr-base | verified | 6 个（faster-whisper-base） | 141.0 MB |
| text-bge | verified | 8 个（fastembed 缓存 `Qdrant/bge-small-zh-v1.5`） | 90.8 MB |
| visual-siglip2 | verified | 9 个（`onnx-community/siglip2-base-patch16-224-ONNX`） | 387.4 MB |
| punct-ct | verified | 7 个（CT-Transformer ONNX） | 273.7 MB |

首次未下载时保持 `unverified`，**不伪造哈希**；下载后重跑该命令即可
补齐。回写内容包含 `bytes` 与 `sha256`，`verify_entry` 会同时比对大小
与哈希，改动一个字节即判 `mismatch`。

注：`text-bge` 的 API 标识是 `BAAI/bge-small-zh-v1.5`，fastembed 实际
缓存目录为 `Qdrant/bge-small-zh-v1.5`（同权重），清单里用 `cacheRepo`
字段如实标注，避免对不上号；`visual-siglip2` 同理指向
`onnx-community` 的 ONNX 版本。

## 4. Concat 清单

```json
{
  "version": "0.2.12",
  "executable": "concat.exe",
  "status": "ready",
  "files": [{
    "url": "https://github.com/jub0t/Concat/releases/download/v0.2.12/Concat-0.2.12-windows-x86_64-setup.exe",
    "sha256": "02d15bed7961d6174d8c2c58b9748187051c332dbc749b8faee1ef39e8f9ad06",
    "archive": "installer",
    "size": 101698217
  }],
  "checksums": "https://github.com/jub0t/Concat/releases/download/v0.2.12/SHA256SUMS",
  "offline": { "archive": "concat-0.2.12-win64.zip", "sha256": null },
  "license": "AGPL-3.0"
}
```

### 4.1 真实来源（已填入）

| 项 | 值 |
|---|---|
| 上游仓库 | https://github.com/jub0t/Concat |
| Release 页 | https://github.com/jub0t/Concat/releases/tag/v0.2.12 |
| Windows 安装器 | `Concat-0.2.12-windows-x86_64-setup.exe`（101,698,217 字节） |
| SHA256 | `02d15bed7961d6174d8c2c58b9748187051c332dbc749b8faee1ef39e8f9ad06` |
| 校验值出处 | 同 release 的 `SHA256SUMS` 资产（哈希已逐字比对） |
| 可用性核验 | HEAD 请求返回 200，`Content-Length` 与资产列表一致 |

哈希不是手填猜测：直接从官方 `SHA256SUMS` 读取，并与资产大小交叉核对。

### 4.2 安装方式

`archive: "installer"` 表示官方 NSIS 安装器：

1. 下载 → SHA256 校验（不通过立即删除，不落盘为可执行）；
2. `setup.exe /S /D=<targetDir>` 静默安装到应用指定目录；
3. 用 `locateExecutable()` 在目录内递归查找 `concat.exe`（安装器可能建子目录）；
4. 写入 `.installed.json` 标记（版本 + 来源哈希），后续启动直接复用。

也支持 `archive: "msi"`（`msiexec /qn /i ... INSTALLDIR=...`）。

### 4.3 其他来源

- `mirrors[]`：内网镜像，格式与 `files[]` 相同，按顺序回退；
- `offline.archive` + `offline.sha256`：便携 zip 放到清单同目录，断网可用
  （已由 Node 用例覆盖）；
- `AGENTCUT_CONCAT_URL_OVERRIDE` / `_SHA256` / `_ARCHIVE`：临时覆盖。

任何来源都必须通过 SHA256 才会落盘为可执行文件。

### 4.4 注意

- 静默安装会在系统里登记卸载项；如需完全便携，建议自建 zip 作为
  `offline.archive`；
- 安装器安装失败时不会把安装包伪装成 `concat.exe`，回归里专门验证了
  这一点（`installer 类型校验通过但安装失败时报错且不留可执行`）。

## 5. 验收结果

| 项 | 结果 |
|---|---|
| models.json 结构与许可 | ✅ 4 个模型全部允许商用 |
| 清单 ID 与代码 MODEL_DEFS 一致 | ✅ 双向比对 |
| 已安装模型 SHA256 核验 | ✅ asr-base / punct-ct verified |
| 篡改一个字节被检出 | ✅ mismatch |
| NC 许可在清单层与加载层均被拒 | ✅ |
| 服务 status 暴露 license/source/manifestStatus | ✅ |
| Concat 离线包安装 | ✅ Node 用例通过 |
| Concat 无来源时提示明确 | ✅ 含补齐方式 |
| Concat 真实地址与官方哈希 | ✅ v0.2.12 setup.exe，SHA256 与 SHA256SUMS 一致 |
| installer 失败不留假可执行 | ✅ Node 用例覆盖 |

## 6. 遗留

- Concat 静默安装需要网络（约 97 MB）；内网环境建议改用便携 zip 离线包；
- 官方未提供便携 zip，`offline.archive` 需维护者自行打包并填哈希；
- 四个模型的 SHA256 均已在本机下载后回写；模型缓存若被清理，需重新
  下载并再跑一次 `--write`（哈希本身不会变，只是本地缺少可比对的文件）；
- 模型下载本身仍由上游库完成，没有独立的断点续传；如需可控下载，可在
  P5-6 之后补 `models.json` 驱动的下载器；
- 代码签名证书仍未采购，不影响本里程碑。
