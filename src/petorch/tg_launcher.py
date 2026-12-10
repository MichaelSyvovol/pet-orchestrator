import subprocess
from pathlib import Path

from petorch.orchestrator import INSTRUCTIONS, ORCH_FLAGS, scripts_env
from petorch.sessions import Session

TG_NAME = "orchestrator-tg"
CHANNEL = "plugin:telegram@claude-plugins-official"
TG_REPLY_TOOL = "mcp__plugin_telegram_telegram__reply"
TAKEOVER_WARNING = "Starting Telegram chat takes the bot away from any other Claude session that polls it now. Start it?"


def claude_argv(model: str, instructions: Path) -> list[str]:
    return ["claude", "--channels", CHANNEL, "-n", TG_NAME, "--model", model,
            "--append-system-prompt-file", str(instructions), *ORCH_FLAGS, "--allowedTools", TG_REPLY_TOOL]


def launch_argv(model: str, instructions: Path, wt: str | None) -> list[str]:
    if wt:
        return [wt, "-w", "new", "--minimized", "new-tab", "--title", TG_NAME, *claude_argv(model, instructions)]
    return ["cmd", "/c", "start", TG_NAME, "/min", *claude_argv(model, instructions)]


def launch(model: str, instructions: Path = INSTRUCTIONS, token: str | None = None, popen=subprocess.Popen) -> bool:
    env = scripts_env()
    env.pop("PETORCH_TOKEN", None)
    if token:
        env["PETORCH_TOKEN"] = token
    try:
        popen(launch_argv(model, instructions, None), env=env, cwd=r"D:\work")
    except OSError:
        return False
    return True


def is_running(sessions: list[Session]) -> bool:
    return any(s.name == TG_NAME and s.status != "done" for s in sessions)
