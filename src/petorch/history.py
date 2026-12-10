import json
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path


def _scrub(value):
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if "token" not in str(k).lower()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v) for v in value]
    return value


class History:
    def __init__(self, directory: Path, days: int = 30,
                 clock: Callable[[], datetime] = datetime.now):
        self.directory = Path(directory)
        self.days = days
        self.clock = clock
        self._lock = threading.Lock()

    def _path(self, day: date) -> Path:
        return self.directory / f"history-{day.isoformat()}.jsonl"

    def append(self, kind: str, **fields) -> None:
        now = self.clock()
        row = {"ts": now.isoformat(), "kind": kind}
        row.update(_scrub(fields))
        line = json.dumps(row, ensure_ascii=False, default=str)
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            with self._path(now.date()).open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    def read(self, day: date) -> list[dict]:
        path = self._path(day)
        if not path.exists():
            return []
        rows = []
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
        return rows

    def prune(self) -> int:
        cutoff = self.clock().date() - timedelta(days=self.days)
        removed = 0
        for p in self.directory.glob("history-*.jsonl"):
            try:
                day = date.fromisoformat(p.stem.removeprefix("history-"))
            except ValueError:
                continue
            if day < cutoff:
                p.unlink()
                removed += 1
        return removed
