# Pet Orchestrator

A desktop pet that shows and steers local Claude Code sessions. Private.

## Run

```
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m petorch.hook_settings   # print the hooks block, paste into ~/.claude/settings.json
.venv\Scripts\pet-orchestrator                  # start the pet
.venv\Scripts\petctl status                     # list sessions (also: pending, decide <id> accept|skip)
```

Sprite paths, port, hotkey and timings are in `%APPDATA%\pet-orchestrator\config.json`.
