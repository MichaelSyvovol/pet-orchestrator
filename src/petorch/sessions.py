import json
import logging
import os
import subprocess
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Literal

log = logging.getLogger(__name__)

Status = Literal["busy", "idle", "blocked", "waiting-approval", "failed", "done"]

_HOOK_STATUS = {"UserPromptSubmit": "busy", "PostToolUse": "busy", "PostToolUseFailure": "busy", "PermissionRequest": "waiting-approval", "Stop": "idle",
                "StopFailure": "failed", "SessionEnd": "done"}
_HOOK_GRACE_S = 10
_AGENT_STATE = {"working": "busy", "blocked": "blocked", "done": "idle", "busy": "busy", "idle": "idle"}


@dataclass
class Session:
    session_id: str
    name: str
    cwd: str
    kind: str
    pid: int | None
    bg_id: str | None
    status: Status
    last_event_at: float
    last_line: str = ""
    resumed: bool = False


@dataclass(frozen=True)
class HookEvent:
    event: str
    session_id: str
    cwd: str
    payload: dict
    received_at: float


class AgentsError(Exception):
    pass


def parse_agents_json(text: str) -> list[dict]:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise AgentsError(f"bad agents JSON: {e}") from e
    if not isinstance(data, list):
        raise AgentsError("agents JSON is not a list")
    return [e for e in data if isinstance(e, dict) and isinstance(e.get("sessionId"), str) and e["sessionId"]]


def read_agents(run: Callable = subprocess.run) -> list[dict]:
    try:
        r = run(["claude", "agents", "--json"], capture_output=True, encoding="utf-8", errors="replace", timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AgentsError(f"claude agents failed: {e!r}") from e
    if r.returncode != 0:
        raise AgentsError(f"claude agents exit {r.returncode}: {r.stderr.strip()}")
    return parse_agents_json(r.stdout)


def _read_since(path: Path | None) -> dict[str, float]:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


class SessionTable:
    def __init__(self, blocked_store: Path | None = None) -> None:
        """`blocked_store`: JSON file that keeps when each blocked session was first seen blocked, across restarts."""
        self._lock = threading.Lock()
        self._rows: dict[str, Session] = {}
        self._polled: dict[str, str] = {}
        self._hook_at: dict[str, float] = {}
        self.hidden: set[str] = set()
        self.last_error: str | None = None
        self._store = blocked_store
        self._blocked_since = _read_since(blocked_store)

    def apply_agents(self, entries: list[dict], now: float, held: set[str] | frozenset[str] = frozenset()) -> None:
        with self._lock:
            self.last_error = None
            seen: set[str] = set()
            winner: dict[str, str] = {}
            for e in sorted(entries, key=lambda e: e.get("kind") == "interactive"):
                sid = e["sessionId"]
                if sid in self.hidden:
                    continue
                seen.add(sid)
                mapped = _AGENT_STATE.get("blocked" if e.get("state") == "blocked" else e.get("status") or e.get("state"))
                if mapped is not None:
                    winner[sid] = mapped
                row = self._rows.get(sid)
                if row is None:
                    status = winner.get(sid, "idle")
                    row = self._rows[sid] = Session(sid, "", "", e.get("kind", "unknown"), None, None, status, now)
                    self._polled[sid] = status
                row.name, row.cwd = e.get("name", row.name), e.get("cwd", row.cwd)
                if e.get("kind") == "interactive":
                    row.kind, row.pid = "interactive", e.get("pid")
                else:
                    row.bg_id = e.get("id")
                    if row.kind == "unknown":
                        row.kind = e.get("kind", "background")
            for sid, status in winner.items():
                if self._polled.get(sid) != status:
                    if sid not in held:
                        self._rows[sid].status, self._rows[sid].last_event_at = status, now
                    self._polled[sid] = status
            for sid in list(self._rows):
                if sid not in seen and now - self._hook_at.get(sid, float("-inf")) > _HOOK_GRACE_S:
                    del self._rows[sid]
                    self._polled.pop(sid, None)
                    self._hook_at.pop(sid, None)
            if self._store is not None:
                self._keep_blocked_since(now)

    def _keep_blocked_since(self, now: float) -> None:
        """A blocked row keeps the time it was first seen blocked, so a restart does not make it fresh again."""
        since = {sid: self._blocked_since.get(sid, now) for sid, r in self._rows.items() if r.status == "blocked"}
        for sid, at in since.items():
            self._rows[sid].last_event_at = at
        if since == self._blocked_since:
            return
        self._blocked_since = since
        tmp = self._store.with_name(self._store.name + ".tmp")
        try:
            self._store.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(since), encoding="utf-8")
            os.replace(tmp, self._store)
        except OSError as e:
            log.warning("could not save blocked times: %s", type(e).__name__)

    def apply_error(self, message: str) -> None:
        with self._lock:
            self.last_error = message

    def apply_hook(self, ev: HookEvent) -> None:
        with self._lock:
            status = _HOOK_STATUS.get(ev.event)
            if ev.event == "Notification" and ev.payload.get("notification_type") == "permission_prompt":
                status = "waiting-approval"
            if status is None or ev.session_id in self.hidden:
                return
            row = self._rows.get(ev.session_id)
            if row is None:
                row = self._rows[ev.session_id] = Session(ev.session_id, "", ev.cwd, "unknown", None, None, status, ev.received_at)
            row.status, row.last_event_at = status, ev.received_at
            self._hook_at[ev.session_id] = ev.received_at

    def hide(self, session_id: str) -> None:
        with self._lock:
            self.hidden.add(session_id)
            self._rows.pop(session_id, None)
            self._polled.pop(session_id, None)
            self._hook_at.pop(session_id, None)

    def resume(self, session_id: str, now: float) -> None:
        with self._lock:
            row = self._rows.get(session_id)
            if row is not None and row.status == "waiting-approval":
                row.status, row.last_event_at = "busy", now
                self._hook_at[session_id] = now

    def sessions(self) -> list[Session]:
        with self._lock:
            return [replace(r) for r in self._rows.values()]

    def get(self, session_id: str) -> Session | None:
        with self._lock:
            row = self._rows.get(session_id)
            return replace(row) if row else None

    def stale(self, now: float, minutes: int) -> list[Session]:
        with self._lock:
            return [replace(s) for s in self._rows.values() if s.status == "busy" and now - s.last_event_at > minutes * 60]
