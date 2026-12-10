from petorch.approvals import ApprovalQueue
from petorch.inbox import InboxItem, build_inbox_items
from petorch.sessions import Session, SessionTable

ACTIVE = {"busy", "waiting-approval", "blocked"}
RESOLVED_KEEP_S = 3600


class InboxTracker:
    """Which finished sessions and auto-skipped approvals the owner has not seen yet."""

    def __init__(self, stale_minutes: int = 15) -> None:
        self.stale_minutes = stale_minutes
        self.finished: set[str] = set()
        self.seen_skipped: set[str] = set()
        self._prev: dict[str, str] = {}

    def observe(self, sessions: list[Session]) -> None:
        live = {s.session_id: s.status for s in sessions}
        for sid, status in live.items():
            if status == "idle" and self._prev.get(sid) == "busy":
                self.finished.add(sid)
            elif status != "idle":
                self.finished.discard(sid)
        self._prev = live
        self.finished &= live.keys()

    def items(self, table: SessionTable, approvals: ApprovalQueue, now: float) -> list[InboxItem]:
        self.seen_skipped -= approvals.prune_resolved(RESOLVED_KEEP_S)
        return build_inbox_items(table, approvals, now, self.stale_minutes, self.finished, self.seen_skipped)

    def mark_seen(self, approvals: ApprovalQueue) -> None:
        self.finished.clear()
        self.seen_skipped.update(a.request_id for a in approvals.auto_skipped())
