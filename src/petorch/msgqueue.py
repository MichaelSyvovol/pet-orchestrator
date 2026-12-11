import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from .history import History
from .sessions import Session, SessionTable

log = logging.getLogger(__name__)

_OWNER = "Message from the owner via the pet:"
PREFACES = {"pet": _OWNER, "cli": _OWNER, "orchestrator": "Message from the orchestrator:",
            "telegram": "Message from the owner via Telegram, relayed by the orchestrator:"}
SENDER = "pet-orchestrator"
SETTLE_S = 2.0
SENT_TIMEOUT_S = 300
MAX_TEXT = 8000
_PIPE = re.compile(r"\\\\\.\\pipe\\[A-Za-z0-9._-]{1,200}")


def valid_pipe(path: str) -> bool:
    return re.fullmatch(_PIPE, path) is not None and not path.endswith(".")


def pipe_send(socket: str, token: str, texts: list[str], settle_s: float = 0.2) -> bool:
    if not valid_pipe(socket):
        return False
    lines = [json.dumps({"type": "auth", "token": token})]
    lines += [json.dumps({"type": "user", "from": SENDER,
                          "message": {"role": "user", "content": t}}) for t in texts]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes
        with open(socket, "r+b", buffering=0) as f:
            if f.write(payload) != len(payload):
                return False
            time.sleep(settle_s)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.PeekNamedPipe.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                                               wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID]
            kernel32.PeekNamedPipe.restype = wintypes.BOOL
            return bool(kernel32.PeekNamedPipe(msvcrt.get_osfhandle(f.fileno()), None, 0, None, None, None))
    except (OSError, ImportError, AttributeError):
        return False


@dataclass
class Message:
    id: str
    session_id: str
    text: str
    by: str
    created_at: float
    state: Literal["queued", "sending", "sent", "delivered", "not-delivered", "terminal"] = "queued"
    reason: str = ""
    sent_at: float | None = None


def deliverable(session: Session, *, pending_approval: bool = False, paused: bool = False) -> bool:
    return (session.kind == "background" and session.status == "idle"
            and not pending_approval and not paused)


class MessageQueue:
    def __init__(self, send: Callable[[str, str, list[str]], bool] = pipe_send,
                 history: History | None = None, clock: Callable[[], float] = time.time):
        self._send = send
        self._history = history
        self._clock = clock
        self._lock = threading.RLock()
        self._msgs: dict[str, Message] = {}
        self._inflight: set[str] = set()
        self._busy_early: set[str] = set()

    def _set(self, m: Message, state: str, reason: str = "") -> None:
        m.state, m.reason = state, reason
        if self._history is not None:
            try:
                self._history.append("message", message_id=m.id, session_id=m.session_id,
                                     state=state, by=m.by, reason=reason)
            except OSError as e:
                log.warning("message history write failed: %s", type(e).__name__)

    def _requeue(self, sid: str, msgs: list[Message]) -> None:
        with self._lock:
            self._inflight.discard(sid)
            for m in msgs:
                if m.state == "sending":
                    m.state = "queued"

    def enqueue(self, session_id: str, text: str, by: str) -> str:
        if not text or len(text) > MAX_TEXT:
            raise ValueError("message must be 1..%d characters" % MAX_TEXT)
        if by not in PREFACES:
            raise ValueError("unknown sender")
        with self._lock:
            mid = "m" + secrets.token_hex(3)
            while mid in self._msgs:
                mid = "m" + secrets.token_hex(3)
            m = self._msgs[mid] = Message(mid, session_id, text, by, self._clock())
            self._set(m, "queued")
            return mid

    def pump(self, table: SessionTable, pending_sids: set[str], paused: bool,
             messaging: Mapping[str, tuple[str, str]]) -> int:
        with self._lock:
            now = self._clock()
            for m in self._msgs.values():
                if m.state == "sent" and m.sent_at is not None and now - m.sent_at > SENT_TIMEOUT_S:
                    self._set(m, "not-delivered", "no sign of delivery")
            queued: dict[str, list[Message]] = {}
            for m in self._msgs.values():
                if m.state == "queued":
                    queued.setdefault(m.session_id, []).append(m)
            batches = []
            for sid, msgs in queued.items():
                if sid in self._inflight:
                    continue
                s = table.get(sid)
                if s is None or s.status == "done":
                    for m in msgs:
                        self._set(m, "not-delivered", "session ended")
                    continue
                if s.kind == "interactive":
                    for m in msgs:
                        self._set(m, "terminal", "Answer in terminal")
                    continue
                if (not deliverable(s, pending_approval=sid in pending_sids, paused=paused)
                        or now - s.last_event_at < SETTLE_S):
                    continue
                creds = messaging.get(sid)
                if creds is None:
                    for m in msgs:
                        self._set(m, "not-delivered", "no messaging channel (session started before the pet)")
                    continue
                self._inflight.add(sid)
                for m in msgs:
                    m.state = "sending"
                batches.append((sid, creds, msgs, s.last_event_at))
        written = 0
        done = 0
        try:
            for sid, creds, msgs, stamp in batches:
                done += 1
                again = table.get(sid)
                if again is None or again.status != "idle" or again.last_event_at != stamp:
                    self._requeue(sid, msgs)
                    continue
                try:
                    ok = self._send(creds[0], creds[1], [PREFACES[m.by] + "\n" + m.text for m in msgs])
                except Exception:
                    ok = False
                with self._lock:
                    self._inflight.discard(sid)
                    for m in msgs:
                        if ok:
                            m.sent_at = now
                            self._set(m, "sent")
                            if m.id in self._busy_early:
                                self._set(m, "delivered")
                        else:
                            self._set(m, "not-delivered", "session refused the message or is gone")
                        self._busy_early.discard(m.id)
                if ok:
                    written += len(msgs)
        finally:
            for sid, creds, msgs, stamp in batches[done:]:
                self._requeue(sid, msgs)
        return written

    def mark_busy(self, session_id: str) -> None:
        with self._lock:
            for m in self._msgs.values():
                if m.session_id == session_id and m.state == "sent":
                    self._set(m, "delivered")
                elif m.session_id == session_id and m.state == "sending":
                    self._busy_early.add(m.id)

    def get(self, message_id: str) -> Message | None:
        with self._lock:
            return self._msgs.get(message_id)

    def items(self) -> list[Message]:
        with self._lock:
            return [m for m in self._msgs.values() if m.state in ("not-delivered", "terminal")]

    def dismiss_session(self, session_id: str) -> None:
        with self._lock:
            for mid in [m.id for m in self.items() if m.session_id == session_id]:
                del self._msgs[mid]
