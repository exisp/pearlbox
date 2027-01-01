---
name: check
description: Check whether 1% of the user's Claude Code or Codex quota buys less work than before, or write a report of it. Use when they say their limit drains faster, suspect the quota was cut, or want evidence for a complaint.
---

The program is `../../scripts/quota-audit`, relative to the folder of this file. Run it with `python3`.

- `quota-audit check` compares the last 7 days with the 28 days before.
- `quota-audit check --split 2026-12-01` compares before and after a day the user suspects.
- `quota-audit report -o quota-report.md` writes the evidence as Markdown, ready for a GitHub issue. It takes `--split` too.

Tell the user the result in their own language, in one or two sentences per meter. Keep the program's level of certainty: "no clear change", "can't tell" and "not enough data" are answers, not hints of a cut. The dollar figure is a yardstick at list prices, not money they were charged.

It reads the logs and settings of both tools and writes to `~/.quota-audit`. If a sandbox blocks that, ask the user to allow this command outside it.

Since 14 December 2026, ChatGPT chats other than Instant count toward the Codex quota on Plus, Pro and Business. When a Codex result compares days before and after that, say that this may be the reason.

If it says Claude Code is not being recorded yet, offer the `setup` skill. Do not post a report anywhere unless the user asks.
