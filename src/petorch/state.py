from datetime import datetime, timedelta
from typing import Literal

from petorch.sessions import Session

PetState = Literal["failed", "waiting", "review", "running", "idle", "sleep"]
_SLEEP_AFTER = timedelta(minutes=30)


def aggregate(sessions: list[Session], pending_approvals: int, unseen_finished: int,
              now: datetime, idle_since: datetime | None) -> PetState:
    statuses = {s.status for s in sessions}
    if "failed" in statuses:
        return "failed"
    if pending_approvals > 0 or statuses & {"waiting-approval", "blocked"}:
        return "waiting"
    if unseen_finished > 0:
        return "review"
    if "busy" in statuses:
        return "running"
    if now.hour < 7 or (idle_since is not None and now - idle_since >= _SLEEP_AFTER):
        return "sleep"
    return "idle"
