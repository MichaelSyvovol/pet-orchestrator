import _winapi
import json
import os
import threading
import time
from dataclasses import replace

import pytest

from petorch.history import History
from petorch.msgqueue import PREFACES, MessageQueue, deliverable, pipe_send
from petorch.sessions import HookEvent, Session, SessionTable

sent = []


@pytest.fixture(autouse=True)
def _reset():
    sent.clear()


def fake(s, t, texts):
    sent.append((s, t, texts))
    return True


CREDS = {"s1": (r"\\.\pipe\claude-x", "TOK")}
OWNER = "Message from the owner via the pet:\n"


def bg(sid, state="done", now=100.0):
    t = SessionTable()
    t.apply_agents([{"sessionId": sid, "id": sid[:8], "kind": "background", "state": state, "name": "w"}], now=now)
    return t


def test_deliverable_rule():
    s = Session("s1", "w", "x", "background", None, "s1", "idle", 0.0)
    assert deliverable(s) and not deliverable(s, pending_approval=True) and not deliverable(s, paused=True)
    for status in ("busy", "blocked", "waiting-approval", "failed", "done"):
        assert not deliverable(replace(s, status=status))
    assert not deliverable(replace(s, kind="interactive")) and not deliverable(replace(s, kind="unknown"))


def test_idle_background_gets_batched_prefaced_send(tmp_path):
    q = MessageQueue(send=fake, history=History(tmp_path), clock=lambda: 103.0)
    a, b = q.enqueue("s1", "status?", "cli"), q.enqueue("s1", "Привіт", "cli")
    assert q.pump(bg("s1"), set(), False, CREDS) == 2
    assert sent == [(r"\\.\pipe\claude-x", "TOK", [OWNER + "status?", OWNER + "Привіт"])]
    assert q.get(a).state == q.get(b).state == "sent"
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert "status?" not in text and "TOK" not in text and "pipe" not in text


def test_preface_names_the_sender_role():
    q = MessageQueue(send=fake, clock=lambda: 103.0)
    for by in ("pet", "cli", "orchestrator", "telegram"):
        q.enqueue("s1", "x", by)
    q.pump(bg("s1"), set(), False, CREDS)
    assert sent[0][2] == [OWNER + "x", OWNER + "x", "Message from the orchestrator:\nx",
                          "Message from the owner via Telegram, relayed by the orchestrator:\nx"]
    assert set(PREFACES) == {"pet", "cli", "orchestrator", "telegram"}
    with pytest.raises(ValueError):
        q.enqueue("s1", "x", "mallory")


def test_just_became_busy_is_not_sent():
    q = MessageQueue(send=fake, clock=lambda: 103.0); q.enqueue("s1", "x", "cli")
    t = bg("s1"); t.apply_hook(HookEvent("Stop", "s1", "x", {}, 102.5))
    assert q.pump(t, set(), False, CREDS) == 0
    t.apply_hook(HookEvent("UserPromptSubmit", "s1", "x", {}, 50.0))
    assert q.pump(t, set(), False, CREDS) == 0

    class Flip(SessionTable):
        n = 0

        def get(self, sid):
            self.n += 1
            row = super().get(sid)
            return row if self.n == 1 else replace(row, status="busy")
    f = Flip(); f.apply_agents([{"sessionId": "s1", "id": "s1", "kind": "background", "state": "done"}], now=100.0)
    assert q.pump(f, set(), False, CREDS) == 0 and sent == [] and q.items() == []


def test_paused_pending_blocked_keep_queued():
    q = MessageQueue(send=fake, clock=lambda: 103.0); m = q.enqueue("s1", "x", "cli")
    assert q.pump(bg("s1"), set(), True, CREDS) == 0
    assert q.pump(bg("s1"), {"s1"}, False, CREDS) == 0
    assert q.pump(bg("s1", state="blocked"), set(), False, CREDS) == 0
    assert q.get(m).state == "queued" and sent == []


def test_interactive_goes_to_terminal_never_sent():
    t = SessionTable(); t.apply_agents([{"sessionId": "s1", "pid": 7, "kind": "interactive", "status": "idle"}], now=1.0)
    q = MessageQueue(send=fake, clock=lambda: 100.0); m = q.enqueue("s1", "do x", "cli")
    q.pump(t, set(), False, CREDS)
    assert q.get(m).state == "terminal" and q.get(m).reason == "Answer in terminal" and sent == []
    q.dismiss_session("s1"); assert q.items() == []


