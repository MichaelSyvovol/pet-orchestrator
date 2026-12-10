import threading
import time

import pytest

from conftest import TOKEN, get, post, post_raw, start_permission_request_in_thread, wait_until
from petorch.approvals import ApprovalQueue
from petorch.broker import Broker
from petorch.history import History
from petorch.sessions import HookEvent, SessionTable


def test_wrong_token_403(broker):
    assert broker.forbidden == 0
    assert post(broker, "/h/wrong/Stop", {"session_id": "s1", "cwd": "x"}).status == 403
    assert get(broker, "/api/wrong/sessions").status == 403
    assert broker.forbidden == 2


def test_hook_updates_table(broker):
    post(broker, f"/h/{TOKEN}/UserPromptSubmit", {"session_id": "s1", "cwd": r"D:\робота"})
    assert broker.table.get("s1").status == "busy" and broker.table.get("s1").cwd == r"D:\робота"


def test_permission_request_accept(broker):
    result = {}
    t = threading.Thread(target=lambda: result.update(r=post(broker, f"/h/{TOKEN}/PermissionRequest",
        {"session_id": "s1", "cwd": "x", "tool_name": "Bash", "tool_input": {"command": "git push"}})))
    t.start(); wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    assert post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "accept", "by": "pet"}).json() == {"ok": True}
    t.join(5)
    assert result["r"].json()["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_stop_while_holding_gives_503_not_allow(broker):
    result = {}
    t = threading.Thread(target=lambda: result.update(r=post(broker, f"/h/{TOKEN}/PermissionRequest",
        {"session_id": "s1", "cwd": "x", "tool_name": "Bash", "tool_input": {"command": "x"}})))
    t.start(); wait_until(lambda: broker.approvals.pending()); broker.stop(); t.join(5)
    assert result["r"].status == 503 and result["r"].body == b""


def test_session_start_keeps_messaging_in_memory_only(broker, tmp_path):
    post(broker, f"/h/{TOKEN}/SessionStart", {"session_id": "s1", "cwd": "x",
         "messaging_socket": r"\\.\pipe\x", "messaging_token": "SECRET"})
    assert broker.messaging["s1"] == (r"\\.\pipe\x", "SECRET")
    assert "SECRET" not in get(broker, f"/api/{TOKEN}/sessions").text
    assert all("SECRET" not in p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))


def test_bad_body_400(broker):
    assert post_raw(broker, f"/h/{TOKEN}/Stop", b"{nope").status == 400
    assert post(broker, f"/h/{TOKEN}/Stop", {"cwd": "x"}).status == 400
    assert broker.table.sessions() == []


def test_oversized_body_400(broker):
    assert post_raw(broker, f"/h/{TOKEN}/Stop", b" " * (1024 * 1024 + 1)).status == 400
    assert broker.table.sessions() == []


def test_unknown_path_404(broker):
    assert get(broker, "/nope").status == 404
    assert get(broker, f"/api/{TOKEN}/nope").status == 404


def test_empty_token_rejected(tmp_path):
    with pytest.raises(ValueError):
        Broker("", SessionTable(), ApprovalQueue(), History(tmp_path), port=0)


def test_plain_hook_replies_empty_json_and_on_change_failure_is_contained(tmp_path, caplog):
    def boom():
        raise RuntimeError("x")
    b = Broker(TOKEN, SessionTable(), ApprovalQueue(), History(tmp_path), port=0, on_change=boom)
    b.start()
    try:
        r = post(b, f"/h/{TOKEN}/PostToolUse", {"session_id": "s1", "cwd": "x"})
        assert r.status == 200 and r.json() == {}
        assert any(rec.levelname == "WARNING" and rec.name == "petorch.broker" for rec in caplog.records)
    finally:
        b.stop()


def test_failing_wait_gives_503_never_allow(broker, monkeypatch, caplog):
    def bad_wait(rid):
        raise KeyError(rid)
    monkeypatch.setattr(broker.approvals, "wait", bad_wait)
    r = post(broker, f"/h/{TOKEN}/PermissionRequest", {"session_id": "s1", "cwd": "x", "tool_name": "Bash",
                                                        "tool_input": {"command": "SECRETCMD"}})
    assert r.status == 503 and r.body == b""
    assert any(rec.levelname == "WARNING" for rec in caplog.records)
    assert TOKEN not in caplog.text and "SECRETCMD" not in caplog.text


def test_permission_request_after_stop_creates_no_approval(broker):
    broker._stopping.set()
    r = post(broker, f"/h/{TOKEN}/PermissionRequest", {"session_id": "s1", "cwd": "x", "tool_name": "Bash", "tool_input": {}})
    assert r.status == 503 and r.body == b"" and broker.approvals.pending() == []


def test_history_has_no_tool_input_and_records_decision(broker, tmp_path):
    wait = start_permission_request_in_thread(broker, "s1", "echo SECRETCMD")
    wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "telegram"})
    assert wait().json()["hookSpecificOutput"]["decision"]["behavior"] == "deny"
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert "SECRETCMD" not in text and a.request_id in text and "telegram" in text and "skip" in text


def test_api_pending_and_sessions(broker):
    wait = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    [p] = get(broker, f"/api/{TOKEN}/pending").json()
    assert p["tool_name"] == "Bash" and p["session_id"] == "s1"
    assert get(broker, f"/api/{TOKEN}/sessions").json()[0]["session_id"] == "s1"
    post(broker, f"/api/{TOKEN}/decide", {"request_id": p["request_id"], "decision": "accept", "by": "pet"})
    wait()


