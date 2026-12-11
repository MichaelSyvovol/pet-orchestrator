import http.client
import json
import os
import sys


def main(stdin=None, env=os.environ, port=None, config_dir=None, event="SessionStart", read_s=0.03,
         stdout=None) -> int:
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
        if event == "SessionStart":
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
            port = port if type(port) is int else 47823
        # short connect so a stopped pet costs nothing; the read waits as long as the broker may answer
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.03)
        conn.connect()
        conn.sock.settimeout(read_s)
        conn.request("POST", f"/h/{token}/{event}", json.dumps(body).encode("utf-8"),
                     {"Content-Type": "application/json"})
        resp = conn.getresponse()
        out = resp.read()
        conn.close()
        if resp.status == 200 and json.loads(out or b"{}"):
            (stdout or sys.stdout).write(out.decode("utf-8"))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    sys.exit(main(event=args[0] if args else "SessionStart", read_s=float(args[1]) if len(args) > 1 else 0.03))
