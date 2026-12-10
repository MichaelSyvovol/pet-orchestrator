import math

from petorch.approvals import Approval
from petorch.sessions import Session

LOOK_RADIUS_PX = 300
LOOK_PERIOD_S = 10
LOOK_FOR_S = 3


def angle_to(src: tuple[float, float], dst: tuple[float, float]) -> float:
    return math.degrees(math.atan2(dst[0] - src[0], -(dst[1] - src[1]))) % 360


def target_session(sessions: list[Session], pending: list[Approval]) -> Session | None:
    live = [s for s in sessions if s.kind == "interactive" and s.pid]
    by_id = {s.session_id: s for s in live}
    for a in sorted(pending, key=lambda a: a.created_at):
        if a.session_id in by_id:
            return by_id[a.session_id]
    for statuses in (("blocked", "waiting-approval"), ("failed",)):
        for s in live:
            if s.status in statuses:
                return s
    return None


def eye_angle(state: str, pet_center: tuple[float, float], target_rect: tuple[int, int, int, int] | None,
              cursor: tuple[float, float], phase_s: float, dpr: float = 1.0) -> float | None:
    if state == "waiting" and target_rect and phase_s % LOOK_PERIOD_S < LOOK_FOR_S:
        left, top, right, bottom = target_rect
        return angle_to(pet_center, ((left + right) / 2 / dpr, (top + bottom) / 2 / dpr))
    if state == "idle" and math.dist(pet_center, cursor) <= LOOK_RADIUS_PX:
        return angle_to(pet_center, cursor)
    return None
