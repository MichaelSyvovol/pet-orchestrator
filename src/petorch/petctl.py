import json
import sys
import urllib.error
import urllib.request

from petorch.config import app_dirs, load_settings

NOT_RUNNING = "pet is not running"


def _call(base: str, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{base}{path}", data=data, method="GET" if data is None else "POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    if not (args == ["status"] or args == ["pending"] or (len(args) == 3 and args[0] == "decide"
                                                          and args[2] in ("accept", "skip"))):
        print("usage: petctl status | pending | decide <request_id> accept|skip")
        return 2
    d = app_dirs().config_dir
    try:
        token = (d / "hook-token").read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if not token:
        print(NOT_RUNNING)
        return 1
    base = f"http://127.0.0.1:{load_settings(d / 'config.json').port}/api/{token}"
    try:
        if args[0] == "decide":
            ok = _call(base, "/decide", {"request_id": args[1], "decision": args[2], "by": "pet"}).get("ok")
            print("decided" if ok else "not decided (unknown, expired or already answered)")
            return 0 if ok else 1
        rows = _call(base, "/sessions" if args[0] == "status" else "/pending")
    except (urllib.error.URLError, OSError, ValueError):
        print(NOT_RUNNING)
        return 1
    for r in rows:
        if args[0] == "status":
            print(f"{r['session_id']}  {r['status']:<17} {r['name'] or '-'}  {r['cwd']}")
        else:
            print(f"{r['request_id']}  {r['session_id']}  {r['tool_name']}: {r['action_text']}")
    if not rows:
        print("no sessions" if args[0] == "status" else "nothing pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
