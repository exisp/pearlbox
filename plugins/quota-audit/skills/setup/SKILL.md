---
name: setup
description: Start or stop recording Claude Code quota percentages for quota-audit. Use when the user asks to set up, turn on, turn off or remove quota-audit recording.
---

Claude Code does not write its quota percentages to its logs. This plugin reads them from the status line, which means changing `statusLine` in the user's `settings.json`. Their current status line keeps showing. Codex needs no setup. With an API key there are no quota percentages to record.

1. Tell the user that this setting will change, and wait for a yes unless they already asked for the setup.
2. Run `../../scripts/quota-audit setup` with `python3`. The path is relative to the folder of this file. To stop recording, add `--undo`.
3. Say that recording starts now, and that a first comparison needs about 40 points of quota use, on at least three days, on each side of the date.
