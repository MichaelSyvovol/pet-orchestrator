from dataclasses import dataclass
from typing import Literal

Kind = Literal["approval", "auto-skipped", "failed", "stale", "finished"]
_RANK = {"approval": 0, "auto-skipped": 1, "failed": 2, "stale": 3, "finished": 4}


@dataclass(frozen=True)
class InboxItem:
    kind: Kind
    session_id: str
    title: str
    detail: str
    created_at: float
    request_id: str | None = None


def order(items: list[InboxItem]) -> list[InboxItem]:
    return sorted(items, key=lambda i: (_RANK[i.kind], -i.created_at))
