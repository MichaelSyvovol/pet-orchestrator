import re
import threading
import time
import urllib.error

import pytest

from conftest import TOKEN, get, post, post_raw, start_permission_request_in_thread, wait_until
from petorch import petctl
from petorch.approvals import ApprovalQueue
from petorch.broker import Broker
from petorch.dispatch import BLOCKED, DEVICE, PAUSED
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
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "cli"})
    assert wait().json()["hookSpecificOutput"]["decision"]["behavior"] == "deny"
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert "SECRETCMD" not in text and a.request_id in text and '"decided_by": "cli"' in text and "skip" in text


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
    post(broker, f"/api/{TOKEN}/decide", {"request_id": a.request_id, "decision": "skip", "by": "pet"})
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


def _post_refused(broker, path, obj) -> int | None:
    try:
        return post(broker, path, obj).status
    except (ConnectionError, urllib.error.URLError):
        return None


def test_authorised_hook_clears_forbidden_count(broker):
    assert _post_refused(broker, "/h/wrong/Stop", {"session_id": "s1", "cwd": "x"}) in (403, None)
    assert wait_until(lambda: broker.forbidden == 1)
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


def _history(tmp_path) -> str:
    return "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))


def test_telegram_decide_replay_and_forgery(full_broker):
    b = full_broker; tg = b.telegram_token
    held = start_permission_request_in_thread(b, "s1", "git push")
    wait_until(lambda: b.approvals.pending() and b.alerts.log)
    rid = b.approvals.pending()[0].request_id
    code = b.alerts.log[rid].code
    assert any(f"Reply ok #{rid} {code} or skip #{rid} {code}" in t for t in b.sent_texts)
    assert post(b, f"/api/{tg}/cancel", {"id": rid, "by": "telegram", "code": code}).json()["ok"] is False
    assert post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "accept", "by": "telegram"}).json() == {"ok": False}
    assert post(b, f"/api/{tg}/decide", {"request_id": "#" + rid, "decision": "accept", "by": "telegram",
                                         "code": code}).json() == {"ok": True}
    assert post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "skip", "by": "telegram",
                                         "code": code}).json() == {"ok": False}
    assert held().json()["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    b.send_ok = False
    held2 = start_permission_request_in_thread(b, "s2", "rm x")
    wait_until(lambda: b.approvals.pending()); rid2 = b.approvals.pending()[0].request_id
    assert post(b, f"/api/{tg}/decide", {"request_id": rid2, "decision": "accept", "by": "telegram",
                                         "code": code}).json() == {"ok": False}
    assert post(b, f"/api/{TOKEN}/decide", {"request_id": rid2, "decision": "skip", "by": "pet"}).json() == {"ok": True}
    held2()
    assert post(b, f"/api/{TOKEN}/decide", {"request_id": "ffffff", "decision": "accept", "by": "mallory"}).json() == {"ok": False}


def test_dispatch_pause_message_final_routes(full_broker, tmp_path):
    b = full_broker; (tmp_path / "work" / "proj").mkdir(parents=True)
    body = {"task": "do it", "model": "haiku", "cwd": str(tmp_path / "work" / "proj"), "reason": "r"}
    r = post(b, f"/api/{TOKEN}/dispatch", body).json(); assert r["ok"] and r["status"] == "started"
    post(b, f"/api/{TOKEN}/pause", {"paused": True, "by": "cli"})
    assert b.paused and post(b, f"/api/{TOKEN}/dispatch", body).json() == {"ok": False, "status": "refused", "message": PAUSED, "id": None}
    assert get(b, f"/api/{TOKEN}/info").json() == {"paused": True, "workers": 1, "cap": 20}
    assert post(b, f"/api/{TOKEN}/message", {"session_id": "nope", "text": "x", "by": "cli"}).json()["ok"] is False
    post(b, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": "x", "transcript_path": r"C:\elsewhere\t.jsonl"})
    assert post(b, f"/api/{TOKEN}/message", {"session_id": "s1", "text": "hi", "by": "cli"}).json()["ok"] is True
    assert post(b, f"/api/{TOKEN}/final", {"session_id": "s1"}).json() == {"text": None, "message": "no transcript known for that session"}


def test_session_start_rejects_non_pipe_socket(broker):
    post(broker, f"/h/{TOKEN}/SessionStart", {"session_id": "s1", "cwd": "x", "messaging_socket": r"C:\Users\x\.bashrc",
                                               "messaging_token": "T"})
    assert "s1" not in broker.messaging


def test_failure_alert_on_stop_failure(full_broker):
    post(full_broker, f"/h/{TOKEN}/StopFailure", {"session_id": "s1", "cwd": r"D:\work\proj"})
    assert wait_until(lambda: any(t.startswith("proj failed: stopped with an error") for t in full_broker.sent_texts))


def test_routes_validate_bodies_and_missing_collaborators(full_broker, broker, tmp_path, monkeypatch):
    from petorch import broker as broker_mod
    b = full_broker
    assert post(b, f"/api/{TOKEN}/dispatch", {"task": 1, "model": "haiku", "cwd": "x", "reason": "r"}).status == 400
    assert post(b, f"/api/{TOKEN}/message", {"session_id": "s1", "text": 5, "by": "cli"}).status == 400
    assert post(b, f"/api/{TOKEN}/pause", {"paused": "yes", "by": "cli"}).status == 400
    post(b, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": "x"})
    assert post(b, f"/api/{TOKEN}/message", {"session_id": "s1", "text": "x" * 8001, "by": "cli"}).json() == \
        {"ok": False, "message": "message must be 1-8000 characters"}
    b.table.hide("s1")
    assert post(b, f"/api/{TOKEN}/message", {"session_id": "s1", "text": "hi", "by": "cli"}).json() == \
        {"ok": False, "message": "unknown session"}
    t = tmp_path / "t.jsonl"; t.write_text("", "utf-8")
    monkeypatch.setattr(broker_mod, "allowed_transcript", lambda p: t if p == str(t) else None)
    post(b, f"/h/{TOKEN}/Stop", {"session_id": "s2", "cwd": "x", "transcript_path": str(t)})
    assert post(b, f"/api/{TOKEN}/final", {"session_id": "s2"}).json() == {"text": None, "message": "no final message yet"}
    t.write_text('{"type": "assistant", "message": {"content": [{"type": "text", "text": "done"}]}}\n', "utf-8")
    assert post(b, f"/api/{TOKEN}/final", {"session_id": "s2"}).json() == {"text": "done", "message": ""}
    assert get(b, f"/api/{TOKEN}/sessions").json()[0]["model"] is None
    na = {"ok": False, "message": "not available"}
    assert get(broker, f"/api/{TOKEN}/info").json() == na
    assert post(broker, f"/api/{TOKEN}/cancel", {"id": "w1", "by": "cli"}).json() == na
    assert post(broker, f"/api/{TOKEN}/dispatch", {"task": "t", "model": "haiku", "cwd": "x", "reason": "r"}).json() == na
    assert post(broker, f"/api/{TOKEN}/message", {"session_id": "s1", "text": "x", "by": "cli"}).json() == na


def test_user_prompt_submit_marks_message_delivered(full_broker):
    b = full_broker
    mid = b.messages.enqueue("s1", "hi", "cli"); b.messages.get(mid).state = "sent"
    post(b, f"/h/{TOKEN}/UserPromptSubmit", {"session_id": "s1", "cwd": "x"})
    assert b.messages.get(mid).state == "delivered"


def test_orchestrator_token_cannot_decide_cancel_or_resume(full_broker, tmp_path):
    b, orch = full_broker, full_broker.orchestrator_token
    refused = {"ok": False, "message": "the orchestrator cannot decide"}
    held = start_permission_request_in_thread(b, "s1", "git push")
    wait_until(lambda: b.approvals.pending())
    rid = b.approvals.pending()[0].request_id
    for by in ("cli", "pet", "telegram"):
        assert post(b, f"/api/{orch}/decide", {"request_id": rid, "decision": "accept", "by": by}).json() == refused
    assert b.approvals.pending()
    (tmp_path / "work" / "proj").mkdir(parents=True)
    body = {"task": "do it", "model": "haiku", "cwd": str(tmp_path / "work" / "proj"), "reason": "r"}
    started = post(b, f"/api/{orch}/dispatch", body).json()
    assert started["status"] == "started"
    assert post(b, f"/api/{orch}/cancel", {"id": started["id"], "by": "cli"}).json() == refused
    b.dispatcher.cap = lambda: 0
    over = post(b, f"/api/{orch}/dispatch", body).json()
    assert over["status"] == "overcap"
    assert post(b, f"/api/{orch}/decide", {"request_id": over["id"], "decision": "accept", "by": "cli"}).json() == refused
    assert [o.id for o in b.dispatcher.overcaps()] == [over["id"]]
    assert post(b, f"/api/{orch}/pause", {"paused": True, "by": "cli"}).json() == {"ok": True, "paused": True}
    assert post(b, f"/api/{orch}/pause", {"paused": False, "by": "cli"}).json()["ok"] is False and b.paused
    assert post(b, f"/api/{TOKEN}/cancel", {"id": started["id"], "by": "cli"}).json() == {"ok": True}
    assert post(b, f"/api/{TOKEN}/decide", {"request_id": rid, "decision": "skip", "by": "pet"}).json() == {"ok": True}
    held()
    assert '"by": "orchestrator"' in _history(tmp_path)


def test_telegram_token_cannot_resume_and_owner_cannot_claim_telegram(full_broker, tmp_path):
    b, tg = full_broker, full_broker.telegram_token
    held = start_permission_request_in_thread(b, "s1", "ls")
    wait_until(lambda: b.approvals.pending() and b.alerts.log)
    rid = b.approvals.pending()[0].request_id
    assert post(b, f"/api/{TOKEN}/decide", {"request_id": rid, "decision": "accept", "by": "telegram"}).json() == {"ok": False}
    (tmp_path / "work" / "proj").mkdir(parents=True)
    started = post(b, f"/api/{TOKEN}/dispatch", {"task": "t", "model": "haiku", "cwd": str(tmp_path / "work" / "proj"),
                                                 "reason": "r"}).json()
    wait_until(lambda: started["id"] in b.alerts.log)
    assert post(b, f"/api/{TOKEN}/cancel", {"id": started["id"], "by": "telegram"}).json() == {"ok": False}
    assert post(b, f"/api/{TOKEN}/pause", {"paused": True, "by": "telegram"}).json()["ok"] is False and not b.paused
    assert post(b, f"/api/{tg}/pause", {"paused": True, "by": "cli"}).json() == {"ok": True, "paused": True}
    assert post(b, f"/api/{tg}/pause", {"paused": False, "by": "telegram"}).json()["ok"] is False and b.paused
    assert post(b, f"/api/{TOKEN}/pause", {"paused": False, "by": "cli"}).json() == {"ok": True, "paused": False}
    assert post(b, f"/api/{tg}/cancel", {"id": started["id"], "by": "cli",
                                         "code": b.alerts.log[started["id"]].code}).json() == {"ok": True}
    assert post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "skip", "by": "cli",
                                         "code": b.alerts.log[rid].code}).json() == {"ok": True}
    held()
    text = _history(tmp_path)
    assert '"decided_by": "telegram"' in text and '"by": "telegram"' in text


def test_unknown_token_refused_and_hooks_need_owner(full_broker):
    b = full_broker
    assert b.orchestrator_token != b.telegram_token and min(len(b.orchestrator_token), len(b.telegram_token)) >= 32
    assert post(b, "/api/nope/decide", {"request_id": "x", "decision": "accept", "by": "cli"}).status == 403
    assert post(b, f"/api/{b.telegram_token}x/pause", {"paused": True, "by": "cli"}).status == 403 and not b.paused
    assert get(b, "/api/nope/info").status == 403
    assert b.forbidden == 3
    for tok in (b.orchestrator_token, b.telegram_token):
        assert post(b, f"/h/{tok}/Stop", {"session_id": "s1", "cwd": "x"}).status == 403
        assert get(b, f"/api/{tok}/info").json() == {"paused": False, "workers": 0, "cap": 20}
    assert b.table.sessions() == [] and b.forbidden == 3
    assert post(b, "/h/nope/Stop", {"session_id": "s1", "cwd": "x"}).status == 403 and b.forbidden == 4



@pytest.mark.parametrize("cwd,msg", [(r"C:\work\x", BLOCKED), ("c:/WORK", BLOCKED), (r"\\server\share\x", DEVICE)])
def test_message_and_final_refuse_blocked_session_cwd(full_broker, cwd, msg):
    b = full_broker
    post(b, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": cwd, "transcript_path": r"C:\elsewhere\t.jsonl"})
    for tok in (TOKEN, b.orchestrator_token, b.telegram_token):
        assert post(b, f"/api/{tok}/message", {"session_id": "s1", "text": "hi", "by": "cli"}).json() == \
            {"ok": False, "message": msg}
        assert post(b, f"/api/{tok}/final", {"session_id": "s1"}).json() == {"text": None, "message": msg}
    assert b.messages._msgs == {}


def test_three_wrong_codes_lock_the_id_for_telegram_only(full_broker):
    b, tg = full_broker, full_broker.telegram_token
    held = start_permission_request_in_thread(b, "s1", "git push")
    wait_until(lambda: b.approvals.pending() and b.alerts.log)
    rid = b.approvals.pending()[0].request_id
    code = b.alerts.log[rid].code
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(3):
        assert post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "accept", "code": wrong}).json() == {"ok": False}
    assert post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "accept", "code": code}).json() == {"ok": False}
    assert post(b, f"/api/{TOKEN}/decide", {"request_id": rid, "decision": "skip", "by": "pet"}).json() == {"ok": True}
    assert held().json()["hookSpecificOutput"]["decision"]["behavior"] == "deny"


