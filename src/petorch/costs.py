from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import date, datetime, tzinfo

NPX_TIMEOUT_S = 180


@dataclass(frozen=True)
class SessionCost:
    session_id: str
    day: date
    tokens: int
    usd: float
    models: dict[str, tuple[int, float]]


@dataclass(frozen=True)
class CostSummary:
    day: date
    tokens: int
    usd: float
    orchestrator: tuple[int, float]
    workers: tuple[int, float]
    models: dict[str, tuple[int, float]]
    error: str | None = None
    updated_at: float | None = None


def parse_sessions(text: str, tz: tzinfo | None = None) -> list[SessionCost]:
    try:
        rows = json.loads(text)["session"]
        if not isinstance(rows, list):
            raise TypeError("session is not a list")
        out = []
        for row in rows:
            if row.get("agent", "claude") != "claude":
                continue
            last = (row.get("metadata") or {}).get("lastActivity")
            if not last:
                continue
            day = datetime.fromisoformat(last).astimezone(tz).date()
            models = {}
            for b in row.get("modelBreakdowns") or []:
                n = sum(b.get(k, 0) for k in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheCreationTokens"))
                models[b["modelName"]] = (n, float(b.get("cost", 0)))
            out.append(SessionCost(str(row["period"]), day, int(row.get("totalTokens", 0)),
                                   float(row.get("totalCost", 0)), models))
        return out
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise ValueError("ccusage output unreadable") from e


def _add(a: tuple[int, float], b: tuple[int, float]) -> tuple[int, float]:
    return (a[0] + b[0], a[1] + b[1])


class CostMeter:
    def __init__(self, run=subprocess.run, which=shutil.which, clock=time.time):
        self.run = run
        self.which = which
        self.clock = clock
        self.on_done: Callable[[], None] | None = None
        self._lock = threading.Lock()
        self._rows: list[SessionCost] = []
        self._error: str | None = None
        self._updated: float | None = None
        self._attempt: float | None = None
        self._busy = False

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._busy

    def _fetch(self) -> tuple[list[SessionCost] | None, str | None]:
        npx = self.which("npx")
        if not npx:
            return None, "npx not found: install Node.js to see costs"
        try:
            r = self.run([npx, "-y", "ccusage", "session", "--json"], capture_output=True, encoding="utf-8",
                         errors="replace", timeout=NPX_TIMEOUT_S, creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception as e:
            return None, f"ccusage failed: {type(e).__name__}"
        if r.returncode != 0:
            return None, f"ccusage exit {r.returncode}"
        try:
            return parse_sessions(r.stdout), None
        except ValueError:
            return None, "ccusage output unreadable"

    def refresh(self) -> None:
        with self._lock:
            self._attempt = self.clock()
        rows, err = self._fetch()
        now = self.clock()
        with self._lock:
            self._error = err
            if rows is not None:
                self._rows, self._updated = rows, now
        if self.on_done:
            self.on_done()

    def refresh_async(self, max_age_s: float = 300) -> bool:
        with self._lock:
            if self._busy or (self._attempt is not None and self.clock() - self._attempt < max_age_s):
                return False
            self._busy = True

        def work():
            try:
                self.refresh()
            finally:
                with self._lock:
                    self._busy = False

        threading.Thread(target=work, daemon=True).start()
        return True

    def summary(self, day: date, orchestrator_ids: Collection[str] = ()) -> CostSummary:
        with self._lock:
            rows = [r for r in self._rows if r.day == day]
            error, updated = self._error, self._updated
        orc, wrk, models = (0, 0.0), (0, 0.0), {}
        for r in rows:
            if r.session_id in orchestrator_ids:
                orc = _add(orc, (r.tokens, r.usd))
            else:
                wrk = _add(wrk, (r.tokens, r.usd))
            for m, v in r.models.items():
                models[m] = _add(models.get(m, (0, 0.0)), v)
        return CostSummary(day, orc[0] + wrk[0], orc[1] + wrk[1], orc, wrk, models, error, updated)

    def today_total_usd(self) -> float:
        today = date.today()
        s = self.summary(today)
        if s.error and (s.updated_at is None or date.fromtimestamp(s.updated_at) != today):
            raise RuntimeError(s.error)
        return s.usd


default = CostMeter()


def today_total_usd() -> float:
    return default.today_total_usd()
