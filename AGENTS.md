# Repository Guidelines

Windows PySide6 desktop pet that shows and steers local Claude Code sessions. Private repo.

## Setup, run, test

- Setup: `py -3.14 -m venv .venv`, then `.venv\Scripts\python -m pip install -e .[dev]`.
- Run: `.venv\Scripts\pet-orchestrator`. CLI: `.venv\Scripts\petctl status | pending | decide <request_id> accept|skip`.
- Test: `.venv\Scripts\python -m pytest`. Tests never use the real port 47823 or the real `%APPDATA%`.
- Hook snippet: `.venv\Scripts\python -m petorch.hook_settings` prints the JSON for the `hooks` block of `~/.claude/settings.json`. Regenerate it whenever the repo or the Python interpreter moves (it embeds absolute paths). Do not edit `~/.claude/settings.json` from code or agents; the owner merges each event's entry into the existing `hooks` arrays there.
- Files: settings `%APPDATA%\pet-orchestrator\config.json`, hook token `%APPDATA%\pet-orchestrator\hook-token`, history `%LOCALAPPDATA%\pet-orchestrator`.

## Rules

- Never commit or push to `main`; branch, push, open a PR. The owner merges. Conventional Commit titles.
- No Kumamon art is committed; sprite sheets are referenced by path in `config.json`.
- `docs/specs/`, `docs/plans/` and other design docs stay local-only (gitignored); never commit or attach them to PRs.
- Never allow by default: an unanswered or failed approval ends in the skip/503 path, never in an allow.
- Messaging tokens (`messaging_socket`, `messaging_token`) live in memory only: never written to disk, history or logs.
- Agent-facing docs are in English.
