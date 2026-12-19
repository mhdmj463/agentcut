# P5-6 社区化

> 日期：2026-12-17
> 前置：P5-5 CI 与 0.1.0（`docs/p5-05-ci-release.md`）
> 回归：`python scripts/test_p5_community.py`

## 1. 目标

让外部用户能自助：提 Issue 自带必要信息，看 ROADMAP 就知道需求会不会
做，有一个安全边界清晰的最小扩展点；与上游 Concat 的关系和升级路径
可追溯。退出条件：新 issue 自带必要信息；需求是否实现可自行判断。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `.github/ISSUE_TEMPLATE/bug_report.yml` | 版本/系统/复现步骤/期望/实际/日志 + 脱敏确认 |
| `.github/ISSUE_TEMPLATE/feature_request.yml` | 场景/方案/边界自查 + 已读 ROADMAP 确认 |
| `.github/ISSUE_TEMPLATE/question.yml` | 环节/具体问题/版本/日志 |
| `.github/ISSUE_TEMPLATE/config.yml` | 关闭空白 Issue，提供文档与安全入口 |
| `ROADMAP.md` | 正在做 / 计划 / 明确不做 / 如何判断需求是否实现 |
| `agentcut/plugins.py` | 最小插件接口：发现、清单校验、IR 钩子执行 |
| `examples/plugins/subtitle-prefix/` | 可运行的示例插件（字幕加前缀） |
| `examples/plugins/README.md` | 插件协议、目录结构、安全边界 |
| `docs/upstream-collaboration.md` | 与 Concat/OpenFilm/OpenMontage 的关系与升级流程 |
| `scripts/test_p5_community.py` | 7 组回归 |

## 3. 插件接口（唯一扩展点）

### 3.1 为什么是这个设计

- 只开放 `post_assemble`：IR v2 是唯一时间线合同，插件只做**纯数据
  变换**，不接触渲染进程、素材文件与网络；
- 输入输出都要过 `V2Plan.validate()`，插件写坏时间线会被拒绝，不会把
  错误传导到 Concat；
- 插件由用户自行放置与审阅，不做自动下载与静默安装，避免供应链风险。

### 3.2 协议

```bash
python -m agentcut plugin list
python -m agentcut plugin run --name subtitle-prefix --ir work/ir.json --out work/ir.p.json
```

- 输入：`argv[1]` 为 IR v2 JSON 路径；
- 输出：修改后的 IR v2 JSON 写到 stdout；
- 限制：输出 ≤ 8 MB、默认超时 30 秒、退出码必须为 0；
- 目录：`examples/plugins/`、`$AGENTCUT_HOME/plugins/`、
  `$AGENTCUT_PLUGINS_DIR`。

### 3.3 安全校验（均有回归覆盖）

| 情形 | 结果 |
|---|---|
| `entry: "../../evil.py"` | 拒绝（不能在插件目录外） |
| 清单声明 `network: true` | 拒绝（接口不支持网络） |
| `hook: post_export` | 拒绝（仅 `post_assemble`） |
| `id: "Bad ID!"` | 拒绝（命名不合规） |
| 输出不是 JSON 或非法 IR | 拒绝并报错，不写结果文件 |

## 4. ROADMAP 的可判断性

`ROADMAP.md` 明确三段：

1. **正在做**：0.1.x 会兑现（补标注、回写模型哈希、修安装问题）；
2. **计划**：0.2 的方向（导出稳定性、检索过滤、`post_export` 钩子、macOS 验证）；
3. **明确不做**：完整 NLE、生成式内容、复制参考片、云端协作、自动执行
   第三方插件、内置 Concat。

并写明判定规则：不在 ROADMAP 也未标 `accepted` 的需求默认不实现。这样
用户不需要追问「会不会做」。

## 5. 本次结果

| 项 | 结果 |
|---|---|
| Issue 模板三套 | ✅ 字段与必填项齐全 |
| ROADMAP 三段 | ✅ 含判断规则 |
| 示例插件可执行 | ✅ 3 条字幕全部加 `[P]` 前缀，输出仍合法 IR v2 |
| 安全边界五项 | ✅ 全部被拒 |
| 上游记录 | ✅ 版本/许可证/独立进程/升级流程 |
| 回归 | ✅ `test_p5_community.py` 全过 |

## 6. 遗留

- Issue 模板中的联系链接目前指向占位地址，仓库托管后替换为真实 README
  与安全政策地址；
- 插件接口未接入图形界面（当前仅 CLI），0.2 再评估是否在「模型管理」
  旁加一个插件面板；
- `post_export` 钩子只在 ROADMAP 中，接口本身尚未实现；
- 上游问题清单（导出进度事件等）待真实工程验证后再提交。
