"""Words and tables: the terminal summary (Chinese or English) and the report for a public issue."""

import locale
import os
from datetime import datetime, timedelta, timezone

from . import __version__
from .blocks import BLOCK_POINTS, Meter
from .pricing import TABLE
from .verdict import (
    GREW,
    MIN_BLOCKS,
    MIN_CHANGE,
    MIN_DAYS,
    OUTSIDE,
    SHRUNK,
    STEADY,
    TOO_LITTLE,
    WORKLOAD,
    Finding,
    Period,
)

TOOLS = {"claude": "Claude Code", "codex": "Codex"}
REPORT_WEEKS = 12

MIXED, UNPRICED, LOCKED = "mixed", "unpriced", "locked"  # why something was left out

TEXT = {
    "en": {
        SHRUNK: "SHRUNK: 1% buys {change} less than before",
        GREW: "GREW: 1% buys {change} more than before",
        STEADY: "no clear change",
        OUTSIDE: "can't tell: 1% looks {change} smaller, but {unseen} of the rise happened while nothing ran here",
        "outside_before": "can't tell: 1% looks {change} larger, but before, {unseen} of the rise happened while "
        "nothing ran here",
        WORKLOAD: "can't tell: 1% looks {change} {direction}, but the mix of tokens changed too, which may explain it",
        TOO_LITTLE: "{before} blocks on {before_days} days before, {after} on {after_days} since",
        "smaller": "smaller",
        "larger": "larger",
        "before": "before",
        "since": "since {split}",
        "rate": "1% ≈ {tokens} tokens, ${dollars:.2f} at list prices",
        "too_few": "Not enough data yet (needs {need} blocks on {days} days on each side):",
        "empty": "Not enough quota readings yet to compare anything.",
        "setup": "Claude Code is not being recorded yet. Run /quota-audit:setup in Claude Code.",
        "setup_again": "Run /quota-audit:setup once more: your status line still has the setup of version 0.1.0, "
        "and would break if {home} were deleted.",
        "line_off": "Claude Code shows no status line while disableAllHooks is on in settings.json, so nothing can be "
        "recorded.",
        MIXED: "{meter}: {count} of {total} blocks left out, because over a tenth of the work in them came from "
        "another model or client. Only stretches that stay with one can be compared.",
        UNPRICED: "Left out, no known price: {models}",
        LOCKED: "Left out, no permission to read: {count} logs, such as {path}. Without the work in them, 1% looks "
        "smaller than it is.",
        "access": "It has to read the logs and settings of Claude Code and Codex and write to {home}. "
        "In a sandbox, allow this command to run outside it.",
        "alert": "quota-audit: {meter}, {setup}: 1% now buys {change} less than before. "
        "Ask for a quota-audit report to see the evidence.",
    },
    "zh": {
        SHRUNK: "变少了：同样 1% 比之前少换 {change}",
        GREW: "变多了：同样 1% 比之前多换 {change}",
        STEADY: "没有明显变化",
        OUTSIDE: "算不准：看着少了 {change}，但有 {unseen} 的额度是在本机没干活时涨的，可能花在网页或别的电脑上",
        "outside_before": "算不准：看着多了 {change}，但之前有 {unseen} 的额度是在本机没干活时涨的，可能花在别处",
        WORKLOAD: "算不准：看着{direction}了 {change}，但缓存、输出这些 token 的比例也变了，可能是干的活不一样",
        TOO_LITTLE: "之前 {before} 段、{before_days} 天，之后 {after} 段、{after_days} 天",
        "smaller": "少",
        "larger": "多",
        "before": "之前",
        "since": "{split} 起",
        "rate": "1% ≈ {tokens} token，按官网价值 ${dollars:.2f}",
        "too_few": "数据还不够，暂时没法比（前后各要 {need} 段、{days} 天）：",
        "empty": "额度记录还太少，没法比较。",
        "setup": "Claude Code 还没开始记录，先在 Claude Code 里运行 /quota-audit:setup",
        "setup_again": "请再运行一次 /quota-audit:setup：状态栏用的还是 0.1.0 的设置，删掉 {home} 就会坏",
        "line_off": "settings.json 里开了 disableAllHooks，Claude Code 不显示状态栏，所以没法记录",
        MIXED: "{meter}：{total} 段里有 {count} 段没算，因为混进了一成以上别的模型或客户端。一段时间只用一个才能比",
        UNPRICED: "没有公开价格、没算进去的模型：{models}",
        LOCKED: "有 {count} 个日志没权限读，没算进去，比如 {path}。少算了这部分活，1% 会显得更不耐用",
        "access": "需要能读 Claude Code 和 Codex 的日志、设置，并能写 {home}。在沙箱里的话，要允许它到沙箱外运行",
        "alert": "额度验表：{meter}，{setup}，同样 1% 比之前少换 {change}。想看证据，直接说“出一份额度报告”。",
    },
}


def language() -> str:
    chosen = os.environ.get("QUOTA_AUDIT_LANG") or os.environ.get("LC_ALL") or os.environ.get("LANG")
    return "zh" if (chosen or locale.getlocale()[0] or "").lower().startswith(("zh", "chinese")) else "en"


def say(key: str, **values) -> str:
    return TEXT[language()][key].format(**values)


def percent(share: float) -> str:
    return f"{abs(share):.0%}"