def test_telegram_overcap_needs_the_code(full_broker, tmp_path):
    b, tg = full_broker, full_broker.telegram_token
    (tmp_path / "work" / "proj").mkdir(parents=True)
    b.dispatcher.cap = lambda: 0
    over = post(b, f"/api/{TOKEN}/dispatch", {"task": "t", "model": "haiku", "cwd": str(tmp_path / "work" / "proj"),
                                              "reason": "r"}).json()
    wait_until(lambda: over["id"] in b.alerts.log)
    code = b.alerts.log[over["id"]].code
    assert any(f"Reply ok #{over['id']} {code} or skip #{over['id']} {code}" in t for t in b.sent_texts)
    assert post(b, f"/api/{tg}/decide", {"request_id": over["id"], "decision": "skip"}).json() == {"ok": False}
    assert post(b, f"/api/{tg}/decide", {"request_id": over["id"], "decision": "skip", "code": code}).json() == {"ok": True}


def test_confirmation_codes_never_leak(full_broker, tmp_path, monkeypatch, capsys, caplog):
    from test_petctl import _setup
    caplog.set_level("DEBUG")
    b, tg = full_broker, full_broker.telegram_token
    held = start_permission_request_in_thread(b, "s1", "git push")
    wait_until(lambda: b.approvals.pending() and b.alerts.log)
    rid = b.approvals.pending()[0].request_id
    (tmp_path / "work" / "proj").mkdir(parents=True)
    body = {"task": "t", "model": "haiku", "cwd": str(tmp_path / "work" / "proj"), "reason": "r"}
    b.dispatcher.cap = lambda: 0
    over = post(b, f"/api/{TOKEN}/dispatch", body).json()
    b.dispatcher.cap = lambda: 20
    started = post(b, f"/api/{TOKEN}/dispatch", body).json()
    wait_until(lambda: over["id"] in b.alerts.log and started["id"] in b.alerts.log)
    codes = [b.alerts.log[i].code for i in (rid, over["id"], started["id"])]
    found = lambda c, text: re.search(rf"(?<!\d){c}(?!\d)", text) is not None
    assert all(any(found(c, t) for t in b.sent_texts) for c in codes)
    replies = [get(b, f"/api/{tok}/{name}").text for tok in (TOKEN, b.orchestrator_token, tg)
               for name in ("sessions", "pending", "info")]
    replies.append(post(b, f"/api/{tg}/decide", {"request_id": rid, "decision": "skip", "code": "x"}).text)
    replies.append(post(b, f"/api/{tg}/cancel", {"id": started["id"], "code": codes[2]}).text)
    replies.append(post(b, f"/api/{tg}/decide", {"request_id": over["id"], "decision": "skip", "code": codes[1]}).text)
    _setup(tmp_path, monkeypatch, b.port)
    monkeypatch.setenv("PETORCH_TOKEN", tg)
    for argv in (["status"], ["pending"], ["decide", rid, "accept", "--code", "999999x"],
                 ["decide", rid, "skip", "--by", "telegram", "--code", codes[0]]):
        petctl.main(argv)
    held()
    out = "".join(replies) + capsys.readouterr().out + caplog.text + _history(tmp_path) + repr(b.alerts.log)
    assert '"ok": true' in "".join(replies[-2:]) and '"decided_by": "telegram"' in out
    assert not any(found(c, out) for c in codes)


def test_client_reset_is_not_logged(capsys):
    from petorch.broker import _Server
    srv = _Server.__new__(_Server)
    for exc in (ConnectionResetError, ConnectionAbortedError):
        try:
            raise exc
        except exc:
            srv.handle_error(None, ("127.0.0.1", 1))
    assert capsys.readouterr().err == ""
