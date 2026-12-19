# P5-2 README 与 10 分钟跑通示例

> 日期：2026-12-13
> 前置：P5-1 合规与许可（`docs/p5-01-compliance.md`）
> 回归：`python scripts/test_p5_readme.py`

## 1. 目标

陌生人按 README 能独立完成「安装 → 导入素材 → 出片」，不需要提问；
README 同时说清能力边界、架构与常见问题，未签名安装包的 SmartScreen
处理办法写在显眼位置。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `README.md` | 项目简介、能/不能边界表、架构图、安装包与源码两条快速开始、8 条 FAQ、文档索引、贡献指引 |
| `examples/quickstart/script.txt` | 原创中文口播示例稿（素材整理主题，约 300 字），不含任何参考片台词 |
| `examples/quickstart/README.md` | GUI 与 CLI 两条路径的分步说明、验证清单、排错表 |
| `scripts/test_p5_readme.py` | 6 组检查：章节、链接、示例文件、真实 CLI 解析、命令注册、文档同步 |
| `docs/p5-02-readme-quickstart.md` | 本文 |

## 3. 设计要点

1. **两条路径**：普通用户走安装包 + GUI（新建项目 → 导入素材 → 索引 →
   脚本生成 IR → 导出）；开发者走源码 + CLI（index → script → query →
   assemble → build → inspect）。文档中出现的每个 CLI 子命令都与
   `agentcut/cli.py` 的注册表对照校验，避免文档漂移。
2. **边界前置**：「能做什么/不能做什么」放在最前，明确不做生成式视频、
   不复制参考片、不做云端协作、不承诺一键出片即可发布。
3. **SmartScreen 明示**：安装包未签名，README 与 quickstart 都写明
   「更多信息 → 仍要运行」，避免用户误判为病毒。
4. **示例脚本可执行**：`script.txt` 不是摆设，回归会真实调用
   `agentcut script` 解析并断言产出 ≥3 个语义单元。
5. **FAQ 对应真实行为**：模型镜像、数据不上传、崩溃恢复、卸载保留
   `%APPDATA%\AgentCut\home` 等回答均与 P4 实现一致。

## 4. 验收结果

| 项 | 结果 |
|---|---|
| README 章节与边界声明齐全 | ✅ |
| README 本地文档链接全部有效 | ✅（正则提取逐个检查） |
| quickstart 示例文件齐全 | ✅ |
| 示例脚本真实解析成功 | ✅（CLI 实际运行，产出语义单元） |
| 文档中的 CLI 命令全部已注册 | ✅ |
| p5-00 / PROJECT_STATUS 同步 | ✅ |

## 5. 遗留

- 「陌生人 10 分钟出片」的计时验收仍需真实用户在干净机走一遍（人工
  可用性测试），本里程碑保证路径、命令与说明可执行；
- README 中的 release 下载链接待 P5-5 CI 产出后替换为正式地址；
- 截图/GIF 演示未加入（避免携带未授权素材），后续用自有素材补；
- 公开评测集与跑分在 P5-3 落地。