def test_failed_write_and_timeouts():
    q = MessageQueue(send=lambda *a: False, clock=lambda: 103.0); m = q.enqueue("s1", "x", "cli")
    q.pump(bg("s1"), set(), False, CREDS)
    assert q.get(m).state == "not-delivered" and q.get(m).reason == "session refused the message or is gone"
    now = [103.0]; q2 = MessageQueue(send=fake, clock=lambda: now[0]); m2 = q2.enqueue("s1", "x", "cli")
    q2.pump(bg("s1"), set(), False, CREDS); q2.mark_busy("s1"); assert q2.get(m2).state == "delivered"
    m3 = q2.enqueue("s1", "y", "cli"); q2.pump(bg("s1"), set(), False, CREDS); now[0] += 301
    q2.pump(bg("s1"), set(), False, CREDS); assert q2.get(m3).reason == "no sign of delivery"
    q3 = MessageQueue(send=fake, clock=lambda: 103.0); m4 = q3.enqueue("s1", "x", "cli")
    q3.pump(bg("s1"), set(), False, {}); assert q3.get(m4).state == "not-delivered"
    assert q3.get(m4).reason == "no messaging channel (session started before the pet)"
    q3.pump(SessionTable(), set(), False, CREDS)


def test_ended_session_not_delivered():
    q = MessageQueue(send=fake, clock=lambda: 103.0); m = q.enqueue("s9", "x", "cli")
    q.pump(SessionTable(), set(), False, CREDS)
    assert q.get(m).state == "not-delivered" and q.get(m).reason == "session ended"
    assert [i.id for i in q.items()] == [m]


def test_enqueue_limits():
    q = MessageQueue(send=fake)
    for bad in ("", "x" * 8001):
        with pytest.raises(ValueError):
            q.enqueue("s1", bad, "cli")


def test_pipe_send_refuses_non_pipe_paths(tmp_path):
    target = tmp_path / "x.txt"
    assert pipe_send(str(target), "T", ["hi"]) is False and not target.exists()


def test_pipe_send_against_local_pipe():
    name = rf"\\.\pipe\petorch-test-{os.getpid()}"
    got, close_after_auth = [], [False]

    def serve():
        h = _winapi.CreateNamedPipe(name, _winapi.PIPE_ACCESS_DUPLEX, 0, 1, 65536, 65536, 0, 0)
        _winapi.ConnectNamedPipe(h, 0)
        data, _ = _winapi.ReadFile(h, 65536)
        got.append(data)
        if close_after_auth[0]:
            _winapi.CloseHandle(h); return
        time.sleep(1); _winapi.CloseHandle(h)
    for bad in (False, True):
        close_after_auth[0] = bad
        t = threading.Thread(target=serve); t.start(); time.sleep(0.1)
        ok = pipe_send(name, "TOK", ["hi"], settle_s=0.3)
        t.join(5)
        assert ok is (not bad)
    first, second = got[0].decode().splitlines()[:2]
    assert json.loads(first) == {"type": "auth", "token": "TOK"}
    assert json.loads(second) == {"type": "user", "from": "pet-orchestrator",
                                  "message": {"role": "user", "content": "hi"}}


def test_valid_pipe_refuses_dot_names():
    from petorch.msgqueue import valid_pipe
    assert valid_pipe(r"\\.\pipe\claude-x")
    assert not valid_pipe(r"\\.\pipe\.") and not valid_pipe(r"\\.\pipe\..") and not valid_pipe(r"\\.\pipe\x.")


def test_message_id_redrawn_on_collision(monkeypatch):
    import types
    draws = iter(["aaaaaa", "aaaaaa", "bbbbbb"])
    monkeypatch.setattr("petorch.msgqueue.secrets", types.SimpleNamespace(token_hex=lambda n: next(draws)))
    q = MessageQueue(send=fake)
    assert q.enqueue("s1", "x", "cli") == "maaaaaa" and q.enqueue("s1", "y", "cli") == "mbbbbbb"
    assert len(q._msgs) == 2


