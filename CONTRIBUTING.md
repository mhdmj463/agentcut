# 贡献指南

感谢你为 AgentCut 贡献代码、文档、评测数据或问题反馈。本文件说明开发环境、
代码结构、提交要求与许可证约定。

## 1. 项目范围铁律

提交前请确认改动不越界：

- 不做完整专业 NLE（转场曲线、多机位、关键帧曲线编辑交给剪映/专业 NLE）；
- 不引入第二套渲染/时间线模型：IR v2 是唯一时间线合同，Concat 负责执行；
- 不整体 fork OpenFilm（MIT，仅组件级复用）或 Concat（AGPL-3.0）；
- 不复制参考片的画面、音频、台词；不做生成式 B-roll、数字人、换脸；
- 不做云端账号、协作、上传；一切数据默认留在本地。

超出范围的 PR 会先讨论再决定是否接收。

## 2. 开发环境

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | 3.12 | Agent 决策层、HTTP sidecar、评测 |
| Node | 24 | 前端与 Electron 构建 |
| Electron | 45 | 桌面壳（`desktop/`） |
| Concat | 0.2.12 | 渲染执行（独立进程，首次按需下载） |

```bash
# 后端依赖（建议虚拟环境）
pip install fastapi uvicorn pydantic av==12.* faster-whisper fastembed `
  onnxruntime opencv-contrib-python numpy pillow imageio-ffmpeg `
  jsonschema opencc-python-reimplemented

# 前端
cd web && npm install && npm run build && cd ..

# 启动本地服务（前端由 FastAPI 托管）
python -m agentcut serve --port 8765

# 桌面壳
cd desktop && npm install && npm start
```

模型默认缓存到用户目录（fastembed / HuggingFace 缓存），下载受限时可设置
`HF_ENDPOINT=https://hf-mirror.com`。

## 3. 代码结构

```
agentcut/            Python 核心
  ├─ ir_v2.py        IR v2 模型与校验（唯一时间线合同）
  ├─ adapter_v2.py   IR → Concat 指令
  ├─ executor_v2.py  Concat stdio 执行与回读校验
  ├─ services/       CLI/HTTP 共用的编排层（新增逻辑优先放这里）
  ├─ server/         FastAPI 应用、SSE、静态托管
  ├─ library/        素材索引、ASR、镜头卡、检索
  ├─ reference/      参考片拆解 → ReferenceProfile
  ├─ imitation/      模仿计划、素材映射、一键全自动
  └─ eval/           评测指标、质量门、标注工作台
web/                 React 19 + TS + Vite（编辑器 UI）
desktop/             Electron 主进程/preload/打包配置
scripts/             回归脚本（test_*.py）与构建脚本
docs/                每个里程碑一份 MD 文档
schema/              IR JSON Schema
```

## 4. 提交要求

1. **一个 PR 只做一件事**，避免混入无关重构；
2. **必须带回归**：在 `scripts/` 新增或更新 `test_*.py`，用统一的
   `check(label, ok, detail)` 形式输出；失败时退出码非 0；
3. **必须带文档**：功能模块在 `docs/` 补一份中文 MD（目的、设计、用法、
   验收、遗留）；改动涉及已有文档时同步更新；
4. **注释与文档用中文**；标识符用英文；
5. 提交信息建议格式：`模块: 一句话说明`，例如
   `services/jobs: 任务重试保留原参数快照`；
6. 不要提交 `.agentcut/` 用户数据、`desktop/release/`、`node_modules/`、
   模型缓存、真实用户素材与任何密钥。

## 5. 测试

```bash
# 全量核心回归（按改动范围选择）
python scripts/test_p0.py
python scripts/test_p1_api.py
python scripts/test_ir_v2.py
python scripts/test_v2_executor.py
python scripts/test_p3_export.py
python scripts/test_p4_home.py
python scripts/test_p4_jobs.py
python scripts/test_p4_models.py
python scripts/test_p4_packaging.py
python scripts/test_p4_quality.py
python scripts/test_p4_release.py          # 含安装/卸载，可加 AGENTCUT_SKIP_INSTALL=1
python scripts/test_p5_compliance.py       # 合规清单

# 前端与桌面
cd web && npm run build
cd desktop && node --test
```

需要真实素材或 Concat 的用例会在缺失时明确跳过，不要伪造通过。

## 6. 安全约定

- sidecar 只监听 `127.0.0.1`，请求必须带一次性 token；token 完整值不入日志；
- Electron 保持 `contextIsolation/sandbox`、关闭 `nodeIntegration`，preload
  只暴露白名单方法；
- 所有外部路径输入必须拒绝目录穿越；外链仅允许白名单；
- 不在代码、日志、评测集中写入用户隐私、真实路径或密钥。

## 7. 许可证与 CLA

- 本项目以 **AGPL-3.0** 发布（见 `LICENSE`），与上游 Concat 保持一致；
- 你提交的代码、文档默认以同一许可证授权；提交即表示你有权这样做；
- 新增第三方依赖前，先确认其许可证与 AGPL-3.0 兼容，并在
  `THIRD_PARTY.md` 登记（名称/版本/来源/许可证/是否随包分发）；
- **不引入非商用（NC）或许可证不明的模型/素材进安装包**；模型一律按需
  下载，不随包分发；
- 参考他人的项目只借鉴设计与接口，不复制其实现代码（除非许可证明确允许
  且保留版权声明）。

## 8. 反馈问题

Issue 请附：操作系统与版本、AgentCut 版本、复现步骤、日志
（`%APPDATA%\AgentCut\home\logs\`），以及脱敏后的 `.agentcut` 工程包。
不要上传未授权的视频素材。
