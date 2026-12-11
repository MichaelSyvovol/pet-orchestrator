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


def test_items_carry_full_cwd():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked", "cwd": "D:\\w\\proj"}], now=5.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked", "cwd": "D:\\w\\proj"},
                    {"sessionId": "s2", "kind": "background", "state": "busy", "cwd": "D:/x/other/"}], now=5.0)
    q.create("s2", "Bash", {"command": "ls"})
    got = {(i.session_id, i.folder) for i in build_inbox_items(t, q, now=6.0)}
    assert got == {("s1", "D:\\w\\proj"), ("s2", "D:/x/other/")}


def test_blocked_item_age_starts_when_session_got_blocked():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 0.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "working"}], now=1.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked"}], now=5.0)
    t.apply_agents([{"sessionId": "s1", "kind": "background", "state": "blocked"}], now=50.0)
    [item] = build_inbox_items(t, q, now=200.0)
    assert item.created_at == 5.0


def test_inbox_new_kinds_order():
    items = [InboxItem("finished", "a", "", "", 5), InboxItem("overcap", "", "", "", 2, "w2"),
             InboxItem("approval", "b", "", "", 3, "r1"), InboxItem("dispatched", "", "", "", 9, "w1"),
             InboxItem("undelivered", "c", "", "", 1), InboxItem("cost", "", "", "", 4)]
    assert [i.kind for i in order(items)] == ["overcap", "approval", "dispatched", "undelivered", "cost", "finished"]


def test_build_extra_items():
    from types import SimpleNamespace as NS
    from petorch.dispatch import DispatchRequest
    from petorch.inbox import build_extra_items
    launch = NS(id="w1", name="fix-w1", model="haiku", task="", reason="why", cwd=r"D:\work\proj",
                started_at=5.0, session_id=None)
    card = NS(id="w2", request=DispatchRequest("do it", "sonnet", r"D:\work\q", "r", name="fix"),
              cwd=r"D:\work\q", created_at=6.0)
    msgs = [NS(session_id="s1", text="hi", state="terminal", reason="Answer in terminal", created_at=7.0),
            NS(session_id="s2", text="yo", state="not-delivered", reason="session ended", created_at=8.0)]
    cost = InboxItem("cost", "", "Cost", "", 9.0)
    got = build_extra_items(NS(notices=lambda: [launch], overcaps=lambda: [card]), NS(items=lambda: msgs), cost)
    assert got == [InboxItem("dispatched", "", "Started fix-w1 (haiku)", "why", 5.0, "w1", r"D:\work\proj"),
                   InboxItem("overcap", "", "Over cap: fix-w2 (sonnet)", "do it", 6.0, "w2", r"D:\work\q"),
                   InboxItem("undelivered", "s1", "hi", "Answer in terminal", 7.0),
                   InboxItem("undelivered", "s2", "yo", "Not delivered: session ended", 8.0), cost]


def test_stale_marks_background_sessions():
    from petorch.sessions import HookEvent
    t = SessionTable()
    for sid in ("bg", "it"):
        t.apply_hook(HookEvent("UserPromptSubmit", sid, "x", {}, 1.0))
    t.apply_agents([{"sessionId": "bg", "kind": "background", "id": "b1"},
                    {"sessionId": "it", "kind": "interactive", "pid": 5}], 1.0)
    items = build_inbox_items(t, ApprovalQueue(), 10_000.0)
    assert {i.session_id: i.background for i in items if i.kind == "stale"} == {"bg": True, "it": False}


def test_digest_kind_ranks_last():
    items = [InboxItem("digest", "", "Good morning", "", 9), InboxItem("finished", "a", "", "", 1)]
    assert [i.kind for i in order(items)] == ["finished", "digest"]
