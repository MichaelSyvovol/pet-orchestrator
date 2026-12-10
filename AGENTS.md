# Repository Guidelines

Windows PySide6 desktop pet that shows and steers local Claude Code sessions. Private repo.

## Setup, run, test

- Setup: `py -3.14 -m venv .venv`, then `.venv\Scripts\python -m pip install -e .[dev]`.
- Run: `.venv\Scripts\pet-orchestrator`. CLI: `.venv\Scripts\petctl status | pending | decide <id> accept|skip | cancel <id> | dispatch --task --model --cwd --reason [--mode] [--name] | message <session_id> <text> | final <session_id> | pause | resume`.
- Test: `.venv\Scripts\python -m pytest`. Tests never use the real port 47823, the real `%APPDATA%`, the network or a real `claude`. The `pet_app` fixture in `tests/conftest.py` patches these `petorch.app` injection points: `telegram_sender`, `run_launch`, `run_stop`, `git_toplevel`, `chat_runner`, `tg_launch` and `ask_threshold`. New app code that shells out or touches the network goes through one of them.
- Hook snippet: `.venv\Scripts\python -m petorch.hook_settings` prints the JSON for the `hooks` block of `~/.claude/settings.json`. Regenerate it whenever the repo or the Python interpreter moves (it embeds absolute paths). Do not edit `~/.claude/settings.json` from code or agents; the owner merges each event's entry into the existing `hooks` arrays there.
- Files: settings `%APPDATA%\pet-orchestrator\config.json`, hook token `%APPDATA%\pet-orchestrator\hook-token`, orchestrator chat state `%APPDATA%\pet-orchestrator\orchestrator.json`, history `%LOCALAPPDATA%\pet-orchestrator`.
- Plan 2 settings in `config.json` (defaults): `orchestrator_model` (`fable`), `fallback_model` (`opus`), `worker_cap` (`20`), `daily_cost_warn_usd` (unset, asked on first launch), `telegram_alerts` (`true`), `telegram_inbound` (`false`).
- `orchestrator-tg` is off by default and takes over the Telegram bot's polling from any other session; it starts only after the owner confirms in the tray, or with the pet when `telegram_inbound` is `true`.

## Rules

- Never commit or push to `main`; branch, push, open a PR. The owner merges. Conventional Commit titles.
- No Kumamon art is committed; sprite sheets are referenced by path in `config.json`.
- `docs/specs/`, `docs/plans/` and other design docs stay local-only (gitignored); never commit or attach them to PRs.
- Never allow by default: an unanswered or failed approval ends in the skip/503 path, never in an allow.
- Messaging tokens (`messaging_socket`, `messaging_token`) live in memory only: never written to disk, history or logs.
- The broker's orchestrator and Telegram role tokens are generated at start, kept in memory and passed only as arguments to the chat session and the `orchestrator-tg` launcher, which put them in that child's `PETORCH_TOKEN`. Never put them in `os.environ`, logs, history or the UI. The orchestrator role can never decide approvals or over-cap cards; only the owner can resume from Pause.
- Agent-facing docs are in English.
