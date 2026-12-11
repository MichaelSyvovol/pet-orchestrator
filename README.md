# Pet Orchestrator

A desktop pet that shows and steers local Claude Code sessions. Private.

## Run

```
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m petorch.hook_settings   # print the hooks block for ~/.claude/settings.json
.venv\Scripts\pet-orchestrator                  # start the pet (no console window)
.venv\Scripts\petctl status                     # paused state, worker count and sessions
```

`petctl` commands:

- `status`, `pending`, `decide <id> accept|skip`: sessions, held approvals, answer an approval or an over-cap card.
- `dispatch --task T --model haiku|sonnet|opus|fable --cwd D:\work\<folder> --reason R [--mode auto] [--name N]`: start a background worker. Folders outside `D:\work`, anything under `C:\work` and bypass permission modes are refused.
- `cancel <id>`: stop a just-dispatched worker within 10 s.
- `message <session_id> <text>`: queue a message for an idle background session.
- `final <session_id>`: print a session's last assistant message.
- `pause`, `resume`: stop or restart dispatch and message delivery (also from the tray and the paw menu).

The hotkey (default `Alt+Win+C`) opens the orchestrator chat. On first launch the pet asks for a daily cost warning; the chat stays off until one is set.

`hook_settings` prints one entry per hook event. Merge each event's entry into the existing `hooks` arrays in `~/.claude/settings.json`; do not replace hooks that are already there.

The printed block embeds the hook token, the port and absolute paths to the venv interpreter and this repo. Re-run `hook_settings` and merge again after moving the repo or recreating the venv, or after changing `port` or `approval_timeout_s`.

Every hook is a command hook that runs `src/petorch/hooks/relay.py`, which forwards the event to the pet. With the pet off, the relay exits silently and permission prompts fall back to Claude Code's own prompt. Settings merged before this change hold `"type": "http"` entries that print "hook failed: ECONNREFUSED" while the pet is off; replace them with the new block.

Sprite paths, port, hotkey, timings and the sleep window are in `%APPDATA%\pet-orchestrator\config.json`. Orchestrator settings there (default in brackets):

- `orchestrator_model` (`fable`), `fallback_model` (`opus`): the chat's model and its fallback.
- `worker_cap` (`20`): running workers before a dispatch needs your OK.
- `daily_cost_warn_usd` (unset; asked on first launch): warn when today's estimated cost passes it.
- `telegram_alerts` (`true`): send alerts to Telegram through the Telegram plugin's bot.
- `telegram_inbound` (`false`): start the `orchestrator-tg` session with the pet.

The `orchestrator-tg` session is off by default. It takes over the bot's polling from any other Claude session that polls it, so the tray's "Start Telegram chat" asks before it starts.

Each Telegram alert that can be answered carries a one-time code (`ok #<id> <code>`, `skip #<id> <code>`, `cancel #<id> <code>`). A decision or cancel from Telegram needs that code (`petctl decide|cancel … --code`), and three wrong codes lock that id for Telegram. The code exists only in the alert text, so a model cannot approve anything without your reply.

The chat and `orchestrator-tg` run in their own empty folder, `D:\work\.pet-orchestrator`, with Bash limited to `petctl`. Workers get an empty `PETORCH_TOKEN`, so their `petctl` cannot act as the owner.
