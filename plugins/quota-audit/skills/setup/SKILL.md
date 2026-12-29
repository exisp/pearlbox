---
name: setup
description: Start or stop recording Claude Code quota percentages for quota-audit. Use when the user asks to set up, turn on, turn off or remove quota-audit recording.
---

Claude Code passes its quota percentages only to the status line, so recording them means changing `statusLine` in the user's `settings.json`. Their current status line keeps showing. Codex needs no setup.

1. Tell the user that this setting will change, and wait for a yes unless they already asked for the setup.
2. Run `../../scripts/quota-audit setup` with `python3`. The path is relative to the folder of this file. To stop recording, add `--undo`.
3. Say that recording starts now, and that a first comparison needs about 30 points of quota use on each side of the date.
