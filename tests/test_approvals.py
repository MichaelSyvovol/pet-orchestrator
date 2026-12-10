import threading

from petorch.approvals import ApprovalQueue, action_text, hook_response


def test_first_answer_wins():
    q = ApprovalQueue(clock=lambda: 0.0); a = q.create("s1", "Bash", {"command": "git push"})
    assert q.decide(a.request_id, "accept", by="pet") is True
    assert q.decide(a.request_id, "skip", by="telegram") is False
    assert a.decision == "accept" and a.decided_by == "pet"


def test_unknown_and_bad_decision():
    q = ApprovalQueue(clock=lambda: 0.0); a = q.create("s1", "Bash", {"command": "x"})
    assert q.decide("ffffff", "accept", by="pet") is False
    assert q.decide(a.request_id, "allow", by="pet") is False


def test_timeout_auto_skips():
    t = [0.0]; q = ApprovalQueue(clock=lambda: t[0])
    a = q.create("s1", "Bash", {"command": "rm x"}, timeout_s=600); t[0] = 601.0
    done = q.wait(a.request_id)
    assert done.decision == "skip" and done.decided_by == "timeout"
    assert "no answer in 10 min" in hook_response(done)["hookSpecificOutput"]["decision"]["message"]


def test_late_answer_rejected():
    t = [0.0]; q = ApprovalQueue(clock=lambda: t[0]); a = q.create("s1", "Bash", {"command": "x"}, timeout_s=600)
    t[0] = 700.0
    assert q.decide(a.request_id, "accept", by="pet") is False


def test_wait_wakes_on_decide():
    q = ApprovalQueue(); a = q.create("s1", "Bash", {"command": "x"}, timeout_s=60)
    threading.Timer(0.05, lambda: q.decide(a.request_id, "skip", by="pet")).start()
    assert q.wait(a.request_id).decision == "skip"


def test_responses():
    q = ApprovalQueue(clock=lambda: 0.0); a = q.create("s1", "Bash", {"command": "x"})
    q.decide(a.request_id, "accept", by="pet")
    assert hook_response(a)["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
    b = q.create("s1", "Bash", {"command": "y"}); q.decide(b.request_id, "skip", by="pet")
    msg = hook_response(b)["hookSpecificOutput"]["decision"]["message"]
    assert msg.startswith("The owner skipped this action (manual). Do not try to reach the same result another way.")


def test_cancel_all_gives_no_decision():
    q = ApprovalQueue(); a = q.create("s1", "Bash", {"command": "x"}, timeout_s=60)
    threading.Timer(0.05, q.cancel_all).start()
    assert hook_response(q.wait(a.request_id)) is None


def test_action_text():
    assert action_text("Bash", {"command": "git push"}) == "git push"
    assert action_text("Edit", {"file_path": r"D:\a.py", "old_string": "x"}) == r"D:\a.py"
    assert action_text("Bash", {"command": "x " * 900}) == "x " * 900


def test_resolve_session_and_pending():
    q = ApprovalQueue(clock=lambda: 0.0)
    a = q.create("s1", "Bash", {"command": "x"}); b = q.create("s2", "Bash", {"command": "y"})
    assert [r.request_id for r in q.resolve_session("s1")] == [a.request_id]
    assert a.decision is None and a.decided_by == "terminal" and hook_response(a) is None
    assert q.decide(a.request_id, "accept", by="pet") is False
    assert q.pending() == [b]


def test_on_change_fires():
    q = ApprovalQueue(clock=lambda: 0.0); n = []
    q.on_change = lambda: n.append(1)
    a = q.create("s1", "Bash", {"command": "x"}); q.decide(a.request_id, "skip", by="pet")
    assert len(n) == 2


def test_id_collision_regenerates(monkeypatch):
    ids = iter(["aaaaaa", "aaaaaa", "bbbbbb"])
    monkeypatch.setattr("petorch.approvals.secrets.token_hex", lambda n: next(ids))
    q = ApprovalQueue(clock=lambda: 0.0)
    a = q.create("s1", "Bash", {"command": "x"}); b = q.create("s1", "Bash", {"command": "y"})
    assert (a.request_id, b.request_id) == ("aaaaaa", "bbbbbb")
    assert q.pending() == [a, b]


def test_timeout_reason_follows_timeout():
    for timeout_s, want in [(30, "no answer in 30 s"), (90, "no answer in 90 s"), (1200, "no answer in 20 min")]:
        t = [0.0]; q = ApprovalQueue(clock=lambda: t[0])
        a = q.create("s1", "Bash", {"command": "x"}, timeout_s=timeout_s); t[0] = timeout_s + 1.0
        assert f"({want})" in hook_response(q.wait(a.request_id))["hookSpecificOutput"]["decision"]["message"]
