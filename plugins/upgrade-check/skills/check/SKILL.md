---
name: check
description: Compare two versions of Claude Code or Codex by what they really send to the model. Use when the user asks whether to upgrade, what a new version changed, or why the agent ignores instructions or uses more tokens since an update.
---

The program is `../../scripts/upgrade-check`, relative to the folder of this file. Run it with `python3`, and allow it ten minutes: it downloads both versions into a temporary folder and removes them afterwards.

- `upgrade-check claude` compares the installed Claude Code with the newest one. `upgrade-check codex` does the same for Codex.
- `--from 0.175.0 --to 0.176.0` compares two versions of choice. Use it when the user has already upgraded, or uses the desktop app or an editor extension, which bring their own version.
- `--model NAME` runs both versions with the same model. Use it when the result says the default model changed.

It needs network access to npm and permission to start programs that listen on localhost. If a sandbox blocks that, ask the user to allow this command.

Tell the user the result in their own language: what was lost first, then what grew. Say what a lost item means for them, for example that skills without a description are picked less reliably. A smaller number is not automatically better, and a tool that is no longer listed may be loaded on demand. Do not install or downgrade anything unless the user asks.
