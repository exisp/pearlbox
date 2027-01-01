"""The result in words, Chinese or English."""

import locale
import os

from .compare import Difference
from .probe import Facts

TEXT = {
    "en": {
        "lost": "LOST: {what} no longer reaches the model",
        "gained": "new: {what} now reaches the model",
        "neither": "neither version sends {what} to the model",
        "grew": "BIGGER: {what}, {before} → {after} characters ({change})",
        "shrank": "smaller: {what}, {before} → {after} characters ({change})",
        "tools_gone": "tools no longer listed at the start, perhaps loaded on demand now: {tools}",
        "tools_new": "tools newly listed at the start: {tools}",
        "model": "default model: {before} → {after}. Add --model to compare both with the same one.",
        "start_line": "sent before you say anything: {before} → {after} characters ({change})",
        "same": "no difference in the other {count} checks",
        "limits": "Checked in non-interactive mode, without an account and without your own plugins and settings.",
        "newest": "{tool} {version} is already the newest version. Use --from to compare with an older one.",
        "missing": "{tool} was not found. Use --from to say which version you have.",
        "managed": "{folder} holds settings of your company or administrator. They apply here too: they can change the "
        "result, and can send the test requests to your company's server.",
        "installing": "Downloading {tool} {old} and {new} into a temporary folder...",
        "failed": "{tool} {version} did not run: {reason}",
        "user-memory": "your personal {memory}",
        "project-memory": "the project's {memory}",
        "imported-file": "a file imported with @ in CLAUDE.md",
        "nested-memory": "{memory} in a subfolder",
        "nested-memory-shell": "CLAUDE.md in a subfolder whose files are read with shell commands",
        "project-rule": "a project rule with paths",
        "user-rule": "a personal rule with paths",
        "skill": "the description of a project skill",
        "user-skill": "the description of a personal skill",
        "project-skill": "the description of a project skill",
        "agent": "the description of a custom subagent",
        "session-hook": "text added by a SessionStart hook",
        "tool-hook": "text added by a PostToolUse hook",
        "appended-prompt": "text from --append-system-prompt",
        "developer-instructions": "developer_instructions from config.toml",
        "shell": "output of a shell command",
        "mcp": "output of an MCP tool",
        "cache_lost": "CACHE: the prompt cache no longer applies: it is off, or later requests change earlier ones",
        "cache_gained": "the prompt cache applies now",
        "cache_neither": "the prompt cache applies in neither version",
        "start": "what is sent before you say anything",
        "shell-output": "what the model gets from a shell command that prints {size}",
        "mcp-output": "what the model gets from an MCP tool that returns {size}",
    },
    "zh": {
        "lost": "丢了：{what}，模型收不到了",
        "gained": "补上了：{what}，模型现在能收到",
        "neither": "两个版本都没把{what}发给模型",
        "grew": "变大：{what}，{before} → {after} 字符（{change}）",
        "shrank": "变小：{what}，{before} → {after} 字符（{change}）",
        "tools_gone": "开场不再列出的工具（可能改成用到时才加载）：{tools}",
        "tools_new": "开场新列出的工具：{tools}",
        "model": "默认模型：{before} → {after}。有些差别可能是换模型带来的，加 --model 可以用同一个模型比",
        "start_line": "你开口之前就发出去的内容：{before} → {after} 字符（{change}）",
        "same": "另外 {count} 项没有差别",
        "limits": "以上是在非交互模式下测的，没有登录账号，也没有用你自己的插件和设置。",
        "newest": "{tool} {version} 已经是最新版。想和旧版比，用 --from 指定版本",
        "missing": "没找到 {tool}。用 --from 指定你在用的版本",
        "managed": "{folder} 里有公司或管理员下发的设置，测试时也会生效：结果可能受影响，请求也可能发到公司的服务器",
        "installing": "正在把 {tool} {old} 和 {new} 下载到临时文件夹……",
        "failed": "{tool} {version} 没跑起来：{reason}",
        "user-memory": "个人的 {memory}",
        "project-memory": "项目的 {memory}",
        "imported-file": "CLAUDE.md 里用 @ 引入的文件",
        "nested-memory": "子文件夹里的 {memory}",
        "nested-memory-shell": "子文件夹里的 CLAUDE.md（用命令读那里的文件时）",
        "project-rule": "项目里限定路径的规则",
        "user-rule": "个人的限定路径的规则",
        "skill": "项目技能的描述",
        "user-skill": "个人技能的描述",
        "project-skill": "项目技能的描述",
        "agent": "自定义子代理的描述",
        "session-hook": "SessionStart 钩子加的话",
        "tool-hook": "PostToolUse 钩子加的话",
        "appended-prompt": "--append-system-prompt 加的话",
        "developer-instructions": "config.toml 里的 developer_instructions",
        "shell": "命令的输出",
        "mcp": "MCP 工具的输出",
        "cache_lost": "缓存失效：要么关掉了，要么后面的请求会改动前面发过的内容",
        "cache_gained": "缓存恢复：新版用得上缓存了",
        "cache_neither": "两个版本都用不上缓存",
        "start": "你开口之前就发出去的内容",
        "shell-output": "命令输出 {size} 字符时，模型收到的",
        "mcp-output": "MCP 工具返回 {size} 字符时，模型收到的",
    },
}


def language() -> str:
    chosen = os.environ.get("UPGRADE_CHECK_LANG") or os.environ.get("LC_ALL") or os.environ.get("LANG")
    return "zh" if (chosen or locale.getlocale()[0] or "").lower().startswith(("zh", "chinese")) else "en"


def say(key: str, **values) -> str:
    return TEXT[language()][key].format(**values)


def short(size: int) -> str:
    return f"{size / 1000:.1f}K" if size >= 1000 else str(size)


def change(before: int, after: int) -> str:
    return f"{after / before - 1:+.0%}" if before else "+"


def name(what: str, tool: str) -> str:
    source, _, size = what.partition("-")
    if size.endswith("K"):
        return say(f"{source}-output", size=size)
    return say(what, memory="CLAUDE.md" if tool == "Claude Code" else "AGENTS.md")


def arrival(kind: str, what: str, tool: str) -> str:
    return say(f"cache_{kind}") if what == "cache" else say(kind, what=name(what, tool))


def result(tool: str, versions, old: Facts, new: Facts, found: Difference) -> str:
    lines = [f"{tool} {versions[0]} → {versions[1]}"]
    lines += [arrival("lost", what, tool) for what in found.lost]
    for kind, rows in (("grew", found.grew), ("shrank", found.shrank)):
        for what, before, after in rows:
            size = {"before": short(before), "after": short(after), "change": change(before, after)}
            lines.append(say(kind, what=name(what, tool), **size))
    lines += [arrival("gained", what, tool) for what in found.gained]
    lines += [arrival("neither", what, tool) for what in found.neither]
    if "start" not in [row[0] for row in found.grew + found.shrank]:
        size = {"before": short(old.start), "after": short(new.start), "change": change(old.start, new.start)}
        lines.append(say("start_line", **size))
    if found.tools_gone:
        lines.append(say("tools_gone", tools=", ".join(found.tools_gone)))
    if found.tools_new:
        lines.append(say("tools_new", tools=", ".join(found.tools_new)))
    if old.model != new.model:
        lines.append(say("model", before=old.model, after=new.model))
    lines.append(say("same", count=found.same))
    return "\n  ".join(lines) + "\n\n" + say("limits")
