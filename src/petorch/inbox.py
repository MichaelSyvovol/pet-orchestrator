from dataclasses import dataclass, replace
from pathlib import PureWindowsPath
from typing import Literal

from petorch.approvals import ApprovalQueue
from petorch.sessions import SessionTable

Kind = Literal["approval", "blocked", "auto-skipped", "failed", "stale", "finished"]
_RANK = {"approval": 0, "blocked": 1, "auto-skipped": 2, "failed": 3, "stale": 4, "finished": 5}


@dataclass(frozen=True)
class InboxItem:
    kind: Kind
    session_id: str
    title: str
    detail: str
    created_at: float
    request_id: str | None = None
    folder: str = ""


def order(items: list[InboxItem]) -> list[InboxItem]:
    return sorted(items, key=lambda i: (_RANK[i.kind], i.created_at if i.kind == "approval" else -i.created_at))


def build_inbox_items(table: SessionTable, approvals: ApprovalQueue, now: float, stale_minutes: int = 15,
                      finished: frozenset[str] | set[str] = frozenset(),
                      seen_skipped: frozenset[str] | set[str] = frozenset()) -> list[InboxItem]:
    sessions = {s.session_id: s for s in table.sessions()}

    def name(sid: str) -> str:
        s = sessions.get(sid)
        return (s.name or s.cwd or sid) if s else sid

    pending = approvals.pending()
    held = {a.session_id for a in pending}
    items = [InboxItem("approval", a.session_id, a.action_text, f"{name(a.session_id)} · {a.tool_name}",
                       a.created_at, a.request_id) for a in pending]
    items += [InboxItem("blocked", s.session_id, name(s.session_id), "Needs input in terminal", s.last_event_at)
              for s in sessions.values() if s.status == "blocked" and s.session_id not in held]
    items += [InboxItem("auto-skipped", a.session_id, a.action_text,
                        f"{name(a.session_id)} · skipped, no answer", a.created_at, a.request_id)
              for a in approvals.auto_skipped() if a.request_id not in seen_skipped]
    items += [InboxItem("failed", s.session_id, name(s.session_id), s.last_line or "failed", s.last_event_at)
              for s in sessions.values() if s.status == "failed"]
    items += [InboxItem("stale", s.session_id, name(s.session_id), f"busy for over {stale_minutes} min",
                        s.last_event_at) for s in table.stale(now, stale_minutes)]
    items += [InboxItem("finished", s.session_id, name(s.session_id), "finished", s.last_event_at)
              for s in sessions.values() if s.session_id in finished and s.status == "idle"]
    return [replace(i, folder=PureWindowsPath(sessions[i.session_id].cwd).name if i.session_id in sessions else "")
            for i in items]
