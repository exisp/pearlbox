# upgrade-check

[中文](README.md)

Claude Code ships almost every working day, Codex about twice a week. A new version may stop sending your instructions to the model, or send far more than before and use up your quota faster. Neither shows in the interface.

upgrade-check downloads the old and the new version into a temporary folder, runs both, and compares what they really send to the model. A stand-in server on your machine plays the model, so it needs no account and uses no quota.

```text
Codex 0.175.0 → 0.176.0
  LOST: the description of a personal skill no longer reaches the model
  LOST: the description of a project skill no longer reaches the model
  sent before you say anything: 72.8K → 61.2K characters (-16%)
  tools no longer listed at the start, perhaps loaded on demand now: request_user_input
  tools newly listed at the start: list_agent_models
  no difference in the other 14 checks
```

This is a real result. Since 0.176.0, Codex by default tells the model only what a skill is called, not when to use it ([the change](https://github.com/openai/codex/pull/65812), [a report of skills no longer triggering](https://github.com/openai/codex/issues/67374)). To undo it, run `codex features disable omit_skill_descriptions`.

## Install

Needs Python 3.9 or later and npm. Works on macOS and Linux, not on Windows.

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

Or without the plugin:

```bash
git clone https://github.com/exisp/pearlbox
cd pearlbox/plugins/upgrade-check
python3 scripts/upgrade-check codex
```

## Use

Just ask. Since 0.176.0 Codex does not tell the model what a skill is for, so if nothing happens, name it: "check with upgrade-check".

- "Is the new Claude Code safe to upgrade to?"
- "What changed between Codex 0.175.0 and 0.176.0?"
- "It ignores my CLAUDE.md since the update. Can you check?"

Or run it yourself from the clone above:

```bash
python3 scripts/upgrade-check claude                              # installed version against the newest
python3 scripts/upgrade-check codex --from 0.175.0 --to 0.176.0   # any two versions
python3 scripts/upgrade-check claude --model claude-opus-5-6      # the same model on both sides
```

It downloads about 350 MB, and the test itself takes about ten seconds. A run needs about 1 GB of disk space and gives it back at the end, also when you interrupt it. Your installed version and settings are not touched.

The exit code is 0 when nothing is wrong, 1 when something was lost or grew by 25% or more, and 2 when the check did not run, so it can go into CI.

## What it checks

| | Claude Code | Codex |
| --- | --- | --- |
| Instructions | personal, project and subfolder CLAUDE.md, files imported with `@`, rules with paths | personal, project and subfolder AGENTS.md, `developer_instructions` |
| Extensions | descriptions of skills and subagents, text added by SessionStart and PostToolUse hooks, `--append-system-prompt` | descriptions of skills |
| Output | how much reaches the model when a command or an MCP tool prints 6K, 24K and 230K characters | same |
| Cost | characters sent at the start, tools listed, whether later requests break the prompt cache | same |

It puts a unique sentence in each of these places in a temporary project, then looks for it in the requests.

## What it can't see

- **Features the vendor switches on from its servers.** There is no account here, so you see what the package does by itself. Your account may differ.
- **The interactive interface, the desktop apps and editor extensions.** Only the non-interactive modes are tested (`claude -p` and `codex exec`).
- **Your own plugins, hooks and MCP servers.** It uses a temporary project and does not read your settings.
- **Whether the model obeys.** It tells you that an instruction arrived, not that it was followed.
- **Changes in wording.** To compare system prompts line by line, see [claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts) or [phistory](https://github.com/WEIFENG2333/phistory).

This is 0.1.1. It ran on 17 versions of Claude Code between 2.1.100 and 2.1.358 and on 17 versions of Codex between 0.105.0 and 0.180.0. Older versions may not run.

## Privacy

The programs under test run in a clean environment without your keys, accounts or settings. Their network proxy points at the stand-in, which refuses all outside connections. A trace of Claude Code 2.1.358 and Codex 0.180.0 showed connections to the local machine only. Only the download itself contacts npm.

There is one exception. Settings that a company or administrator put on the computer, in folders such as `/etc/claude-code` and `/etc/codex` or through the device management of a Mac, cannot be avoided, and they may send the test requests to a company server. The requests hold nothing but test content. You get a warning before the check when there are such settings.

## Development

```bash
cd plugins/upgrade-check
python3 -m unittest discover -s tests -t .
```

[MIT](../../LICENSE)
