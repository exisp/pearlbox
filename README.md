# 珠匣 pearlbox

给 AI 编程工具用的小插件。

| 插件 | 做什么 | 支持的工具 |
| --- | --- | --- |
| [额度验表 quota-audit](plugins/quota-audit)（[English](plugins/quota-audit/README.en.md)） | 查同样 1% 的额度，换到的活有没有变少，并写成证据 | Claude Code、Codex |
| [升级验货 upgrade-check](plugins/upgrade-check)（[English](plugins/upgrade-check/README.en.md)） | 升级前先比新旧两版：你写的说明还送不送得到模型，会不会多吃额度 | Claude Code、Codex |

## 安装

Claude Code：`/plugin marketplace add exisp/pearlbox`

Codex：`codex plugin marketplace add exisp/pearlbox`

然后按各插件的说明安装。

[MIT](LICENSE)
