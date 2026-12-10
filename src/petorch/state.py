from datetime import datetime, timedelta
from typing import Literal

from petorch.sessions import Session

PetState = Literal["failed", "waiting", "review", "running", "idle", "sleep"]


def _night(hour: int, start: int, end: int) -> bool:
    return start <= hour < end if start <= end else hour >= start or hour < end


def aggregate(sessions: list[Session], pending_approvals: int, unseen_finished: int,
              now: datetime, idle_since: datetime | None,
              sleep_start: int = 0, sleep_end: int = 7, sleep_idle_minutes: int = 30) -> PetState:
    statuses = {s.status for s in sessions}
    if "failed" in statuses:
        return "failed"
    if pending_approvals > 0 or "waiting-approval" in statuses:
        return "waiting"
    if unseen_finished > 0:
        return "review"
    if "busy" in statuses:
        return "running"
    idle_long = idle_since is not None and now - idle_since >= timedelta(minutes=sleep_idle_minutes)
    if _night(now.hour, sleep_start, sleep_end) or idle_long:
        return "sleep"
    return "idle"
