from datetime import date, datetime

import pytest

from petorch.digest import DigestTrigger, build_digest, idle_from_ticks, last_digest_date
from petorch.history import History
from petorch.inbox import InboxItem


def T(idles, times, last=None):
    it, ct = iter(idles), iter(times)
    return DigestTrigger(lambda: next(it), clock=lambda: next(ct), last_date=last)


D = lambda h, m=0, day=10: datetime(2026, 12, day, h, m)


def test_trigger_on_start_after_five_once():
    t = T([5, 5, 2000, 3], [D(8), D(8, 1), D(9), D(9, 1)])
    assert [t.poll() for _ in range(4)] == [True, False, False, False]


def test_trigger_not_again_after_restart():
    assert T([5], [D(8)], last=date(2026, 12, 10)).poll() is False


def test_trigger_gap_ending_before_five_waits_for_next_gap():
    t = T([3, 10, 1000, 4], [D(4, 59), D(5, 30), D(6), D(6, 1)])
    assert [t.poll() for _ in range(4)] == [False, False, False, True]


def test_trigger_overnight_gap_crossing_five():
    t = T([5, 30000, 2], [D(1), D(5, 10), D(5, 11)])
    assert [t.poll() for _ in range(3)] == [False, False, True]


def test_trigger_next_day():
    t = T([5, 2000, 5], [D(8), D(8, day=11), D(8, 1, day=11)])
    assert [t.poll() for _ in range(3)] == [True, False, True]


def test_idle_tick_wrap():
    assert idle_from_ticks(5, 0xFFFFFFF0) == pytest.approx(0.021)
    assert idle_from_ticks(10_000, 4_000) == 6.0


def test_last_digest_date(tmp_path):
    h = History(tmp_path, clock=lambda: D(8))
    assert last_digest_date(h, date(2026, 12, 10)) is None
    h.append("digest", quiet=False)
    assert last_digest_date(h, date(2026, 12, 10)) == date(2026, 12, 10)


H = lambda event, cwd, sid: {"ts": "2026-12-10T08:00:00", "kind": "hook", "event": event, "session_id": sid, "cwd": cwd}


def test_digest_lines():
    rows = [H("Stop", r"D:\work\alpha", "1"), H("Stop", r"D:\work\alpha", "1"), H("Stop", r"D:\work\beta", "2"),
            H("UserPromptSubmit", r"D:\work\gamma", "3"), {"kind": "permission", "session_id": "1"}]
    stuck = [InboxItem("failed", "4", "delta", "boom", 0.0, folder="delta"),
             InboxItem("stale", "5", "eps", "busy", 0.0, folder="eps"),
             InboxItem("finished", "6", "zeta", "finished", 0.0, folder="zeta")]
    assert build_digest(rows, stuck, 3.2) == ["Finished: 2 sessions (alpha, beta)",
                                              "Stuck: 2 (delta: failed, eps: stale)", "Yesterday: $3.20 (estimate)"]


def test_digest_empty_and_caps():
    assert build_digest([], [], None) == ["Finished: nothing since yesterday", "Stuck: nothing",
                                          "Yesterday: cost not available"]
    rows = [H("Stop", rf"D:\work\p{i}", str(i)) for i in range(5)]
    assert build_digest(rows, [], 0.0)[0] == "Finished: 5 sessions (p0, p1, p2, +2)"
    assert build_digest(rows[:1], [], 0.0)[0] == "Finished: 1 session (p0)"


def test_digest_stuck_line_uses_short_path():
    stuck = [InboxItem("failed", "s1", "alpha", "", 1.0, folder=r"D:\work\apps\alpha")]
    assert build_digest([], stuck, None)[1] == "Stuck: 1 (apps\\alpha: failed)"
