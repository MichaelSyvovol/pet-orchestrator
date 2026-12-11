import ctypes
from collections.abc import Callable
from datetime import date, datetime
from pathlib import PureWindowsPath

from .history import History
from .inbox import InboxItem
from .notify import display_path

DIGEST_HOUR = 5
IDLE_GAP_S = 900
POLL_MS = 30_000
STUCK_KINDS = frozenset({"approval", "overcap", "blocked", "auto-skipped", "undelivered", "failed", "stale"})


def idle_from_ticks(now_tick: int, last_input_tick: int) -> float:
    return ((now_tick - last_input_tick) & 0xFFFFFFFF) / 1000


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return idle_from_ticks(ctypes.windll.kernel32.GetTickCount(), info.dwTime)
    except Exception:
        return 0.0


class DigestTrigger:
    def __init__(self, idle: Callable[[], float], clock: Callable[[], datetime] = datetime.now,
                 last_date: date | None = None):
        self.idle = idle
        self.clock = clock
        self.last_date = last_date
        self._gap = True

    def poll(self) -> bool:
        idle, now = self.idle(), self.clock()
        ended = self._gap and idle < IDLE_GAP_S
        self._gap = idle >= IDLE_GAP_S
        if ended and now.hour >= DIGEST_HOUR and self.last_date != now.date():
            self.last_date = now.date()
            return True
        return False


def last_digest_date(history: History, today: date) -> date | None:
    return today if any(r.get("kind") == "digest" for r in history.read(today)) else None


def build_digest(rows: list[dict], stuck: list[InboxItem], yesterday_usd: float | None) -> list[str]:
    names: dict[str, str] = {}
    for r in rows:
        if r.get("kind") == "hook" and r.get("event") == "Stop":
            sid = str(r.get("session_id", ""))
            if sid not in names:
                names[sid] = (PureWindowsPath(r["cwd"]).name if r.get("cwd") else "") or sid[:8]
    if names:
        shown = list(names.values())[:3]
        if len(names) > 3:
            shown.append(f"+{len(names) - 3}")
        finished = f"Finished: {len(names)} session{'s' if len(names) != 1 else ''} ({', '.join(shown)})"
    else:
        finished = "Finished: nothing since yesterday"
    parts = [f"{display_path(i.folder) or i.title}: {i.kind}" for i in stuck if i.kind in STUCK_KINDS]
    stuck_line = f"Stuck: {len(parts)} ({', '.join(parts)})" if parts else "Stuck: nothing"
    cost = f"${yesterday_usd:.2f} (estimate)" if yesterday_usd is not None else "cost not available"
    return [finished, stuck_line, f"Yesterday: {cost}"]
