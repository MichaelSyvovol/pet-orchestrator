# Pet Orchestrator

A desktop pet that shows and steers local Claude Code sessions. Private.

## Run

```
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m petorch.hook_settings   # print the hooks block for ~/.claude/settings.json
.venv\Scripts\pet-orchestrator                  # start the pet (no console window)
.venv\Scripts\petctl status                     # list sessions (also: pending, decide <id> accept|skip)
```

`hook_settings` prints one entry per hook event. Merge each event's entry into the existing `hooks` arrays in `~/.claude/settings.json`; do not replace hooks that are already there.

The printed block embeds the hook token, the port and absolute paths to the venv interpreter and this repo. Re-run `hook_settings` and merge again after moving the repo or recreating the venv, or after changing `port` or `approval_timeout_s`.

With the pet off, Claude Code prints a one-line "SessionEnd hook … failed: ECONNREFUSED" and continues; permission prompts fall back to Claude Code's own prompt.

Sprite paths, port, hotkey, timings and the sleep window are in `%APPDATA%\pet-orchestrator\config.json`.
