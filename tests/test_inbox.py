from petorch.approvals import ApprovalQueue
from petorch.inbox import InboxItem, build_inbox_items, order
from petorch.sessions import SessionTable


def test_inbox_order():
    items = [InboxItem("finished", "a", "", "", 5), InboxItem("approval", "b", "", "", 1, "r1"),
             InboxItem("stale", "c", "", "", 9), InboxItem("failed", "d", "", "", 2),
             InboxItem("auto-skipped", "e", "", "", 3), InboxItem("approval", "f", "", "", 4, "r2")]
    assert [i.session_id for i in order(items)] == ["b", "f", "e", "d", "c", "a"]


def test_lone_blocked_session_is_one_inbox_item_not_waiting():
    from datetime import datetime
    from petorch.state import aggregate
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked", "cwd": r"D:\w\proj"}], now=5.0)
    [item] = build_inbox_items(t, q, now=6.0)
    assert (item.kind, item.session_id, item.detail) == ("blocked", "s1", "Needs input in terminal")
    assert aggregate(t.sessions(), len(q.pending()), 0, datetime(2026, 12, 10, 12), None) != "waiting"


def test_blocked_with_pending_approval_is_not_doubled():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked"}], now=5.0)
    q.create("s1", "Bash", {"command": "ls"})
    assert [i.kind for i in build_inbox_items(t, q, now=6.0)] == ["approval"]


def test_blocked_ranks_after_approvals():
    items = [InboxItem("auto-skipped", "e", "", "", 3), InboxItem("blocked", "b", "", "", 1),
             InboxItem("approval", "a", "", "", 0, "r")]
    assert [i.kind for i in order(items)] == ["approval", "blocked", "auto-skipped"]


def test_items_carry_cwd_basename():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked", "cwd": "D:\\w\\proj"}], now=5.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked", "cwd": "D:\\w\\proj"},
                    {"sessionId": "s2", "kind": "background", "state": "busy", "cwd": "D:/x/other/"}], now=5.0)
    q.create("s2", "Bash", {"command": "ls"})
    assert {(i.session_id, i.folder) for i in build_inbox_items(t, q, now=6.0)} == {("s1", "proj"), ("s2", "other")}


def test_blocked_item_age_starts_when_session_got_blocked():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "working"}], now=1.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked"}], now=5.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked"}], now=50.0)
    [item] = build_inbox_items(t, q, now=200.0)
    assert item.created_at == 5.0
