# Pet Orchestrator

![Pet Orchestrator banner](assets/github-social-preview.jpg)

A desktop pet that shows and steers local Claude Code sessions.

<p>
  <img src="pets/cat/preview.png" alt="Whisk, the cat pet" height="160">
  <img src="pets/knight/preview.png" alt="Sir Bit, the knight pet" height="160">
  <img src="pets/drone/preview.png" alt="Rotor, the drone pet" height="160">
  <img src="pets/robot/preview.png" alt="Rivet, the robot pet" height="160">
  <img src="pets/pineapple/preview.png" alt="Pip, the pineapple pet" height="160">
  <img src="pets/runa/preview.png" alt="Runa, the raven pet" height="160">
  <img src="pets/skadi/preview.png" alt="Skadi, the elven warrior pet" height="160">
</p>

- See every local Claude Code session at a glance: the pet's pose shows whether work is running, waiting on you or done.
- Answer permission prompts from a speech bubble, the Inbox or Telegram, with a one-time code so no model can approve on its own.
- Start background workers from the orchestrator chat, with a worker cap and a daily cost warning.
- Stays out of the way: no popups while you type in an editor or terminal, or while you are away.

Windows only (PySide6 and Win32). MIT licensed. Whisk (cat), Rotor (drone), Sir Bit (knight), Rivet (robot) and Pip (pineapple) are original art made with the bundled `skills/make-pet` skill; Runa (raven) and Skadi (elven warrior) are original art made outside it and packaged to the same contract.

## Popups and quiet apps

The pet speaks through a small speech bubble next to it, one item at a time. Approvals and over-cap cards carry `Accept` and `Skip` (guarded for 400 ms against mis-clicks) and stay 15 s; other items stay 5 s and open the session when clicked. When a command or over-cap task is too long to show whole in the bubble, `Accept` gives way to `Review`, which opens the Inbox, where the card shows the full text. Hovering pauses the timer. A closed or timed-out popup stays in the Inbox and the badge until it is resolved or dismissed. Errors stay until you close them.

The pet does not pop while a quiet app has the foreground, so it never covers your typing, or while you have been away from the keyboard and mouse for 60 s or more. The sprite and the badge keep updating; when you come back or leave the quiet app, the newest item that needs you pops once, and an approval that was on screen pops again. Settings in `config.json`:

- `quiet_apps`: exe names, case-insensitive. Defaults: `Code.exe`, `Code - Insiders.exe`, `WindowsTerminal.exe`, `OpenConsole.exe`, `conhost.exe`, `cmd.exe`, `powershell.exe`, `pwsh.exe`, `ConEmu.exe`, `ConEmu64.exe`, `Cmder.exe`, `wezterm-gui.exe`, `alacritty.exe`.
- `blocked_quiet_hours` (`2`): a session blocked for longer than this leaves "Needs you" and never pops; it stays in Sessions. The time counts from when the pet first saw the session blocked, and survives a pet restart.
- `pet` (unset): the id of a bundled pet (`cat`, `drone`, `knight`, `pineapple`, `robot`, `runa`, `skadi`). When set, it wins over the path keys below.

The Inbox window (click the pet) has two views, Inbox and Sessions. Inbox groups cards into "Needs you" and "Updates"; an `✕` dismisses a card until it changes. Sessions lists every session with its status; background sessions have a two-press `Stop`.

## Pets

Bundled pets live in `pets/<id>/` (`robot`, the default, `cat`, `pineapple`, `drone`, `knight`, `runa` and `skadi`). Each folder holds `pet_request.json`, `extra_request.json`, `spritesheet-extended.png`, `spritesheet-extra.png` and a `preview.png`. The tray menu **Pet** lists the bundled pets by name, **Whisk** (cat), **Rotor** (drone), **Sir Bit** (knight), **Pip** (pineapple), **Rivet** (robot), **Runa** (raven) and **Skadi** (elven warrior); a choice is saved as the `pet` key in `config.json`. A pet that is not bundled is set by path in `config.json` (`pet_meta`, `pet_sheet`, and optionally `extra_meta`, `extra_sheet`); the menu then also shows **Custom (from config)**, which switches back to it. The tray menu **Size** sets the pet's size from 100% to 200% in 25% steps, saved as `scale` in `config.json` (100% is `0.5`; 200% is `1.0`, the atlas at its native 192 px, the sharpest it gets).

To make a new pet, use the `skills/make-pet` skill (Claude Code or Codex). It writes the brief, has Codex generate the sprite rows, then cuts, assembles and validates the atlases with PySide6 only, and packages them as `pets/<id>/`. Check any atlas with `.venv\Scripts\python skills\make-pet\scripts\validate.py pet_request.json spritesheet-extended.png`. `tools\render_ui.py OUTDIR` renders the popup and Inbox cases to PNGs for a visual check.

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

The hotkey (default `Alt+Win+C`) opens the orchestrator chat.

`hook_settings` prints one entry per hook event. Merge each event's entry into the existing `hooks` arrays in `~/.claude/settings.json`; do not replace hooks that are already there.

The printed block embeds the hook token, the port and absolute paths to the venv interpreter and this repo. Re-run `hook_settings` and merge again after moving the repo or recreating the venv, or after changing `port` or `approval_timeout_s`.

Every hook is a command hook that runs `src/petorch/hooks/relay.py`, which forwards the event to the pet. With the pet off, the relay exits silently and permission prompts fall back to Claude Code's own prompt. Settings merged before this change hold `"type": "http"` entries that print "hook failed: ECONNREFUSED" while the pet is off; replace them with the new block.

Sprite paths, port, hotkey, timings and the sleep window are in `%APPDATA%\pet-orchestrator\config.json`. Orchestrator settings there (default in brackets):

- `orchestrator_model` (`fable`), `fallback_model` (`opus`): the chat's model and its fallback.
- `worker_cap` (`20`): running workers before a dispatch needs your OK.
- `daily_cost_warn_usd` (unset): when set, one info popup per day and an Inbox update once today's estimated cost passes it.
- `telegram_alerts` (`true`): send alerts to Telegram through the Telegram plugin's bot.
- `telegram_inbound` (`false`): start the `orchestrator-tg` session with the pet.

The `orchestrator-tg` session is off by default. It takes over the bot's polling from any other Claude session that polls it, so the tray's "Start Telegram chat" asks before it starts.

Each Telegram alert that can be answered carries a one-time code (`ok #<id> <code>`, `skip #<id> <code>`, `cancel #<id> <code>`). A decision or cancel from Telegram needs that code (`petctl decide|cancel … --code`), and three wrong codes lock that id for Telegram. The code exists only in the alert text, so a model cannot approve anything without your reply.

The chat and `orchestrator-tg` run in their own empty folder, `D:\work\.pet-orchestrator`, with Bash limited to `petctl`. Workers get an empty `PETORCH_TOKEN`, so their `petctl` cannot act as the owner.
