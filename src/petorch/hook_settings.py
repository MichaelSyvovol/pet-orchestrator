import json
import sys

from petorch.config import app_dirs, hook_token, load_settings

_HTTP = ("UserPromptSubmit", "Notification", "Stop", "StopFailure", "PermissionRequest",
         "PermissionDenied", "SessionEnd")


def hooks_snippet(port: int, token: str, python_exe: str) -> dict:
    def http(event: str) -> dict:
        timeout = 620 if event == "PermissionRequest" else 5  # broker auto-skips at 600 s
        return {"type": "http", "url": f"http://127.0.0.1:{port}/h/{token}/{event}", "timeout": timeout}

    hooks = {"SessionStart": [{"hooks": [
        {"type": "command", "command": f'"{python_exe}" -m petorch.hooks.session_start'}]}]}
    for e in _HTTP:
        hooks[e] = [{"hooks": [http(e)]}]
    for e in ("PostToolUse", "PostToolUseFailure"):
        hooks[e] = [{"matcher": "Bash", "hooks": [http(e)]}]
    return {"hooks": hooks}


def main() -> int:
    d = app_dirs().config_dir
    port = load_settings(d / "settings.json").port
    print(json.dumps(hooks_snippet(port, hook_token(d), sys.executable), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