@pytest.mark.skipif(os.name != "nt", reason="pipe_send is Windows-only")
def test_short_write_is_failed_delivery(monkeypatch):
    class F:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def write(self, b): return len(b) - 1
    monkeypatch.setattr("petorch.msgqueue.open", lambda *a, **k: F(), raising=False)
    assert pipe_send(r"\\.\pipe\claude-x", "T", ["hi"]) is False


def test_pipe_send_without_msvcrt_returns_false(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "msvcrt", None)
    assert pipe_send(r"\\.\pipe\claude-x", "T", ["hi"]) is False


def test_pump_sends_outside_the_lock():
    q = MessageQueue(send=lambda *a: True, clock=lambda: 103.0)
    inside = []

    def slow(s, t, texts):
        got = []
        th = threading.Thread(target=lambda: got.append(q.get("nope")))
        th.start(); th.join(0.5)
        inside.append(not th.is_alive())
        return True
    q._send = slow
    q.enqueue("s1", "x", "cli")
    q.pump(bg("s1"), set(), False, CREDS)
    assert inside == [True]


def test_concurrent_pump_does_not_resend_inflight():
    calls = []
    q = MessageQueue(send=lambda *a: True, clock=lambda: 103.0)

    def reentrant(s, t, texts):
        calls.append(texts)
        if len(calls) == 1:
            th = threading.Thread(target=lambda: q.pump(bg("s1"), set(), False, CREDS))
            th.start(); th.join(2)
        return True
    q._send = reentrant
    q.enqueue("s1", "x", "cli")
    q.pump(bg("s1"), set(), False, CREDS)
    assert calls == [[OWNER + "x"]]


class BadHistory:
    def __init__(self, fail_after):
        self.n, self.fail_after = 0, fail_after

    def append(self, kind, **fields):
        self.n += 1
        if self.n > self.fail_after:
            raise OSError("disk full")


@pytest.mark.parametrize("fail_after", [0, 1, 2])
def test_history_failure_never_strands_messages(fail_after):
    q = MessageQueue(send=fake, history=BadHistory(fail_after), clock=lambda: 103.0)
    m = q.enqueue("s1", "x", "cli")
    q.pump(bg("s1"), set(), False, CREDS)
    assert q.get(m).state not in ("sending", "queued") and not q._inflight
    m2 = q.enqueue("s1", "y", "cli")
    assert q.pump(bg("s1"), set(), False, CREDS) == 1 and q.get(m2).state == "sent"


def test_second_message_during_inflight_goes_on_later_pump():
    calls = []
    q = MessageQueue(clock=lambda: 103.0)

    def send(s, t, texts):
        calls.append(texts)
        if len(calls) == 1:
            q.enqueue("s1", "second", "cli")
            assert q.pump(bg("s1"), set(), False, CREDS) == 0
        return True
    q._send = send
    q.enqueue("s1", "first", "cli")
    assert q.pump(bg("s1"), set(), False, CREDS) == 1 and calls == [[OWNER + "first"]]
    assert q.pump(bg("s1"), set(), False, CREDS) == 1 and calls == [[OWNER + "first"], [OWNER + "second"]]


def test_send_raising_is_not_delivered_and_unblocks():
    def boom(*a):
        raise RuntimeError("x")
    q = MessageQueue(send=boom, clock=lambda: 103.0)
    m = q.enqueue("s1", "x", "cli")
    q.pump(bg("s1"), set(), False, CREDS)
    assert q.get(m).state == "not-delivered" and not q._inflight


def test_session_no_longer_idle_before_send_requeues():
    agents = [{"sessionId": sid, "id": sid, "kind": "background", "state": "done", "name": "w"} for sid in ("s1", "s2")]
    table = SessionTable()
    table.apply_agents(agents, now=100.0)
    creds = {"s1": CREDS["s1"], "s2": CREDS["s1"]}
    q = MessageQueue(clock=lambda: 103.0)

    def send(s, tok, texts):
        table.apply_agents([dict(agents[1], state="working")], now=104.0)
        return True
    q._send = send
    q.enqueue("s1", "a", "cli")
    m2 = q.enqueue("s2", "b", "cli")
    assert q.pump(table, set(), False, creds) == 1
    assert q.get(m2).state == "queued" and not q._inflight
