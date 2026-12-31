# Repository Guidelines

Windows PySide6 desktop pet that shows and steers local Claude Code sessions.

## Setup, run, test

- Setup: `py -3.14 -m venv .venv`, then `.venv\Scripts\python -m pip install -e .[dev]`.
- Run: `.venv\Scripts\pet-orchestrator`, or `.venv\Scripts\pythonw -m petorch` (no console). CLI: `.venv\Scripts\petctl status | pending | decide <id> accept|skip | cancel <id> | dispatch --task --model --cwd --reason [--mode] [--name] | message <session_id> <text> | final <session_id> | pause | resume`.
- Test: `.venv\Scripts\python -m pytest`. Tests never use the real port 47823, the real `%APPDATA%`, the network or a real `claude`. The `pet_app` fixture in `tests/conftest.py` patches these `petorch.app` injection points: `telegram_sender`, `run_launch`, `run_stop`, `git_toplevel`, `chat_runner`, `tg_launch`, `foreground_exe` and `idle_seconds` (the popup gate's quiet-app and idle checks). New app code that shells out or touches the network goes through one of them.
- Hook snippet: `.venv\Scripts\python -m petorch.hook_settings` prints the JSON for the `hooks` block of `~/.claude/settings.json`. Regenerate it whenever the repo or the Python interpreter moves (it embeds absolute paths). Do not edit `~/.claude/settings.json` from code or agents; the owner merges each event's entry into the existing `hooks` arrays there.
- Files: settings `%APPDATA%\pet-orchestrator\config.json`, hook token `%APPDATA%\pet-orchestrator\hook-token`, orchestrator chat state `%APPDATA%\pet-orchestrator\orchestrator.json`, history `%LOCALAPPDATA%\pet-orchestrator`, first-blocked times per session `%LOCALAPPDATA%\pet-orchestrator\blocked.json`.
- Plan 2 settings in `config.json` (defaults): `orchestrator_model` (`fable`), `fallback_model` (`opus`), `worker_cap` (`20`), `daily_cost_warn_usd` (unset by default; no prompt, no gate), `telegram_alerts` (`true`), `telegram_inbound` (`false`).
- Plan 3 settings in `config.json`: `extra_meta` / `extra_sheet` (optional extra atlas with the extra animation rows; contract in `tests/fixtures/extra_request.json` and `skills/make-pet/SKILL.md`) and `test_patterns` (regexes for the test commands whose fixed run makes the pet celebrate).
- Notification settings in `config.json`: `quiet_apps` (exe names; while one is in the foreground the pet does not pop, defaults are editors and terminals) and `blocked_quiet_hours` (`2`; a blocked session older than this, counted from when it was first seen blocked, leaves "Needs you" and never pops). The pet also does not pop while the owner has been idle for 60 s or more (`IDLE_GATE_S` in `petorch.app`).
- Pet choice in `config.json`: `pet` (a bundled pet id or null). A bundled `pet` overrides `pet_meta`, `pet_sheet`, `extra_meta` and `extra_sheet`; a config that sets `pet_meta` or `pet_sheet` without either extra key gets no extra atlas. The tray saves only `pet`; "Custom (from config)" (shown when both path keys point outside `pets/`) saves `pet: null`.
- Pets: `pets/<id>/` holds the bundled pets (`cat`, `drone`, `knight`, `pineapple`, `robot`, `runa`, `skadi`), each with `pet_request.json`, `extra_request.json`, `spritesheet-extended.png`, `spritesheet-extra.png` and `preview.png`. `petorch.pets` lists and resolves them; the default is `robot`. New pets come from the `skills/make-pet` skill, which validates with `skills/make-pet/scripts/validate.py`. `tests/test_bundled_pets.py` keeps every bundled pet loadable and valid.
- `tools/render_ui.py OUTDIR` renders the popup and Inbox cases offscreen to PNGs (look at them after any UI change).
- The cost meter runs `npx -y ccusage`, so it needs Node.js `npx` on `PATH`; ccusage downloads on first use, and its numbers are list-price estimates, not the bill.
- "Start with Windows" in the tray creates `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\petorch.lnk` and removes it when unchecked.
- `orchestrator-tg` is off by default and takes over the Telegram bot's polling from any other session; it starts only after the owner confirms in the tray, or with the pet when `telegram_inbound` is `true`.

## Rules

- Never commit or push to `main`; branch, push, open a PR. The owner merges. Conventional Commit titles.
- Only original art is committed, under `pets/`. A pet that is not bundled is referenced by path in `config.json` and never enters the repo.
- `docs/specs/`, `docs/plans/` and other design docs stay local-only (gitignored); never commit or attach them to PRs.
- Never allow by default: an unanswered or failed approval ends in the skip/503 path, never in an allow.
- Messaging tokens (`messaging_socket`, `messaging_token`) live in memory only: never written to disk, history or logs.
- The broker's orchestrator and Telegram role tokens are generated at start, kept in memory and passed only as arguments to the chat session and the `orchestrator-tg` launcher, which put them in that child's `PETORCH_TOKEN`. Never put them in `os.environ`, logs, history or the UI. The orchestrator role can never decide approvals or over-cap cards; only the owner can resume from Pause.
- Agent-facing docs are in English.

## Versioning

- PR titles are Conventional Commits (`feat:`, `fix:`, `feat!:`); PRs are squash-merged, so the title becomes the commit release-please reads.
- Never edit version fields, released `CHANGELOG.md` sections or release tags by hand; release-please writes them.
- Releases go through the `release-steward:release` skill; the owner merges the release PR.
- Scheme and reasons: `docs/adr/0001-versioning-scheme.md`.
