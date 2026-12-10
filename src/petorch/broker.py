import hmac
import json
import logging
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from petorch.approvals import ApprovalQueue, hook_response
from petorch.history import History
from petorch.sessions import HookEvent, SessionTable

log = logging.getLogger(__name__)
MAX_BODY = 1024 * 1024
_ANSWERED_ELSEWHERE = {"Stop", "StopFailure", "SessionEnd", "UserPromptSubmit"}


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


class Broker:
    def __init__(self, token: str, table: SessionTable, approvals: ApprovalQueue, history: History,
                 port: int = 47823, approval_timeout_s: int = 600,
                 on_change: Callable[[], None] | None = None) -> None:
        if not token:
            raise ValueError("broker token must not be empty")
        self._token, self.table, self.approvals, self.history = token, table, approvals, history
        self.port, self._timeout_s, self._on_change = port, approval_timeout_s, on_change
        self.messaging: dict[str, tuple[str, str]] = {}
        self.forbidden = 0
        self.on_hook: Callable[[HookEvent], None] | None = None
        self._stopping = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def changed(self) -> None:
        if self._on_change:
            try:
                self._on_change()
            except Exception as e:
                log.warning("broker on_change failed: %s", type(e).__name__)

    def start(self) -> int:
        broker = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 30

            def log_message(self, *a):
                pass

            def _reply(self, status: int, obj=None) -> None:
                body = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if self.close_connection:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def _route(self, method: str) -> None:
                is_permission = False
                try:
                    parts = self.path.split("/")
                    if len(parts) != 4 or parts[1] not in ("h", "api") or parts[3] == "":
                        self.close_connection = True
                        return self._reply(404, {})
                    _, kind, token, name = parts
                    is_permission = kind == "h" and name == "PermissionRequest"
                    if not hmac.compare_digest(token.encode("utf-8"), broker._token.encode("utf-8")):
                        broker.forbidden += 1
                        self.close_connection = True
                        return self._reply(403, {})
                    if kind == "h":
                        broker.forbidden = 0
                    if method == "GET":
                        if kind == "api" and name == "sessions":
                            return self._reply(200, [asdict(s) for s in broker.table.sessions()])
                        if kind == "api" and name == "pending":
                            return self._reply(200, [asdict(a) for a in broker.approvals.pending()])
                        self.close_connection = True
                        return self._reply(404, {})
                    if not (kind == "h" or name == "decide"):
                        self.close_connection = True
                        return self._reply(404, {})
                    try:
                        length = int(self.headers.get("Content-Length", ""))
                    except ValueError:
                        length = -1
                    if not 0 <= length <= MAX_BODY:
                        self.close_connection = True
                        left = min(max(length, 0), 4 * MAX_BODY)
                        while left > 0 and (chunk := self.rfile.read(min(left, 65536))):
                            left -= len(chunk)
                        return self._reply(400, {})
                    try:
                        body = json.loads(self.rfile.read(length).decode("utf-8"))
                    except ValueError:
                        return self._reply(400, {})
                    if not isinstance(body, dict):
                        return self._reply(400, {})
                    if kind == "api":
                        by, decision = body.get("by"), body.get("decision")
                        ok = by in ("pet", "telegram", "cli") and decision in ("accept", "skip") and \
                            broker.approvals.decide(str(body.get("request_id", "")), decision, by)
                        return self._reply(200, {"ok": ok})
                    sid = body.get("session_id")
                    if not isinstance(sid, str) or not sid:
                        return self._reply(400, {})
                    self._hook(name, sid, body)
                except Exception as e:
                    log.warning("broker request failed: %s", type(e).__name__)
                    try:
                        self._reply(503) if is_permission else self._reply(500, {})
                    except Exception as e2:
                        log.warning("broker could not send the error reply: %s", type(e2).__name__)

            def _hook(self, event: str, sid: str, body: dict) -> None:
                if event == "SessionStart":
                    sock, tok = body.pop("messaging_socket", None), body.pop("messaging_token", None)
                    if isinstance(sock, str) and isinstance(tok, str):
                        broker.messaging[sid] = (sock, tok)
                if event == "PermissionRequest" and broker._stopping.is_set():
                    return self._reply(503)
                cwd, tool = str(body.get("cwd", "")), body.get("tool_name")
                ev = HookEvent(event, sid, cwd, body, time.time())
                broker.table.apply_hook(ev)
                if broker.on_hook:
                    try:
                        broker.on_hook(ev)
                    except Exception as e:
                        log.warning("broker on_hook failed: %s", type(e).__name__)
                broker.history.append("hook", event=event, session_id=sid, cwd=cwd, tool_name=tool)
                if event in _ANSWERED_ELSEWHERE:
                    broker.approvals.resolve_session(sid)
                broker.changed()
                if event != "PermissionRequest":
                    return self._reply(200, {})
                tool_input = body.get("tool_input")
                a = broker.approvals.create(sid, str(tool), tool_input if isinstance(tool_input, dict) else {},
                                            broker._timeout_s)
                if broker._stopping.is_set():
                    broker.approvals.cancel_all()
                    return self._reply(503)
                broker.changed()
                a = broker.approvals.wait(a.request_id)
                broker.history.append("permission", request_id=a.request_id, session_id=sid, tool_name=tool,
                                      decision=a.decision, decided_by=a.decided_by)
                resp = hook_response(a)
                if resp is not None:
                    broker.table.resume(sid, time.time())
                    broker.changed()
                self._reply(503) if resp is None else self._reply(200, resp)

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

        self._server = _Server(("127.0.0.1", self.port), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stopping.set()
        self.approvals.cancel_all()
        if self._server:
            self._server.shutdown()
            self._server.server_close()
