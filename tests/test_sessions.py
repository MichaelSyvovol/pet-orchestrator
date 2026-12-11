import json
from subprocess import CompletedProcess

import pytest

from petorch.sessions import AgentsError, HookEvent, SessionTable, parse_agents_json, read_agents


def test_parse_and_merge(fixtures):
    t = SessionTable(); t.apply_agents(parse_agents_json((fixtures / "agents.json").read_text("utf-8")), now=100)
    merged = t.get("15baea21-d861-4d92-9bfc-d20224acc56a")
    assert merged.pid == 14300 and merged.bg_id == "15baea21"
    assert len(t.sessions()) == 6  # 7 entries, one merged pair


def test_hook_transitions():
    t = SessionTable()
    for ev, want in [("UserPromptSubmit", "busy"), ("PermissionRequest", "waiting-approval"),
                     ("Stop", "idle"), ("StopFailure", "failed"), ("SessionEnd", "done")]:
        t.apply_hook(HookEvent(ev, "s1", r"D:\work", {}, 1.0)); assert t.get("s1").status == want


def test_notification_permission_prompt_only():
    t = SessionTable()
    t.apply_hook(HookEvent("Notification", "s1", "x", {"notification_type": "idle_prompt"}, 1.0))
    assert t.get("s1") is None
    t.apply_hook(HookEvent("Notification", "s1", "x", {"notification_type": "permission_prompt"}, 2.0))
    assert t.get("s1").status == "waiting-approval" and t.get("s1").kind == "unknown"


def test_agents_error_keeps_rows(fixtures):
    t = SessionTable(); t.apply_agents(parse_agents_json((fixtures / "agents.json").read_text("utf-8")), now=1)
    t.apply_error("claude not found")
    assert len(t.sessions()) == 6 and t.last_error == "claude not found"


@pytest.mark.parametrize("result", [FileNotFoundError(), CompletedProcess([], 1, "", "boom"), CompletedProcess([], 0, "garbage", "")])
def test_read_agents_raises_agents_error(result):
    def run(*a, **k):
        if isinstance(result, Exception): raise result
        return result
    with pytest.raises(AgentsError): read_agents(run=run)


def test_stale():
    t = SessionTable(); t.apply_hook(HookEvent("UserPromptSubmit", "s1", "x", {}, 0.0))
    assert [s.session_id for s in t.stale(now=16 * 60, minutes=15)] == ["s1"]
    assert t.stale(now=14 * 60, minutes=15) == []


def test_dropped_after_poll_unless_recent_hook():
    t = SessionTable(); t.apply_hook(HookEvent("UserPromptSubmit", "s1", "x", {}, 95.0))
    t.apply_agents([], now=100); assert t.get("s1") is not None
    t.apply_agents([], now=200); assert t.get("s1") is None


def test_last_event_changes_only_on_status_change(fixtures):
    entries = parse_agents_json((fixtures / "agents.json").read_text("utf-8"))
    t = SessionTable(); t.apply_agents(entries, now=100); t.apply_agents(entries, now=200)
    assert t.get("a1b2c3d4-0000-4111-8222-333344445555").last_event_at == 100
    entries[4]["status"] = "idle"; t.apply_agents(entries, now=300)
    assert t.get("a1b2c3d4-0000-4111-8222-333344445555").last_event_at == 300


def test_merged_pair_stable_across_polls(fixtures):
    entries = parse_agents_json((fixtures / "agents.json").read_text("utf-8"))
    sid = "15baea21-d861-4d92-9bfc-d20224acc56a"
    t = SessionTable(); t.apply_agents(entries, now=100)
    t.apply_hook(HookEvent("PermissionRequest", sid, "x", {}, 150.0))
    t.apply_agents(entries, now=200)
    assert t.get(sid).status == "waiting-approval" and t.get(sid).last_event_at == 150.0
    t2 = SessionTable(); t2.apply_agents(entries, now=100); t2.apply_agents(entries, now=200)
    assert t2.get(sid).last_event_at == 100


def test_malformed_entries_skipped():
    good = {"sessionId": "s1", "kind": "interactive", "pid": 1, "status": "busy"}
    out = parse_agents_json(json.dumps([1, {"kind": "background"}, {"sessionId": ""}, good]))
    assert out == [good]
    with pytest.raises(AgentsError): parse_agents_json("{}")


def test_read_agents_uses_utf8():
    seen = {}
    def run(*a, **k):
        seen.update(k); return CompletedProcess([], 0, "[]", "")
    read_agents(run=run)
    assert seen["encoding"] == "utf-8" and seen["errors"] == "replace"


