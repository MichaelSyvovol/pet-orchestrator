from datetime import date, datetime

from petorch.history import History


def test_append_and_read_utf8(tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10, 9, 0))
    h.append("approval", session_id="s1", action="git push", cwd=r"D:\робота")
    [row] = h.read(date(2026, 12, 10))
    assert row["kind"] == "approval" and row["cwd"] == r"D:\робота" and "ts" in row


def test_token_fields_dropped(tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10))
    h.append("session_start", session_id="s1", messaging_token="SECRET", hook_token="X")
    text = (tmp_path / "history-2026-12-10.jsonl").read_text("utf-8")
    assert "SECRET" not in text and "token" not in text


def test_prune(tmp_path):
    for d in ["2026-11-01", "2026-11-10", "2026-12-09"]:
        (tmp_path / f"history-{d}.jsonl").write_text("", "utf-8")
    h = History(tmp_path, days=30, clock=lambda: datetime(2026, 12, 10))
    assert h.prune() == 1 and not (tmp_path / "history-2026-11-01.jsonl").exists()
