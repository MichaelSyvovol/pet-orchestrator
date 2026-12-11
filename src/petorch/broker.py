import hmac
import json
import logging
import secrets
import sys
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import PureWindowsPath
from typing import Callable

from petorch.alerts import Alerts
from petorch.approvals import ApprovalQueue, hook_response
from petorch.dispatch import BLOCKED, BLOCKED_ROOT, DEVICE, Dispatcher, DispatchRequest, string_refusal
from petorch.history import History
from petorch.msgqueue import MessageQueue, valid_pipe
from petorch.sessions import HookEvent, SessionTable
from petorch.transcript import allowed_transcript, last_assistant_text

log = logging.getLogger(__name__)
MAX_BODY = 1024 * 1024
_ANSWERED_ELSEWHERE = {"Stop", "StopFailure", "SessionEnd", "UserPromptSubmit"}
API_GET = frozenset({"sessions", "pending", "info"})
API_POST = frozenset({"decide", "cancel", "dispatch", "message", "pause", "final"})
OWNER_BY = ("pet", "cli")
NOT_AVAILABLE = {"ok": False, "message": "not available"}
NO_DECIDE = {"ok": False, "message": "the orchestrator cannot decide"}
NO_RESUME = {"ok": False, "message": "only the owner can resume"}
NO_TRANSCRIPT = "no transcript known for that session"
NO_FINAL = "no final message yet"


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Broker:
    def __init__(self, token: str, table: SessionTable, approvals: ApprovalQueue, history: History,
                 port: int = 47823, approval_timeout_s: int = 600,
                 on_change: Callable[[], None] | None = None, *, dispatcher: Dispatcher | None = None,
                 messages: MessageQueue | None = None, alerts: Alerts | None = None) -> None:
        if not token:
            raise ValueError("broker token must not be empty")
        self._token, self.table, self.approvals, self.history = token, table, approvals, history
        self.port, self._timeout_s, self._on_change = port, approval_timeout_s, on_change
        self.dispatcher, self.messages, self.alerts = dispatcher, messages, alerts
        self.orchestrator_token = secrets.token_urlsafe(24)
        self.telegram_token = secrets.token_urlsafe(24)
        self.paused = False
        self.transcripts: dict[str, str] = {}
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

    def set_paused(self, paused: bool, by: str = "pet") -> None:
        self.paused = paused
        self.history.append("pause", paused=paused, by=by)
        self.changed()

    def _role(self, token: str) -> str | None:
        got = token.encode("utf-8")
        for role, secret in (("owner", self._token), ("orchestrator", self.orchestrator_token),
                             ("telegram", self.telegram_token)):
            if hmac.compare_digest(got, secret.encode("utf-8")):
                return role
        return None

    def _name(self, sid: str, cwd: str) -> str:
        row = self.table.get(sid)
        return (row.name if row else "") or PureWindowsPath((row.cwd if row else "") or cwd).name or sid

    def _api_get(self, name: str):
        if name == "sessions":
            model = self.dispatcher.model_of if self.dispatcher else lambda sid: None
            return [asdict(s) | {"model": model(s.session_id)} for s in self.table.sessions()]
        if name == "pending":
            return [asdict(a) for a in self.approvals.pending()]
        if self.dispatcher is None:
            return NOT_AVAILABLE
        return {"paused": self.paused, "workers": self.dispatcher.running(), "cap": self.dispatcher.cap()}

    def _decide(self, rid: str, decision, by: str, code) -> bool:
        if decision not in ("accept", "skip"):
            return False
        a = next((a for a in self.approvals.pending() if a.request_id == rid), None)
        if a is None:
            return self.dispatcher is not None and self.dispatcher.decide_overcap(rid, decision, by, code)
        if by == "telegram" and (self.alerts is None
                                 or not self.alerts.confirm(rid, {"approval"}, code, since=a.created_at)):
            return False
        return self.approvals.decide(rid, decision, by)

    def _off_limits(self, sid) -> str | None:
        row = self.table.get(sid) if isinstance(sid, str) else None
        msg = string_refusal(row.cwd, BLOCKED_ROOT) if row else None
        return msg if msg in (BLOCKED, DEVICE) else None

    def _final(self, sid) -> dict:
        if msg := self._off_limits(sid):
            return {"text": None, "message": msg}
        path = self.transcripts.get(sid) if isinstance(sid, str) else None
        real = allowed_transcript(path) if path else None
        if real is None:
            return {"text": None, "message": NO_TRANSCRIPT}
        text = last_assistant_text(real)
        return {"text": text, "message": "" if text is not None else NO_FINAL}

    def _api_post(self, name: str, role: str, body: dict) -> tuple[int, dict]:
        by = role if role != "owner" else (body.get("by") if body.get("by") in OWNER_BY else None)
        if name in ("decide", "cancel"):
            if role == "orchestrator":
                return 200, NO_DECIDE
            if by is None:
                return 200, {"ok": False}
            if name == "decide":
                return 200, {"ok": self._decide(str(body.get("request_id", "")).lstrip("#"), body.get("decision"), by,
                                                body.get("code"))}
            if self.dispatcher is None:
                return 200, NOT_AVAILABLE
            return 200, {"ok": self.dispatcher.cancel(str(body.get("id", "")).lstrip("#"), by, body.get("code"))}
        if name == "pause":
            paused = body.get("paused")
            if not isinstance(paused, bool):
                return 400, {}
            if by is None:
                return 200, {"ok": False}
            if not paused and role != "owner":
                return 200, NO_RESUME
            self.set_paused(paused, by)
            return 200, {"ok": True, "paused": paused}
        if name == "final":
            return 200, self._final(body.get("session_id"))
        if name == "dispatch":
            fields = [body.get(k) for k in ("task", "model", "cwd", "reason")] + [body.get("mode", "auto"),
                                                                                  body.get("name", "")]
            if not all(isinstance(f, str) for f in fields):
                return 400, {}
            if self.dispatcher is None:
                return 200, NOT_AVAILABLE
            r = self.dispatcher.dispatch(DispatchRequest(*fields))
            return 200, {"ok": r.status != "refused", "status": r.status, "message": r.message, "id": r.id}
        sid, text = body.get("session_id"), body.get("text")
        if not (isinstance(sid, str) and isinstance(text, str)):
            return 400, {}
        if by is None:
            return 200, {"ok": False}
        if self.messages is None:
            return 200, NOT_AVAILABLE
        if self.table.get(sid) is None:
            return 200, {"ok": False, "message": "unknown session"}
        if msg := self._off_limits(sid):
            return 200, {"ok": False, "message": msg}
        try:
            mid = self.messages.enqueue(sid, text, by)
        except ValueError:
            return 200, {"ok": False, "message": "message must be 1-8000 characters"}
        return 200, {"ok": True, "id": mid}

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
                    role = broker._role(token)
                    if role is None or (kind == "h" and role != "owner"):
                        broker.forbidden += role is None
                        self.close_connection = True
                        return self._reply(403, {})
                    if kind == "h":
                        broker.forbidden = 0
                    if method == "GET":
                        if kind == "api" and name in API_GET:
                            return self._reply(200, broker._api_get(name))
                        self.close_connection = True
                        return self._reply(404, {})
                    if kind == "api" and name not in API_POST:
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
                        return self._reply(*broker._api_post(name, role, body))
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
                if isinstance(body.get("transcript_path"), str):
                    broker.transcripts[sid] = body["transcript_path"]
                if event == "SessionStart":
                    sock, tok = body.pop("messaging_socket", None), body.pop("messaging_token", None)
                    if isinstance(sock, str) and isinstance(tok, str) and valid_pipe(sock):
                        broker.messaging[sid] = (sock, tok)
                if event == "PermissionRequest" and broker._stopping.is_set():
                    return self._reply(503)
                cwd, tool = str(body.get("cwd", "")), body.get("tool_name")
                ev = HookEvent(event, sid, cwd, body, time.time())
                broker.table.apply_hook(ev)
                if event == "UserPromptSubmit" and broker.messages is not None:
                    broker.messages.mark_busy(sid)
                if event == "StopFailure" and broker.alerts is not None:
                    row = broker.table.get(sid)
                    broker.alerts.send_async("failure", f"{broker._name(sid, cwd)} failed: "
                                                        f"{(row.last_line if row else '') or 'stopped with an error'}")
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
                if broker.alerts is not None:
                    broker.alerts.send_async("approval", f"{broker._name(sid, cwd)} wants to run: {a.action_text}",
                                             a.request_id)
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
