from pathlib import Path, PureWindowsPath

from petorch.dispatch import WORK_ROOT
from petorch.inbox import _RANK, InboxItem, order

NEEDS_YOU: tuple[str, ...] = ("approval", "overcap", "blocked", "failed")
_DECISIONS = ("approval", "overcap")


def item_key(item: InboxItem) -> tuple[str, str, float]:
    return (item.kind, item.request_id or item.session_id, item.created_at)


class Dismissals:
    def __init__(self) -> None:
        self._keys: set[tuple[str, str, float]] = set()

    def dismiss(self, item: InboxItem) -> None:
        self._keys.add(item_key(item))

    def visible(self, items: list[InboxItem]) -> list[InboxItem]:
        self._keys &= {item_key(i) for i in items}
        return [i for i in items if item_key(i) not in self._keys]


def split(items: list[InboxItem], now: float, blocked_quiet_hours: float) -> tuple[list[InboxItem], list[InboxItem]]:
    kept = [i for i in items if not (i.kind == "blocked" and now - i.created_at > blocked_quiet_hours * 3600)]
    return (order([i for i in kept if i.kind in NEEDS_YOU]), order([i for i in kept if i.kind not in NEEDS_YOU]))


def display_path(cwd: str, root: Path = WORK_ROOT) -> str:
    try:
        rel = str(PureWindowsPath(cwd).relative_to(PureWindowsPath(str(root))))
        return "" if rel == "." else rel
    except ValueError:
        parts = PureWindowsPath(cwd).parts
        return str(PureWindowsPath(*parts[-2:])) if len(parts) > 2 else cwd


def timeout_s(item: InboxItem) -> float:
    return 15.0 if item.kind in _DECISIONS else 5.0


class PopupQueue:
    def __init__(self) -> None:
        self._shown: set[tuple[str, str, float]] = set()

    def next(self, items: list[InboxItem], quiet_app: bool, quiet_mode: bool,
             showing: InboxItem | None) -> tuple[InboxItem | None, int]:
        if quiet_app:
            return None, 0
        cands = [i for i in items if item_key(i) not in self._shown and (not quiet_mode or i.kind in _DECISIONS)]
        if not cands:
            return None, 0
        pick, more = order(cands)[0], len(cands) - 1
        if showing is not None and _RANK[pick.kind] >= _RANK[showing.kind]:
            return None, more
        return pick, more

    def mark_shown(self, item: InboxItem) -> None:
        self._shown.add(item_key(item))

    def unmark(self, item: InboxItem) -> None:
        self._shown.discard(item_key(item))

    def is_live(self, item: InboxItem, items: list[InboxItem]) -> bool:
        return item_key(item) in {item_key(i) for i in items}
