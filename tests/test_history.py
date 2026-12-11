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


def test_nested_token_fields_dropped(tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10))
    h.append("x", env={"CLAUDE_CODE_MESSAGING_TOKEN": "SECRET1", "ok": 1},
             items=[{"hook_token": "SECRET2", "a": [{"Token": "SECRET3", "b": 2}]}])
    text = (tmp_path / "history-2026-12-10.jsonl").read_text("utf-8")
    assert "SECRET" not in text and "oken" not in text.replace("kind", "")
    [row] = h.read(date(2026, 12, 10))
    assert row["env"] == {"ok": 1} and row["items"] == [{"a": [{"b": 2}]}]


def test_concurrent_append(tmp_path):
    import threading
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10))

    def work(t):
        for i in range(50):
            h.append("e", t=t, i=i, pad="я" * 200)

    ts = [threading.Thread(target=work, args=(t,)) for t in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    rows = h.read(date(2026, 12, 10))
    assert len(rows) == 400 and len({(r["t"], r["i"]) for r in rows}) == 400


def test_read_skips_torn_lines(tmp_path):
    h = History(tmp_path, clock=lambda: datetime(2026, 12, 10, 9))
    h.append("hook", event="Stop", session_id="s1")
    with h._path(date(2026, 12, 10)).open("a", encoding="utf-8") as f:
        f.write('{"kind": "ho\n[1]\n')
    h.append("permission", session_id="s2", decision="skip", decided_by="pet")
    assert [r["kind"] for r in h.read(date(2026, 12, 10))] == ["hook", "permission"]
