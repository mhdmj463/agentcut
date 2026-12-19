# AgentCut

[![ci](https://github.com/mhdmj463/agentcut/actions/workflows/ci.yml/badge.svg)](https://github.com/mhdmj463/agentcut/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/mhdmj463/agentcut?include_prereleases&label=release)](https://github.com/mhdmj463/agentcut/releases)
[![license](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

本地优先的 AI 自动剪辑桌面应用：给素材和脚本（或参考片），自动完成
「索引 → 检索 → 时间线 → 字幕 → 导出」，全程数据留在你自己的机器上。

- 平台：Windows 10/11 x64（桌面安装包）；Python 3.12+（CLI/服务端）
- 状态：**0.1.0 beta**，核心链路可用，持续迭代
- 许可证：[AGPL-3.0](LICENSE)；第三方与模型许可见 [THIRD_PARTY.md](THIRD_PARTY.md)

## 能做什么 / 不能做什么

| 能 | 不能（明确边界） |
|---|---|
| 口播粗剪：转写、去停顿/语气词/重复、生成字幕 | 不是完整专业 NLE（多机位、关键帧曲线等请用剪映） |
| 按脚本装配：脚本 → 语义检索 → IR v2 时间线 | 不生成 B-roll、数字人、换脸 |
| 参考片拆解与一键模仿（结构/节奏/字幕/音乐约束） | 不复制参考片的画面、音频、台词 |
| 本地素材索引：ASR、镜头卡、文本/视觉向量检索 | 不做云端账号、协作、上传 |
| 工程自动备份、崩溃恢复、任务中断重试 | 不保证无人值守出片即可发布（导出后请自检） |
| 导出 IR v2 / FCPXML / Premiere XML / 剪映草稿 | 参考片仅用于提取风格，不进你的成片 |

## 架构

```
React 编辑器（web/）  ── 时间线/IR 编辑、预览、导出页
        │ HTTP + SSE（127.0.0.1，一次性 token）
Electron 壳（desktop/）── 原生对话框、菜单、sidecar 生命周期
        │ spawn
FastAPI sidecar（agentcut/）── 索引、检索、IR v2、评测、任务系统
        │ stdio（JSON 指令 / 回读校验）
Concat 0.2.12（独立进程，AGPL）── 真正的渲染执行
```

IR v2 是唯一时间线合同：UI 编辑、装配、导出共用一份 IR，可回溯任意版本。
FFmpeg 随 sidecar 自带，**干净机器不需要安装 Python/Node/FFmpeg**。

## 快速开始 A：安装包（约 10 分钟出片）

> 适合普通用户。以下步骤在干净 Win10/11 上验证过安装与启动。

**1. 安装**

下载 `AgentCut-Setup-0.1.0.exe` 并运行。
安装包**暂未购买代码签名证书**，Windows 可能提示「已保护你的电脑」：
点 **更多信息 → 仍要运行**。这是未签名安装包的常规提示，不是病毒报警。
安装为单用户模式，不需要管理员权限，可自选安装目录。

**2. 新建项目**

启动后进入「项目主页」→「新建项目」，用系统对话框选择项目目录。
项目是一个 `.agentcut` 目录包（含 IR、素材路径、代理与自动备份），
整个目录可以直接拷贝走；双击 `.agentcut` 也能直接打开。

**3. 导入素材**

把你有权使用的视频/图片放进一个目录（建议先放 3～10 个片段练手），
在编辑器中导入素材目录。

**4. 建立索引（首次需下载模型）**

首次索引会提示下载 ASR 与向量模型（不随安装包分发，许可证见
[THIRD_PARTY.md](THIRD_PARTY.md)）。下载失败可挂镜像或跳过 ASR，
只按关键词检索。

**5. 写脚本并装配**

在「脚本」标签粘贴你的口播稿（可参考
[examples/quickstart/script.txt](examples/quickstart/script.txt) 的格式），
点「生成 IR」得到带素材、节奏、字幕的初剪时间线；不满意可锁定片段后
局部重生成，其余区间时间码不变。

**6. 导出**

点「导出」，首次会引导下载 Concat（AGPL，独立进程，带 SHA256 校验）。
默认导出 720p MP4 + SRT 字幕 + FCPXML。导出页会显示最近一次
发布质量结论（阈值版本、覆盖、未达标原因）。

命令行爱好者见下方「快速开始 B」。

## 快速开始 B：源码运行

```bash
# 1) 后端依赖（建议虚拟环境）
pip install fastapi uvicorn pydantic av==12.* faster-whisper fastembed `
  onnxruntime opencv-contrib-python numpy pillow imageio-ffmpeg `
  jsonschema opencc-python-reimplemented

# 2) 前端
cd web && npm install && npm run build && cd ..

# 3) 启动（编辑器由 FastAPI 托管）
python -m agentcut serve --port 8765

# 或启动桌面壳
cd desktop && npm install && npm start
```

CLI 全链路（装配 + 导出）：

```bash
python -m agentcut index <素材目录>                # 建索引（可加 --no-asr）
python -m agentcut script examples/quickstart/script.txt --out work/units.json
python -m agentcut query work/units.json --out work/query_plan.json
python -m agentcut assemble work/query_plan.json --out work/ir.json
python -m agentcut build work/ir.json --name quickstart
```

口播粗剪与一键模仿：

```bash
python -m agentcut cut <口播视频>                   # 转写→粗剪→字幕→导出
python -m agentcut reference <参考视频>              # 拆解参考片（不复制其内容）
python -m agentcut auto <参考视频> --topic "我的主题"  # 一键全自动
```

完整示例与排错见 [examples/quickstart/README.md](examples/quickstart/README.md)。

## 常见问题

**Q：模型下载失败？**
设置 `HF_ENDPOINT=https://hf-mirror.com` 后重试；或暂时跳过 ASR/向量，
只用关键词检索。模型缓存在用户目录，卸载应用不会删除。

**Q：为什么要单独下载 Concat？**
Concat 是 AGPL-3.0 的渲染引擎，作为独立进程通过 stdio 调用，不静默打包；
首次构建时按清单下载并校验 SHA256，也支持离线包导入。

**Q：我的素材会被上传吗？**
不会。索引、ASR、向量、渲染全部在本地完成，没有云端账号与上传通道。
唯一的外网请求是模型与 Concat 的下载。

**Q：崩溃/断电后工程还在吗？**
编辑器会写自动备份，重新打开时提示「恢复并另存为」，不覆盖原文件；
构建/导出类任务中断后显示「已中断」，可在任务中心一键重试。

**Q：导出很慢？**
优先用「先建工程后导出」；索引阶段先生成 480p 代理；导出前检查会列出
缺模型/缺引擎等原因。

**Q：卸载会删掉我的项目吗？**
不会。项目、模型、日志在 `%APPDATA%\AgentCut\home`，卸载默认保留；
不需要时手动删除该目录即可。

**Q：参考片模仿会抄袭吗？**
拆解只提取结构、节奏、字幕样式、配乐情绪等约束，画面与台词来自你自己的
素材和脚本；评测指标也不会拿参考片内容做对比复刻。

**Q：出片质量有保证吗？**
没有「一键出片即可发布」的承诺。发布质量门（检索、节奏、模仿、端到端）
当前结论与阈值都公开在导出页与 `docs/p4-05-quality-release.md`。

## 文档

| 文档 | 内容 |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | 开发环境、代码结构、提交与测试要求 |
| [THIRD_PARTY.md](THIRD_PARTY.md) | 依赖与模型许可证清单 |
| [ROADMAP.md](ROADMAP.md) | 正在做 / 计划 / 明确不做，以及需求是否会被实现的判断规则 |
| [examples/plugins/README.md](examples/plugins/README.md) | 最小插件接口（IR 后处理钩子）与示例 |
| [docs/p4-summary.md](docs/p4-summary.md) | 桌面产品化阶段总结与遗留问题 |
| [docs/p5-00-readiness.md](docs/p5-00-readiness.md) | 当前阶段（开源发布）计划 |
| [agent-cut-build-plan.md](agent-cut-build-plan.md) | 总体设计铁律与里程碑 |
| [concat-api-reference.md](concat-api-reference.md) | 执行引擎 API 备忘 |

## 参与贡献

欢迎 Issue 与 PR，请先读 [CONTRIBUTING.md](CONTRIBUTING.md)。
提交代码即表示同意以 AGPL-3.0 授权；不要提交未授权素材与任何密钥。