def test_second_broker_on_taken_port_raises(broker, tmp_path):
    with pytest.raises(OSError):
        Broker(TOKEN, SessionTable(), ApprovalQueue(), History(tmp_path), port=broker.port).start()


@pytest.mark.parametrize("decision", ["accept", "skip"])
def test_status_busy_after_decision(broker, decision):
    wait = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    assert broker.table.get("s1").status == "waiting-approval"
    [a] = broker.approvals.pending()
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": decision, "by": "pet"})
    wait()
    assert broker.table.get("s1").status == "busy"


def test_post_tool_use_marks_busy(broker):
    post(broker, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": "x"})
    post(broker, f"/h/{TOKEN}/PostToolUse", {"session_id": "s1", "cwd": "x"})
    assert broker.table.get("s1").status == "busy"


def test_keep_alive_after_403(broker):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", broker.port, timeout=10)
    c.request("POST", "/h/wrong/Stop", body=b'{"session_id":"s1"}'); r = c.getresponse(); r.read()
    assert r.status == 403
    c.request("POST", f"/h/{TOKEN}/Stop", body=b'{"session_id":"s1","cwd":"x"}'); r = c.getresponse()
    assert r.status == 200 and r.read() == b"{}"
    c.close()


def test_decide_validates_by_and_decision(broker):
    wait = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    for bad in ({"decision": "accept", "by": "evil"}, {"decision": "maybe", "by": "pet"}, {"decision": "accept"}):
        assert post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, **bad}).json() == {"ok": False}
    assert broker.approvals.pending()
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "telegram"})
    wait()


def test_stop_during_create_gives_503_and_no_skip(broker, monkeypatch):
    real = broker.approvals.create
    def create(*a, **k):
        r = real(*a, **k); broker._stopping.set(); return r
    monkeypatch.setattr(broker.approvals, "create", create)
    r = post(broker, f"/h/{TOKEN}/PermissionRequest", {"session_id": "s1", "cwd": "x", "tool_name": "Bash", "tool_input": {}})
    assert r.status == 503 and r.body == b"" and broker.approvals.pending() == []
    assert broker.table.get("s1").status == "waiting-approval"


@pytest.mark.parametrize("event", ["Stop", "StopFailure", "SessionEnd", "UserPromptSubmit"])
def test_terminal_answer_resolves_held_request(tmp_path, event):
    now = [0.0]
    b = Broker(TOKEN, SessionTable(), ApprovalQueue(clock=lambda: now[0]), History(tmp_path), port=0)
    b.start()
    try:
        held = start_permission_request_in_thread(b, "s1", "rm x")
        wait_until(lambda: b.approvals.pending())
        before = b.table.get("s1").status
        assert before == "waiting-approval"
        post(b, f"/h/{TOKEN}/{event}", {"session_id": "s1", "cwd": "x"})
        assert b.approvals.pending() == []
        r = held()
        assert r.status == 503 and r.body == b""
        now[0] = 10_000.0
        assert b.approvals.pending() == [] and b.approvals.auto_skipped() == []
        want = {"Stop": "idle", "StopFailure": "failed", "SessionEnd": "done", "UserPromptSubmit": "busy"}[event]
        assert b.table.get("s1").status == want
        text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
        assert '"decided_by": "terminal"' in text
    finally:
        b.stop()


def test_post_tool_use_does_not_resolve_held_request(broker):
    held = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    post(broker, f"/h/{TOKEN}/PostToolUse", {"session_id": "s1", "cwd": "x"})
    [a] = broker.approvals.pending()
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "pet"})
    assert held().status == 200


def test_no_synthetic_busy_when_status_moved_on(broker, monkeypatch):
    real_wait = broker.approvals.wait

    def wait(rid):
        a = real_wait(rid)
        broker.table.apply_hook(HookEvent("Stop", "s1", "x", {}, time.time()))
        return a
    monkeypatch.setattr(broker.approvals, "wait", wait)
    held = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "accept", "by": "pet"})
    held()
    assert broker.table.get("s1").status == "idle"


def test_decide_accepts_cli(broker):
    held = start_permission_request_in_thread(broker, "s1", "ls")
    wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    assert post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "cli"}).json() == {"ok": True}
    held()
    assert a.decided_by == "cli"


def test_authorised_hook_clears_forbidden_count(broker):
    post(broker, "/h/wrong/Stop", {"session_id": "s1", "cwd": "x"})
    assert broker.forbidden == 1
    post(broker, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": "x"})
    assert broker.forbidden == 0


def test_on_hook_sees_payload_without_tokens(broker):
    got = []; broker.on_hook = got.append
    assert post(broker, f"/h/{TOKEN}/PostToolUse", {"session_id": "s1", "cwd": "x", "tool_name": "Bash",
                                                    "tool_input": {"command": "pytest"}}).status == 200
    assert got[0].event == "PostToolUse" and got[0].payload["tool_input"]["command"] == "pytest"
    post(broker, f"/h/{TOKEN}/SessionStart", {"session_id": "s1", "messaging_socket": "p", "messaging_token": "t"})
    assert "messaging_token" not in got[-1].payload and "messaging_socket" not in got[-1].payload
    broker.on_hook = lambda ev: 1 / 0
    assert post(broker, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": "x"}).status == 200