def test_agents_state_mapping():
    t = SessionTable()
    t.apply_agents([{"sessionId": "a", "kind": "background", "state": "working"},
                    {"sessionId": "b", "kind": "background", "state": "done"},
                    {"sessionId": "c", "kind": "background", "state": "weird"}], now=1)
    assert [t.get(x).status for x in "abc"] == ["busy", "idle", "idle"]


def test_concurrent_hooks():
    import threading
    t = SessionTable(); errors = []
    def work(i):
        try:
            for n in range(200):
                t.apply_hook(HookEvent("UserPromptSubmit", f"s{(i + n) % 7}", "x", {}, float(n))); t.sessions(); t.stale(1, 1)
        except Exception as e:
            errors.append(e)
    ts = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    [x.start() for x in ts]; [x.join() for x in ts]
    assert errors == [] and len(t.sessions()) == 7


def test_read_agents_hides_console_window():
    import subprocess
    seen = {}
    def run(*a, **k):
        seen.update(k); return CompletedProcess([], 0, "[]", "")
    read_agents(run=run)
    assert seen["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_poll_keeps_waiting_approval_while_request_held():
    t = SessionTable()
    t.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, 1.0))
    blocked = [{"sessionId": "s1", "kind": "interactive", "pid": 1, "state": "blocked"}]
    t.apply_agents(blocked, now=2.0, held={"s1"})
    assert t.get("s1").status == "waiting-approval" and t.get("s1").last_event_at == 1.0
    t.resume("s1", 3.0)
    t.apply_agents(blocked, now=4.0)
    assert t.get("s1").status == "busy"
    t2 = SessionTable()
    t2.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, 1.0))
    t2.apply_agents(blocked, now=2.0)
    assert t2.get("s1").status == "blocked"


def test_hidden_session_never_appears():
    t = SessionTable(); t.apply_hook(HookEvent("UserPromptSubmit", "orch", "x", {}, 1.0)); t.hide("orch")
    t.apply_hook(HookEvent("Stop", "orch", "x", {}, 2.0))
    t.apply_agents([{"sessionId": "orch", "kind": "background", "state": "done"}], now=3.0)
    assert t.get("orch") is None and t.sessions() == []


def test_unknown_agent_state_keeps_previous_status():
    t = SessionTable()
    t.apply_agents([{"sessionId": "a", "kind": "background", "state": "working"}], now=1)
    t.apply_agents([{"sessionId": "a", "kind": "background", "state": "weird"}], now=2)
    assert t.get("a").status == "busy" and t.get("a").last_event_at == 1
    t.apply_agents([{"sessionId": "n", "kind": "background", "state": "weird"}], now=3)
    assert t.get("n").status == "idle"


# --- blocked since: survives a pet restart ---

def _blocked(sid="s1", state="blocked"):
    return [{"sessionId": sid, "kind": "interactive", "pid": 1, "state": state}]


def test_stored_blocked_time_survives_a_fresh_table(tmp_path):
    from petorch.approvals import ApprovalQueue
    from petorch.inbox import build_inbox_items
    from petorch.notify import split
    store, now = tmp_path / "blocked.json", 100_000.0
    store.write_text(json.dumps({"s1": now - 3 * 3600}), "utf-8")
    t = SessionTable(store)
    t.apply_agents(_blocked(), now)
    assert t.get("s1").last_event_at == now - 3 * 3600
    items = build_inbox_items(t, ApprovalQueue(), now)
    assert [i.kind for i in items] == ["blocked"] and split(items, now, 2.0) == ([], [])


def test_newly_blocked_session_is_stored_and_pruned_on_unblock(tmp_path):
    store = tmp_path / "sub" / "blocked.json"
    t = SessionTable(store)
    t.apply_agents(_blocked("s1") + _blocked("s2", "working"), 50.0)
    assert json.loads(store.read_text("utf-8")) == {"s1": 50.0}
    mtime = store.stat().st_mtime_ns
    t.apply_agents(_blocked("s1") + _blocked("s2", "working"), 60.0)
    assert store.stat().st_mtime_ns == mtime and t.get("s1").last_event_at == 50.0
    t.apply_agents(_blocked("s1", "working") + _blocked("s2"), 70.0)
    assert json.loads(store.read_text("utf-8")) == {"s2": 70.0}
    t.apply_agents([], 200.0)
    assert json.loads(store.read_text("utf-8")) == {}


def test_corrupt_blocked_store_is_tolerated(tmp_path):
    store = tmp_path / "blocked.json"
    for bad in ("{oops", "[1]", '{"s1": "yesterday"}'):
        store.write_text(bad, "utf-8")
        t = SessionTable(store)
        t.apply_agents(_blocked(), 5.0)
        assert t.get("s1").last_event_at == 5.0 and json.loads(store.read_text("utf-8")) == {"s1": 5.0}
