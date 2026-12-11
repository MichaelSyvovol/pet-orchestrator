from datetime import date, datetime

from petorch.history import History
from petorch.ui.history_window import HistoryWindow, filter_rows, row_text, row_type


def test_row_text():
    assert row_text({"ts": "2026-12-10T09:05:03.123", "kind": "permission", "session_id": "abcdef123456",
                     "tool_name": "Bash", "decision": "skip", "decided_by": "timeout"}) == \
        "09:05:03  permission  abcdef12  Bash skip by timeout"
    assert row_text({"ts": "2026-12-10T09:00:00", "kind": "hook", "event": "Stop", "session_id": "s1",
                     "cwd": r"D:\work\alpha"}) == "09:00:00  Stop  s1  alpha"


def test_row_type_and_filter_rows():
    rows = [{"kind": "hook", "event": "Stop", "session_id": "a"}, {"kind": "permission", "session_id": "b"}]
    assert [row_type(r) for r in rows] == ["Stop", "permission"]
    assert filter_rows(rows, "a", None) == rows[:1]
    assert filter_rows(rows, None, "permission") == rows[1:]
    assert filter_rows(rows, None, None) == rows


def test_window_filters(app, tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10, 9))
    h.append("hook", event="Stop", session_id="s1", cwd=r"D:\work\alpha")
    h.append("hook", event="Stop", session_id="s2", cwd=r"D:\work\beta")
    h.append("permission", session_id="s1", tool_name="Bash", decision="accept", decided_by="pet")
    w = HistoryWindow(h, today=date(2026, 12, 10))
    assert w.count() == 3 and "permission" in w.texts()[0]
    w.set_filters("s1", None); assert w.count() == 2
    w.set_filters(None, "Stop"); assert w.count() == 2
    w.set_filters("s2", "permission"); assert w.count() == 0


def test_window_never_shows_tokens(app, tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10, 9))
    h.append("session_start", session_id="s1", messaging_token="SECRET", hook_token="X")
    w = HistoryWindow(h, today=date(2026, 12, 10))
    assert "SECRET" not in " ".join(w.texts())
