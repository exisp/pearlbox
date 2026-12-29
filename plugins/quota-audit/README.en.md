# quota-audit

[中文](README.md)

Claude Code and Codex tell you what percentage of your quota is gone, but not what one percent is worth. If the quota quietly shrinks, all you have is a feeling that it drains faster.

quota-audit puts two things side by side: the percentage the vendor shows, and the tokens your local logs say you used. That tells you how much work 1% buys, and whether it changed.

```text
Codex 5h [plus] · gpt-6.2-sol via codex_cli_rs
  SHRUNK: 1% buys 33% less than before
  before: 1% ≈ 972.7K tokens, $0.30 at list prices
  since 2026-12-22: 1% ≈ 655.4K tokens, $0.20 at list prices
```

This example comes from simulated data. It is not a record of a real cut.

## Install

Needs Python 3.9 or later and nothing else. Works on macOS and Linux. Windows is untested.

**Claude Code**

```text
/plugin marketplace add exisp/pearlbox
/plugin install quota-audit@pearlbox
/quota-audit:setup
```

Claude Code hands its percentages to the status line and does not keep them. The last step therefore changes `statusLine` in your `settings.json`, and recording starts from there. Your own status line keeps showing. Ask Claude to undo the quota-audit setup to put it back.

**Codex**

```bash
codex plugin marketplace add exisp/pearlbox
codex plugin add quota-audit@pearlbox
```

Codex already logs its percentages, so past weeks can be checked right away.

## Use

Just ask:

- "Did my quota shrink?"
- "Compare before and after December 1."
- "Write a quota report I can attach to an issue."

Without a date, it compares the last 7 days with the 28 days before. It also checks in the background and tells you at the start of a session if 1% started to buy less. In Codex, trust the plugin's hook under `/hooks` first to get this alert.

The report is Markdown with numbers and model names only. It has no prompts, file paths or account details.

## How it works

1. **One scale.** Models and token types cost different amounts, so tokens are weighted by public list prices. The dollars are a yardstick, not what you were charged.
2. **Blocks.** Vendors mostly show whole percentages, so a single percent is too coarse. Each block spans at least 5 points and starts and ends when the number ticks.
3. **Like with like.** Only blocks with the same model, client, speed and plan are compared.
4. **Clear changes only.** It takes 6 blocks on each side, a median that moved by 15% or more, and middle halves that do not overlap. In simulations with random noise and an unchanged quota, about 2% or fewer runs were wrongly called a cut.

## When it can't tell

- **Quota spent elsewhere.** Web chat and other computers draw on the same quota, unseen from here. Rises while nothing ran locally are left out, and if there are too many the answer is "can't tell". Use elsewhere at the same moment as local work cannot be separated, and makes 1% look smaller.
- **Claude Code percentages are only recorded in the terminal.** The desktop app and editor extensions show no status line. Their tokens are counted, but the percentage catches up when you next use the terminal.
- **Switching accounts** back and forth within one quota window mixes their usage.
- **Models without a public price** are skipped and listed. Prices live in [`prices.json`](quota_audit/prices.json).
- **Compressed Codex logs** (`.jsonl.zst`) need the `zstd` command.

## Your data

Everything stays in `~/.quota-audit`, and the program makes no network connections. To uninstall, undo the setup first, then delete that folder.

## Development

```bash
cd plugins/quota-audit
python3 -m unittest discover -s tests -t .
```

[MIT](../../LICENSE)
