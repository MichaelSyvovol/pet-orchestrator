import time

from conftest import TOKEN, post, start_permission_request_in_thread, wait_until
from petorch.inbox import build_inbox_items
from petorch.sessions import HookEvent, SessionTable
from petorch.approvals import ApprovalQueue


def test_e2e_hook_to_inbox(broker):
    post(broker, f"/h/{TOKEN}/UserPromptSubmit", {"session_id": "s1", "cwd": "x"})
    start_permission_request_in_thread(broker, "s1", "git push")
    wait_until(lambda: broker.approvals.pending())
    items = build_inbox_items(broker.table, broker.approvals, now=time.time())
    assert items[0].kind == "approval" and "git push" in items[0].title
    assert items[0].request_id


def test_inbox_failed_stale_finished_and_auto_skipped():
    t, q = SessionTable(), ApprovalQueue(clock=lambda: 1000.0)
    t.apply_hook(HookEvent("StopFailure", "f", "x", {}, 0.0))
    t.apply_hook(HookEvent("UserPromptSubmit", "st", "x", {}, 0.0))
    t.apply_hook(HookEvent("Stop", "fin", "x", {}, 0.0))
    a = q.create("st", "Bash", {"command": "rm x"}, timeout_s=0)
    assert q.pending() == []  # expired -> auto-skipped
    kinds = lambda **kw: {(i.kind, i.session_id) for i in build_inbox_items(t, q, now=16 * 60, **kw)}
    assert kinds() == {("failed", "f"), ("stale", "st"), ("auto-skipped", "st")}
    assert kinds(finished={"fin"}, seen_skipped={a.request_id}) == {
        ("failed", "f"), ("stale", "st"), ("finished", "fin")}