def day(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d")


def short(tokens: float) -> str:
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if tokens >= size:
            return f"{tokens / size:.1f}{unit}"
    return f"{tokens:.0f}"


def meter_name(meter: Meter) -> str:
    hours = meter.minutes / 60
    window = f"{hours / 24:g}d" if hours >= 24 else f"{hours:g}h"
    extra = [name for name in (meter.limit, meter.plan) if name not in ("plan", "codex", "unknown")]
    return " ".join([TOOLS[meter.tool], window, *(f"[{name}]" for name in extra)])


def outcome(finding: Finding, lang: str) -> str:
    before, after = finding.before, finding.after
    if finding.outcome == TOO_LITTLE:
        return TEXT[lang][TOO_LITTLE].format(
            before=len(before.blocks), before_days=before.days, after=len(after.blocks), after_days=after.days
        )
    larger = finding.change > 0
    return TEXT[lang]["outside_before" if larger and finding.outcome == OUTSIDE else finding.outcome].format(
        change=percent(finding.change),
        direction=TEXT[lang]["larger" if larger else "smaller"],
        unseen=percent((before if larger else after).unseen),
    )


def summary(found, split: float, left_out=(), advice: str = "") -> str:
    lang = language()
    text = TEXT[lang]
    lines = []
    too_few = [finding for finding in found if finding.outcome == TOO_LITTLE]
    for finding in found:
        if finding in too_few:
            continue
        lines += [f"{meter_name(finding.meter)} · {finding.setup}", f"  {outcome(finding, lang)}"]
        for label, side in ((text["before"], finding.before), (text["since"].format(split=day(split)), finding.after)):
            lines.append(f"  {label}: " + text["rate"].format(tokens=short(side.tokens), dollars=side.rate()))
        lines.append("")
    if too_few:
        lines.append(text["too_few"].format(need=MIN_BLOCKS, days=MIN_DAYS))
        lines += [f"  {meter_name(f.meter)} · {f.setup}: {outcome(f, lang)}" for f in too_few]
        lines.append("")
    if not found and MIXED not in dict(left_out):
        lines += [text["empty"], ""]
    lines += [text[key].format(**values) for key, values in left_out]
    if advice:
        lines.append(advice)
    return "\n".join(lines).rstrip()


def alert(finding: Finding) -> str:
    return TEXT[language()]["alert"].format(
        meter=meter_name(finding.meter), setup=finding.setup, change=percent(finding.change)
    )


def report(found, histories, left_out, split: float) -> str:
    """Markdown for a public issue. It holds numbers and labels only, so it is always in English."""
    lines = ["# Quota audit", "", f"What 1% of the quota bought before and after {day(split)}.", ""]
    enough = [finding for finding in found if finding.outcome != TOO_LITTLE]
    if not enough:
        lines += ["There is not enough data yet to compare the two periods.", ""]
    notes = [TEXT["en"][key].format(**{**values, "path": "(hidden)"}) for key, values in left_out]
    lines += [*(f"- {note}" for note in notes), ""] if notes else []
    for finding in enough:
        lines += [f"## {meter_name(finding.meter)}, {finding.setup}", "", f"**{outcome(finding, 'en')}**", ""]
        lines += ["| | Blocks | 1% bought (median) | Middle half | Tokens per 1% | Cached | Rise with no local work |"]
        lines += ["| --- | --- | --- | --- | --- | --- | --- |"]
        lines += [row("Before", finding.before), row("After", finding.after), ""]
        lines += weekly(histories[finding.meter], finding.setup)
    lines += [
        "<details><summary>How this was measured</summary>",
        "",
        "- Percentages are the ones the vendor reports to the local client. Token counts come from the client's logs.",
        f"- Tokens are weighted by public list prices (checked {TABLE['checked']}) to put models and token "
        "types on one scale. The dollar figure is a yardstick, not a bill.",
        f"- History is cut into blocks of at least {BLOCK_POINTS} points, each starting and ending when the "
        "percentage ticks. Only blocks with the same model, client, speed and plan are compared.",
        f"- A change is reported when the median moved by {percent(MIN_CHANGE)} or more and the middle "
        "halves do not overlap.",
        "- The vendor's own weights are not public. So a change is only reported if it points the same way when each "
        "kind of token counts half or twice its price, and cached tokens nothing or twice, in every combination, also "
        "if 1-hour cache writes cost no more than 5-minute ones.",
        "- Rises with no local activity around them are left out. Usage elsewhere at the very same time as "
        "local work cannot be told apart and would make 1% look smaller.",
        f"- quota-audit {__version__}. No prompts, paths or account details are included.",
        "",
        "</details>",
    ]
    return "\n".join(lines) + "\n"


def row(label: str, side: Period) -> str:
    low, high = side.middle
    return (
        f"| {label} | {len(side.blocks)} | ${side.rate():.2f} | ${low:.2f} to ${high:.2f} "
        f"| {short(side.tokens)} | {percent(side.cache_share)} | {percent(side.unseen)} |"
    )


def weekly(history, setup: str):
    weeks = {}
    for block in history.blocks:
        if block.setup == setup:
            date = datetime.fromtimestamp(block.start, timezone.utc).date()
            weeks.setdefault(date - timedelta(days=date.weekday()), []).append(block)
    lines = ["| Week of | Blocks | 1% bought (median) |", "| --- | --- | --- |"]
    for monday, blocks in sorted(weeks.items())[-REPORT_WEEKS:]:
        lines.append(f"| {monday} | {len(blocks)} | ${Period(blocks, 0).rate():.2f} |")
    return [*lines, ""]
