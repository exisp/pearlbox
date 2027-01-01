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

Needs Python 3.9 or later and nothing else. Works on macOS and Linux.

This is 0.1.1. It has been tested with simulated data and a mock server, not yet over time on a real subscription. Windows is untested.

**Claude Code**

```text
/plugin marketplace add exisp/pearlbox
/plugin install quota-audit@pearlbox
/quota-audit:setup
```

Claude Code's logs do not hold the percentages, so this plugin reads them from the status line. The last step therefore changes `statusLine` in your `settings.json`, and recording starts from there. Your own status line keeps showing. Ask Claude to undo the quota-audit setup to put it back. With an API key there are no quota percentages, so there is nothing to check.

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

Since 0.176.0, Codex by default does not tell the model what a skill is for. If nothing happens, name it: "check with quota-audit".

Without a date, it compares the last 7 days with the 28 days before. It also checks in the background and tells you at the start of a session if 1% started to buy less. In Codex, trust the plugin's hook under `/hooks` first to get this alert.

The report is Markdown with numbers and the names of models, clients and plans. It has no prompts, file paths or account details.

## How it works

1. **One scale.** Models and token types cost different amounts, so tokens are weighted by public list prices. The dollars are a yardstick, not what you were charged.
2. **Blocks.** Vendors mostly show whole percentages, so a single percent is too coarse. Each block spans at least 5 points and starts and ends when the number ticks.
3. **Like with like.** Only blocks with the same model, client, speed and plan are compared. A block with more than a tenth of another model is not used.
4. **Clear changes only.** It takes 8 blocks on at least 3 days on each side, a median that moved by 15% or more, and middle halves that do not overlap.
5. **A second yardstick.** Nobody outside knows how much each kind of token weighs in the quota. So every kind is counted at half and at twice its price, cached tokens at nothing and at twice, in every combination. Claude Code caches for 5 minutes in subagents and for an hour in the main conversation, which costs 60% more on the price list but perhaps not in the quota, so that is tried as well. Only if all of them show a drop of at least 3% does the answer say "shrunk". Otherwise it is "can't tell".

In a simulation, 480 users with an unchanged quota were checked every 6 hours for three months. They moved between kinds of work, used subagents a lot or not at all, and two thirds of them had weights that differ from the price list. None was wrongly told "shrunk" or "grew".

The price is that it misses real cuts. With similar work, a smaller 5-hour quota was found this often:

| Cut by | One week later | Three weeks later |
| --- | --- | --- |
| A third | 50% to 65% | 65% to 75% |
| A quarter | 40% | 60% |

That is for weights not far from the price list. If cached tokens turn out to be free, or the weights are far off, it is about 45% and 30% after three weeks. The weekly quota moves slowly, so one week often gives too little data and the answer is "not enough data". Compare around the same date again a few weeks later: the chance is then a little better than for the 5-hour quota. If the quota shrinks while your work changes too, the answer is mostly "can't tell".

## When it can't tell

- **Quota spent elsewhere.** Web chat and other computers draw on the same quota, unseen from here. Rises while nothing ran locally are left out, and if there are too many the answer is "can't tell". Use elsewhere at the same moment as local work cannot be separated, and makes 1% look smaller.
- **Work paid for outside the quota.** On some plans Fable, for example, bills to usage credits. Below a tenth of the work it goes unnoticed and makes 1% look larger.
- **Since 14 December 2026 the Codex quota covers chats too.** On Plus, Pro and Business, ChatGPT chats other than Instant [share the allowance](https://learn.chatgpt.com/docs/whats-new/chat-and-work) with Codex. In a comparison across that day, "shrunk" may only mean that your chats now count.
- **Some calls are not in the logs.** The safety check of auto mode, session titles and web search in Claude Code, and session titles in Codex, call a model without a trace in the local logs. When their share changes, the result shifts.
- **Claude Code percentages come from the status line.** Without one, as in `claude -p`, only tokens are counted and the percentage catches up when you next open the terminal interface. A project that sets its own status line is not recorded either. If computers with different home folders share one `settings.json`, only the one that ran the setup last records. The desktop app and editor extensions are untested.
- **Switching accounts** back and forth within one quota window mixes their usage.
- **Models without a public price** are skipped and listed. Prices live in [`prices.json`](quota_audit/prices.json).
- **Compressed Codex logs** (`.jsonl.zst`) need the `zstd` command.

## Your data

Everything stays in `~/.quota-audit`, and the program makes no network connections.

Uninstall in this order: undo the setup, remove the plugin, then delete that folder. In another order nothing breaks: your own status line keeps showing, but `settings.json` still holds the command of this plugin. A setup made by 0.1.0 lacks this protection until you run the setup once more; a check reminds you. If the plugin is in both Claude Code and Codex, update both before you undo the setup.

## Development

```bash
cd plugins/quota-audit
python3 -m unittest discover -s tests -t .
```

[MIT](../../LICENSE)
