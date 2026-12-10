# Stdlib-only and import-light on purpose: this runs on every session start (see test_hook_startup).
import http.client
import json
import os
import sys


def main(stdin=None, env=os.environ, port=None, config_dir=None) -> int:
    try:
        stdin = stdin or sys.stdin
        if hasattr(stdin, "reconfigure"):
            stdin.reconfigure(encoding="utf-8")
        config_dir = config_dir or os.path.join(env["APPDATA"], "pet-orchestrator")
        with open(os.path.join(config_dir, "hook-token"), encoding="utf-8") as f:
            token = f.read().strip()
        if not token:
            return 0
        body = json.loads(stdin.read())
        if not isinstance(body, dict):
            return 0
        for key, var in (("messaging_socket", "CLAUDE_CODE_MESSAGING_SOCKET"),
                         ("messaging_token", "CLAUDE_CODE_MESSAGING_TOKEN")):
            if env.get(var):
                body[key] = env[var]
        if not port:
            try:
                with open(os.path.join(config_dir, "config.json"), encoding="utf-8") as f:
                    port = json.load(f).get("port")
            except (OSError, ValueError, AttributeError):
                pass
            port = port if type(port) is int else 47823  # same default as config.Settings.port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.03)
        conn.request("POST", f"/h/{token}/SessionStart", json.dumps(body).encode("utf-8"),
                     {"Content-Type": "application/json"})
        conn.getresponse().read()
        conn.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
