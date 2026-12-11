import json
import sys
from pathlib import Path

from petorch.config import app_dirs, hook_token, load_settings
from petorch.hooks import relay

_RELAYED = ("UserPromptSubmit", "Notification", "Stop", "StopFailure", "PermissionRequest",
            "PermissionDenied", "SessionEnd")


def hooks_snippet(port: int, token: str, python_exe: str, script_path: str, approval_timeout_s: int = 600) -> dict:
    # command hooks, not http: with the pet off the relay exits 0 silently instead of Claude Code printing ECONNREFUSED
    def relayed(event: str) -> dict:
        timeout = approval_timeout_s + 20 if event == "PermissionRequest" else 5
        return {"type": "command", "command": f'"{python_exe}" -I -S "{script_path}" {event} {timeout - 2}',
                "timeout": timeout}

    hooks = {"SessionStart": [{"hooks": [
        {"type": "command", "command": f'"{python_exe}" -I -S "{script_path}"'}]}]}
    for e in _RELAYED:
        hooks[e] = [{"hooks": [relayed(e)]}]
    for e in ("PostToolUse", "PostToolUseFailure"):
        hooks[e] = [{"matcher": "Bash", "hooks": [relayed(e)]}]
    return {"hooks": hooks}


def main() -> int:
    d = app_dirs().config_dir
    s = load_settings(d / "config.json")
    print(json.dumps(hooks_snippet(s.port, hook_token(d), sys._base_executable,
                                   str(Path(relay.__file__).resolve()), s.approval_timeout_s), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
