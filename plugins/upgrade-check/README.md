# 升级验货 upgrade-check

[English](README.en.md)

Claude Code 和 Codex 几乎天天更新。新版可能不再把你写的说明发给模型，也可能多发一大堆内容，多花你的额度。这些变化从界面上看不出来。

升级验货把旧版和新版都下载到临时文件夹，各跑一遍，对比它们到底给模型发了什么。模型由本机上的一个假服务器代替，所以不用登录，也不花额度。

```text
Codex 0.175.0 → 0.176.0
  丢了：个人技能的描述，模型收不到了
  丢了：项目技能的描述，模型收不到了
  你开口之前就发出去的内容：60.2K → 52.7K 字符（-12%）
  开场不再列出的工具（可能改成用到时才加载）：request_user_input
  开场新列出的工具：list_agent_models
  另外 14 项没有差别
```

这是真实结果。从 0.176.0 起，Codex 默认只告诉模型技能叫什么，不再告诉它什么时候该用（[改动](https://github.com/openai/codex/pull/65812)，[有人因此发现技能不触发](https://github.com/openai/codex/issues/67374)）。想改回来，运行 `codex features disable omit_skill_descriptions`。

## 安装

需要 Python 3.9 以上和 npm。支持 macOS 和 Linux，Windows 不支持。

**Claude Code**

```text
/plugin marketplace add exisp/pearlbox
/plugin install upgrade-check@pearlbox
```

**Codex**

```bash
codex plugin marketplace add exisp/pearlbox
codex plugin add upgrade-check@pearlbox
```

不装插件也能用：

```bash
git clone https://github.com/exisp/pearlbox
cd pearlbox/plugins/upgrade-check
python3 scripts/upgrade-check codex
```

## 使用

直接用大白话问：

- “Claude Code 新版能升吗？”
- “Codex 0.175.0 和 0.176.0 差在哪？”
- “升级以后它老是不听 CLAUDE.md，帮我查查。”

也可以自己运行（先按上面的办法 clone 下来）：

```bash
python3 scripts/upgrade-check claude                              # 已安装的版本和最新版比
python3 scripts/upgrade-check codex --from 0.175.0 --to 0.176.0   # 指定两个版本
python3 scripts/upgrade-check claude --model claude-opus-5-6      # 两边用同一个模型
```

每次会临时占用约 1 GB 硬盘，查完就删。你装好的版本和设置不会动。

退出码是 0 表示没有问题，1 表示有东西丢了或者变大了 25% 以上，2 表示没查成。可以放进 CI。

## 查什么

| | Claude Code | Codex |
| --- | --- | --- |
| 说明文件 | 个人、项目、子文件夹的 CLAUDE.md，`@` 引入的文件，限定路径的规则 | 个人、项目、子文件夹的 AGENTS.md，`developer_instructions` |
| 扩展 | 技能和子代理的描述，SessionStart 和 PostToolUse 钩子加的话，`--append-system-prompt` | 技能的描述 |
| 输出 | 命令和 MCP 工具分别输出 6K、24K、230K 字符时，模型收到多少 | 同左 |
| 开销 | 开场发送的字符数，列出的工具，后面的请求会不会让缓存失效 | 同左 |

做法是在一个临时项目里，给每个地方写一句独一无二的话，再看它有没有出现在请求里。

## 查不到什么

- **厂商在服务器上临时开关的功能。** 这里没有登录账号，看到的是安装包自带的行为，你账号上的可能不一样。
- **交互界面、桌面版和编辑器插件。** 只测了非交互模式（`claude -p` 和 `codex exec`）。
- **你自己的插件、钩子和 MCP。** 用的是临时项目，不读你的设置。
- **模型听不听话。** 只能确定说明有没有送到，送到以后模型照不照做，这里看不出来。
- **措辞的变化。** 想逐字对比系统提示词，看 [claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts) 或 [phistory](https://github.com/WEIFENG2333/phistory)。

目前是 0.1.0，用 Claude Code 2.1.200 到 2.1.358、Codex 0.113.0 到 0.180.0 之间的十几个版本试过。更老的版本可能跑不起来。

## 隐私

被测的程序在干净的环境里运行，拿不到你的密钥、账号和设置，网络代理也指向本机，由假服务器拒绝所有外部连接。跟踪过 Claude Code 2.1.358 和 Codex 0.180.0 的网络连接，都只连了本机。只有下载安装包时会访问 npm。

## 开发

```bash
cd plugins/upgrade-check
python3 -m unittest discover -s tests -t .
```

[MIT](../../LICENSE)
