# 额度验表 quota-audit

[English](README.en.md)

Claude Code 和 Codex 只告诉你额度用了百分之几，不告诉你 1% 是多少。额度要是悄悄变少，你只会觉得“最近怎么用得这么快”，拿不出证据。

额度验表把两样东西对起来算：官方显示的百分比，和本机日志里真实用掉的 token。这样就知道 1% 实际能换多少活，前后有没有变。

```text
Codex 5h [plus] · gpt-6.2-sol via codex_cli_rs
  变少了：同样 1% 比之前少换 33%
  之前: 1% ≈ 972.7K token，按官网价值 $0.30
  2026-12-22 起: 1% ≈ 655.4K token，按官网价值 $0.20
```

上面是用模拟数据跑出来的示例，不是真实的缩水记录。

## 安装

需要 Python 3.9 以上，不用装别的依赖。支持 macOS 和 Linux，Windows 没有测过。

**Claude Code**

```text
/plugin marketplace add exisp/pearlbox
/plugin install quota-audit@pearlbox
/quota-audit:setup
```

Claude Code 只把百分比交给状态栏，自己不存，所以最后一步要改 `settings.json` 里的 `statusLine`，从这一刻开始记录。你原来的状态栏照常显示，说一声“撤销 quota-audit 的 setup”就能改回去。

**Codex**

```bash
codex plugin marketplace add exisp/pearlbox
codex plugin add quota-audit@pearlbox
```

Codex 的日志里本来就有百分比，装上就能查以前的。

## 使用

直接用大白话问：

- “我的额度是不是变少了？”
- “对比一下 12 月 1 号前后。”
- “出一份额度报告，我要去提 issue。”

不指定日期时，比的是最近 7 天和再往前 28 天。插件会在后台定期检查，发现变少了，下次打开时提醒你。Codex 要先在 `/hooks` 里信任这个插件的钩子，才会有自动提醒。

报告是英文的 Markdown，只有数字和模型名，没有聊天内容、文件路径和账号信息。

## 怎么算的

1. **换算成一个数。** 不同模型、不同类型的 token 贵贱不一样，所以按官网公开价格折算。这里的美元只是一把尺子，不是你被扣的钱。
2. **切成小段。** 官方的百分比通常是整数，单看 1% 误差太大。每一段至少涨 5 个百分点，而且都从数字跳动的那一刻开始和结束。
3. **只比同类。** 模型、客户端、速度档位、套餐都一样的段才放在一起比。
4. **够明显才下结论。** 前后各要有 6 段，中位数差 15% 以上，而且两边中间一半的数据完全不重叠，才会说“变少了”。用随机波动的模拟数据测过，额度没变却误报的概率约 2% 或更低。

## 什么时候算不准

- **额度也花在别处。** 网页聊天、别的电脑都会扣同一份额度，本机看不到。本机没干活时涨的部分会剔除，剔除得太多就直接说“算不准”。但如果两边同时在用，就分不出来，结果会偏向“变少了”。
- **Claude Code 只在终端里能记到百分比。** 桌面版和编辑器插件不显示状态栏，它们用掉的 token 会算进去，但百分比要等你下次用终端时才更新。
- **同一个时间窗口里来回切换账号**，用量会混在一起。
- **没有公开价格的模型**会跳过，并列出名字。价格写在 [`prices.json`](quota_audit/prices.json) 里，可以自己补。
- **Codex 压缩过的旧日志**（`.jsonl.zst`）要装了 `zstd` 命令才读得到。

## 数据放在哪

全部在本机的 `~/.quota-audit`，程序不联网。卸载时先撤销 setup，再删掉这个文件夹。

## 开发

```bash
cd plugins/quota-audit
python3 -m unittest discover -s tests -t .
```

| 文件 | 做什么 |
| --- | --- |
| `claude.py`、`codex.py` | 读两家的日志 |
| `recorder.py`、`statusline.py` | 记录 Claude Code 的百分比，安装和撤销 |
| `ledger.py` | 本地账本 |
| `blocks.py` | 把历史切成可以比较的小段 |
| `verdict.py` | 判断有没有变 |
| `render.py`、`cli.py` | 输出和命令行 |

[MIT](../../LICENSE)
