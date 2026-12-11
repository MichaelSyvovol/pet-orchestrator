import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

from petorch.config import app_dirs, load_settings

NOT_RUNNING = "pet is not running"
LAUNCH_TIMEOUT_S = 90
BY = ("pet", "cli", "telegram")
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _call(base: str, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{base}{path}", data=data, method="GET" if data is None else "POST")
    with _OPENER.open(req, timeout=5 if data is None else LAUNCH_TIMEOUT_S) as r:
        return json.loads(r.read())


def _age(seconds: float) -> str:
    s = max(0, int(seconds))
    return "<1m" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="petctl")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("pending")
    decide = sub.add_parser("decide")
    decide.add_argument("id")
    decide.add_argument("decision", choices=("accept", "skip"))
    decide.add_argument("--by", default="cli", choices=BY)
    decide.add_argument("--code")
    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")
    cancel.add_argument("--by", default="cli", choices=BY)
    cancel.add_argument("--code")
    dispatch = sub.add_parser("dispatch")
    for field in ("task", "model", "cwd", "reason"):
        dispatch.add_argument(f"--{field}", required=True)
    dispatch.add_argument("--mode", default="auto")
    dispatch.add_argument("--name", default="")
    message = sub.add_parser("message")
    message.add_argument("session_id")
    message.add_argument("text")
    sub.add_parser("final").add_argument("session_id")
    for name in ("pause", "resume"):
        sub.add_parser(name).add_argument("--by", default="cli", choices=BY)
    return p


def _say(ok, yes: str, no: str) -> int:
    print(yes if ok else no)
    return 0 if ok else 1


def _run(a: argparse.Namespace, base: str) -> int:
    if a.cmd == "decide":
        r = _call(base, "/decide", {"request_id": a.id, "decision": a.decision, "by": a.by, "code": a.code})
        return _say(r.get("ok"), "decided", r.get("message") or "not decided (unknown, expired or already answered)")
    if a.cmd == "cancel":
        r = _call(base, "/cancel", {"id": a.id, "by": a.by, "code": a.code})
        return _say(r.get("ok"), "cancelled", r.get("message") or "not cancelled (unknown, too late or not alerted)")
    if a.cmd in ("pause", "resume"):
        done = "paused" if a.cmd == "pause" else "resumed"
        r = _call(base, "/pause", {"paused": a.cmd == "pause", "by": a.by})
        return _say(r.get("ok"), done, r.get("message") or f"not {done}")
    if a.cmd == "dispatch":
        r = _call(base, "/dispatch", {"task": a.task, "model": a.model, "cwd": a.cwd, "reason": a.reason,
                                      "mode": a.mode, "name": a.name})
        return _say(r.get("ok"), r.get("message", ""), r.get("message", ""))
    if a.cmd == "message":
        r = _call(base, "/message", {"session_id": a.session_id, "text": a.text, "by": "cli"})
        return _say(r.get("ok"), f"queued {r.get('id')}", r.get("message") or "not queued")
    if a.cmd == "final":
        r = _call(base, "/final", {"session_id": a.session_id})
        return _say(r.get("text") is not None, r.get("text"), r.get("message") or "")
    if a.cmd == "pending":
        rows = _call(base, "/pending")
        for r in rows:
            print(f"{r['request_id']}  {r['session_id']}  {r['tool_name']}: {r['action_text']}")
        if not rows:
            print("nothing pending")
        return 0
    info, rows = _call(base, "/info"), _call(base, "/sessions")
    print(f"paused: {'yes' if info.get('paused') else 'no'}  workers: {info.get('workers', '-')}/{info.get('cap', '-')}")
    now = time.time()
    for r in rows:
        print(f"{r['session_id']}  {r['status']:<16} {r['kind']:<11} {r.get('model') or '-':<7} "
              f"{_age(now - r['last_event_at']):>4}  {r['name'] or '-'}  {r['cwd']}")
    if not rows:
        print("no sessions")
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    d = app_dirs().config_dir
    token = os.environ.get("PETORCH_TOKEN", "").strip()
    if "PETORCH_TOKEN" not in os.environ:
        try:
            token = (d / "hook-token").read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
    if not token:
        print(NOT_RUNNING)
        return 1
    base = f"http://127.0.0.1:{load_settings(d / 'config.json').port}/api/{token}"
    try:
        return _run(args, base)
    except (urllib.error.URLError, OSError, ValueError):
        print(NOT_RUNNING)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
