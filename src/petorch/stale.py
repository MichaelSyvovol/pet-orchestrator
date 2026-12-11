from .inbox import InboxItem
from .notify import display_path

STATUS_QUESTION = "Status check from the owner: in one or two lines, what are you doing now and are you stuck? Then carry on."


class StaleAlerts:
    def __init__(self):
        self._seen: set[tuple[str, float]] = set()

    def new(self, items: list[InboxItem]) -> list[InboxItem]:
        stale = [i for i in items if i.kind == "stale"]
        keys = {(i.session_id, i.created_at) for i in stale}
        fresh = [i for i in stale if (i.session_id, i.created_at) not in self._seen]
        self._seen = keys
        return fresh


def stale_text(item: InboxItem, minutes: int) -> str:
    return f"Stale: {item.title} ({display_path(item.folder)}) has been busy for over {minutes} min with no events."
