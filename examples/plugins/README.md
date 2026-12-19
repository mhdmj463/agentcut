# 插件示例

AgentCut 目前只开放**一个**扩展点：`post_assemble`——在 IR v2 装配完成
之后、交给 Concat 之前，对时间线做一次纯数据变换。

## 目录结构

```
<插件目录>/
├─ plugin.json   清单（必需）
└─ main.py       入口：stdin/stdout 传 IR JSON
```

`plugin.json` 字段：

| 字段 | 必需 | 说明 |
|---|---|---|
| `id` | ✅ | 小写字母/数字/`._-`，2~64 位，全局唯一 |
| `name` | ✅ | 展示名 |
| `version` | ✅ | 语义化版本 |
| `hook` | ✅ | 目前仅 `post_assemble` |
| `entry` | ✅ | 相对路径，必须在插件目录内 |
| `author` / `license` / `description` | — | 建议填写 |
| `network` | — | 必须为 `false` 或省略 |

## 执行协议

```bash
python -m agentcut plugin list
python -m agentcut plugin run --name subtitle-prefix --ir work/ir.json --out work/ir.p.json
```

- 输入：`argv[1]` 是 IR v2 JSON 路径；
- 输出：把修改后的 IR v2 JSON 写到 **stdout**；
- 约束：输入与输出都会过 IR v2 校验；输出上限 8 MB；默认超时 30 秒；
- 失败：退出码非 0 或输出非法 JSON 会被拒绝，不写入结果文件。

## 安装位置

| 位置 | 用途 |
|---|---|
| `examples/plugins/<id>/` | 仓库自带示例 |
| `$AGENTCUT_HOME/plugins/<id>/` | 用户自行安装（默认 `~/.agentcut/plugins`） |
| `$AGENTCUT_PLUGINS_DIR` | 额外目录，优先扫描 |

## 安全边界

- 插件是本机代码，执行前请自行审阅；AgentCut 不做自动下载与静默安装；
- 插件不得访问网络（清单声明会被拒绝），也不应读写用户素材；
- 插件只应修改 IR 数据，不要试图调用 Concat 或写导出目录。

`subtitle-prefix` 是最小示例：给每条字幕加 `[P] ` 前缀，方便确认钩子
被执行。
