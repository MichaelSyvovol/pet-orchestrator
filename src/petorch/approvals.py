from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable, Literal

SKIP_MESSAGE = (
    "The owner skipped this action ({reason}). Do not try to reach the same result another way. "
    "Report this step as blocked and continue with what does not depend on it."
)
REASON_MANUAL = "manual"


def timeout_reason(seconds: float) -> str:
    s = round(seconds)
    return f"no answer in {s // 60} min" if s % 60 == 0 else f"no answer in {s} s"


@dataclass
class Approval:
    request_id: str
    session_id: str
    tool_name: str
    action_text: str
    created_at: float
    expires_at: float
    decision: Literal["accept", "skip"] | None = None
    decided_by: str | None = None  # set once resolved, even when decision stays None


def action_text(tool_name: str, tool_input: dict) -> str:
    if tool_name == "Bash":
        text = tool_input.get("command", "")
    elif tool_name in ("Edit", "Write", "Read"):
        text = tool_input.get("file_path", "")
    else:
        text = json.dumps(tool_input, ensure_ascii=False, separators=(",", ":"))
    return str(text)


class ApprovalQueue:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._cond = threading.Condition()
        self._items: dict[str, Approval] = {}
        self.on_change: Callable[[], None] | None = None

    def _changed(self) -> None:
        if self.on_change:
            self.on_change()

    def _expire(self, a: Approval) -> bool:
        """Auto-skip if overdue. Caller holds the lock. Returns True if it changed a."""
        if a.decided_by is None and self._clock() >= a.expires_at:
            a.decision, a.decided_by = "skip", "timeout"
            self._cond.notify_all()
            return True
        return False

    def create(self, session_id: str, tool_name: str, tool_input: dict, timeout_s: int = 600) -> Approval:
        now = self._clock()
        with self._cond:
            rid = secrets.token_hex(3)
            while rid in self._items:
                rid = secrets.token_hex(3)
            a = Approval(rid, session_id, tool_name, action_text(tool_name, tool_input), now, now + timeout_s)
            self._items[a.request_id] = a
        self._changed()
        return a

    def decide(self, request_id: str, decision: str, by: str) -> bool:
        if decision not in ("accept", "skip"):
            return False
        with self._cond:
            a = self._items.get(request_id)
            if a is None:
                return False
            expired = self._expire(a)
            if expired or a.decided_by is not None:
                ok = False
            else:
                a.decision, a.decided_by = decision, by
                self._cond.notify_all()
                ok = True
        if ok or expired:
            self._changed()
        return ok

    def wait(self, request_id: str) -> Approval:
        with self._cond:
            a = self._items[request_id]
            while a.decided_by is None:
                remaining = a.expires_at - self._clock()
                if remaining <= 0:
                    self._expire(a)
                    break
                self._cond.wait(remaining)
        self._changed()
        return a

    def pending(self) -> list[Approval]:
        with self._cond:
            changed = [self._expire(a) for a in self._items.values()]
            out = [a for a in self._items.values() if a.decided_by is None]
        if any(changed):
            self._changed()
        return out

    def auto_skipped(self) -> list[Approval]:
        with self._cond:
            return [a for a in self._items.values() if a.decided_by == "timeout"]

    def prune_resolved(self, max_age_s: float = 3600) -> set[str]:
        now = self._clock()
        with self._cond:
            old = {rid for rid, a in self._items.items() if a.decided_by is not None and now - a.created_at > max_age_s}
            for rid in old:
                del self._items[rid]
        return old

    def resolve_session(self, session_id: str) -> list[Approval]:
        with self._cond:
            out = [a for a in self._items.values() if a.session_id == session_id and a.decided_by is None]
            for a in out:
                a.decided_by = "terminal"
            self._cond.notify_all()
        if out:
            self._changed()
        return out

    def cancel_all(self) -> None:
        with self._cond:
            for a in self._items.values():
                if a.decided_by is None:
                    a.decided_by = "shutdown"
            self._cond.notify_all()
        self._changed()


def hook_response(a: Approval) -> dict | None:
    if a.decision == "accept":
        decision: dict = {"behavior": "allow"}
    elif a.decision == "skip":
        reason = timeout_reason(a.expires_at - a.created_at) if a.decided_by == "timeout" else REASON_MANUAL
        decision = {"behavior": "deny", "message": SKIP_MESSAGE.format(reason=reason)}
    else:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}
