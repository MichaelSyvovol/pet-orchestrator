import os
import re
import subprocess
import _winapi
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import ANY

import pytest

from petorch import dispatch
from petorch.dispatch import (BLOCKED, BYPASS, BAD_MODE, BAD_MODEL, BAD_REASON, DASH_TASK, DEVICE, LAUNCH_FAILED,
                              LONG_TASK, MISSING, NO_TASK, NOT_TRUSTED, OUTSIDE, OVERCAP, PAUSED, Dispatcher,
                              DispatchRequest,
                              DispatchResult, Refused, git_toplevel, resolve_cwd, run_launch, validate, worker_argv,
                              worker_name)
from petorch.history import History
from petorch.sessions import HookEvent, Session, SessionTable

now = [1000.0]
_ctx = {}


@pytest.fixture
def roots(tmp_path):
    work, outside = tmp_path / "work", tmp_path / "outside"
    (work / "proj").mkdir(parents=True)
    outside.mkdir()
    return SimpleNamespace(work=work, proj=work / "proj", outside=outside,
                           proj_real=Path(os.path.realpath(work / "proj")))


@pytest.fixture(autouse=True)
def _reset(tmp_path, roots):
    now[0] = 1000.0
    _ctx.update(tmp=tmp_path, roots=roots)


class FakeAlerts:
    def __init__(self):
        self.calls = []
        self.codes = []
        self.alerted = True

    def send_async(self, kind, text, request_id=None):
        self.calls.append((kind, text, request_id))

    def confirm(self, id, kinds, code, since):
        self.codes.append((id, set(kinds), code, since))
        return self.alerted


def make(table=None, **kw):
    launched, stopped, alerts = [], [], FakeAlerts()
    kw.setdefault("launch", lambda argv, cwd: launched.append((argv, cwd)) or 0)
    kw.setdefault("toplevel", lambda p: None)
    d = Dispatcher(SessionTable() if table is None else table, History(_ctx["tmp"]), alerts=alerts,
                   stop=stopped.append, clock=lambda: now[0], root=_ctx["roots"].work, **kw)
    d.launched, d.stopped = launched, stopped
    return d


def req(roots, **kw):
    return DispatchRequest(**{"task": "do it", "model": "haiku", "cwd": str(roots.proj), "reason": "r", **kw})


def test_inside_root_ok_case_insensitive(roots):
    assert resolve_cwd(str(roots.work / "PROJ"), root=roots.work) == Path(os.path.realpath(roots.work / "proj"))

def test_root_itself_and_missing_refused(roots):
    with pytest.raises(Refused, match=re.escape(OUTSIDE)): resolve_cwd(str(roots.work), root=roots.work)
    with pytest.raises(Refused, match=MISSING): resolve_cwd(str(roots.work / "nope"), root=roots.work)
    (roots.work / "f.txt").write_text("x")
    with pytest.raises(Refused, match=MISSING): resolve_cwd(str(roots.work / "f.txt"), root=roots.work)

def test_dotdot_escape_refused(roots):
    with pytest.raises(Refused, match=re.escape(OUTSIDE)):
        resolve_cwd(str(roots.work / "proj" / ".." / ".." / "outside"), root=roots.work)

def test_junction_escape_refused(roots):
    _winapi.CreateJunction(str(roots.outside), str(roots.work / "link"))
    with pytest.raises(Refused, match=re.escape(OUTSIDE)): resolve_cwd(str(roots.work / "link"), root=roots.work)
    with pytest.raises(Refused, match=re.escape(BLOCKED)):
        resolve_cwd(str(roots.work / "link"), root=roots.work, blocked=PureWindowsPath(roots.outside))

def test_prefix_sibling_refused(roots, tmp_path):
    (tmp_path / "workshop").mkdir()
    with pytest.raises(Refused, match=re.escape(OUTSIDE)): resolve_cwd(str(tmp_path / "workshop"), root=roots.work)

@pytest.mark.parametrize("p", [r"C:\work", r"C:\work\x", "c:/WORK/x", r"C:\Work\..\work\x", r"C:\work\..\work"])
def test_blocked_refused_without_touching_disk(p):
    def never(*a, **k): raise AssertionError("touched disk")
    with pytest.raises(Refused, match=re.escape(BLOCKED)): resolve_cwd(p, realpath=never)

@pytest.mark.parametrize("p", [r"\\server\share\x", r"\\?\D:\work\x", r"\\.\pipe\x", "//server/share/x"])
def test_device_paths_refused(p):
    def never(*a, **k): raise AssertionError("touched disk")
    with pytest.raises(Refused, match=DEVICE): resolve_cwd(p, realpath=never)

@pytest.mark.parametrize("p", ["/\\server\\share\\x", r"\/server\share"])
def test_mixed_slash_unc_refused(p):
    def never(*a, **k): raise AssertionError("touched disk")
    with pytest.raises(Refused, match=DEVICE): resolve_cwd(p, realpath=never)

@pytest.mark.parametrize("p", [r"C:work\x", r"\work\x", "proj", r"C:\work.\x", r"C:\work \x", r"C:\...\work\x",
                               r"C:\work::$INDEX_ALLOCATION\x", r"D:\work\proj."])
def test_relative_and_odd_names_refused_without_touching_disk(p):
    def never(*a, **k): raise AssertionError("touched disk")
    with pytest.raises(Refused, match=re.escape(OUTSIDE)): resolve_cwd(p, realpath=never)

def test_nul_in_path_is_missing(roots):
    with pytest.raises(Refused, match=MISSING): resolve_cwd(str(roots.proj) + "\x00", root=roots.work)

@pytest.mark.parametrize("kw,msg", [
    ({"mode": "bypassPermissions"}, BYPASS), ({"mode": "BYPASSPERMISSIONS"}, BYPASS),
    ({"task": "x --dangerously-skip-permissions"}, BYPASS), ({"name": "--dangerously-skip-permissions"}, BYPASS),
    ({"mode": "yolo"}, BAD_MODE), ({"model": "gpt"}, BAD_MODEL), ({"task": "  "}, NO_TASK),
    ({"task": "-p evil"}, DASH_TASK), ({"task": "x" * 8001}, LONG_TASK),
    ({"reason": ""}, BAD_REASON), ({"reason": "a\nb"}, BAD_REASON)])
def test_validate_refusals(roots, kw, msg):
    req = DispatchRequest(**{"task": "do it", "model": "haiku", "cwd": str(roots.work / "proj"), "reason": "r", **kw})
    with pytest.raises(Refused, match=re.escape(msg)): validate(req, root=roots.work)

@pytest.mark.parametrize("kw,msg", [
    ({"task": "x --allow-dangerously-skip-permissions"}, BYPASS), ({"model": "claude-haiku-5-5\n"}, BAD_MODEL),
    ({"task": "  -p evil"}, DASH_TASK), ({"reason": "x" * 201}, BAD_REASON), ({"reason": "a\rb"}, BAD_REASON),
    ({"cwd": r"C:\work\x"}, BLOCKED)])
def test_validate_more_refusals(roots, kw, msg):
    with pytest.raises(Refused, match=re.escape(msg)): validate(req(roots, **kw), root=roots.work)

def test_validate_accepts_full_model_id(roots):
    assert validate(req(roots, model="claude-haiku-5-5", mode="plan"), root=roots.work) == roots.proj_real

def test_argv_and_name():
    assert worker_name("Fix Gate!", "w1a2b3c") == "fix-gate-w1a2b3c" and worker_name("", "w1") == "worker-w1"
    assert worker_argv("n", "haiku", "auto", "do it", True) == \
        ["claude", "--bg", "-w", "-n", "n", "--model", "haiku", "--permission-mode", "auto", "do it"]

def test_paused_refuses_and_launches_nothing(roots):
    d = make(paused=lambda: True)
    assert d.dispatch(req(roots)) == DispatchResult("refused", PAUSED) and d.launched == []

def test_start_launches_alerts_and_logs_no_task(roots, tmp_path):
    d = make(); r = d.dispatch(req(roots, task="secret plan"))
    assert r.status == "started" and r.message.startswith("started ") and r.id.startswith("w")
    [(argv, cwd)] = d.launched
    assert argv[:2] == ["claude", "--bg"] and "-w" not in argv and cwd == str(roots.proj_real)
    assert d.alerts.calls == [("dispatch", ANY, r.id)]
    assert "secret plan" not in "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))

def test_worktree_when_repo_busy_and_back_to_back(roots):
    t = SessionTable(); t.apply_hook(HookEvent("UserPromptSubmit", "s1", str(roots.work / "proj"), {}, 1.0))
    d = make(table=t, toplevel=lambda p: "repo-a")
    assert d.dispatch(req(roots)).message.endswith(" in its own worktree") and "-w" in d.launched[0][0]
    d2 = make(toplevel=lambda p: "repo-a")
    d2.dispatch(req(roots)); d2.dispatch(req(roots))
    assert "-w" not in d2.launched[0][0] and "-w" in d2.launched[1][0]
    d3 = make(table=t, toplevel=lambda p: None); d3.dispatch(req(roots)); assert "-w" not in d3.launched[0][0]

def test_worktree_check_skips_blocked_and_empty_session_cwds(roots):
    t = SessionTable()
    t.apply_hook(HookEvent("UserPromptSubmit", "s1", r"C:\work\x", {}, 1.0))
    t.apply_hook(HookEvent("UserPromptSubmit", "s2", "", {}, 1.0))
    asked = []
    d = make(table=t, toplevel=lambda p: asked.append(p) or "repo-a")
    d.dispatch(req(roots))
    assert asked == [str(roots.proj_real)] and "-w" not in d.launched[0][0]

def test_worktree_check_skips_session_cwds_that_fail_resolve(roots):
    _winapi.CreateJunction(str(roots.outside), str(roots.work / "link"))
    t = SessionTable()
    t.apply_hook(HookEvent("UserPromptSubmit", "s1", str(roots.work / "link"), {}, 1.0))
    t.apply_hook(HookEvent("UserPromptSubmit", "s2", str(roots.work / "gone"), {}, 1.0))
    asked = []
    d = make(table=t, toplevel=lambda p: asked.append(p) or "repo-a")
    d.dispatch(req(roots))
    assert asked == [str(roots.proj_real)] and "-w" not in d.launched[0][0]

def test_expired_overcap_refused_for_everyone_and_dropped(roots):
    d = make(cap=lambda: 0); r = d.dispatch(req(roots))
    now[0] += dispatch.OVERCAP_TTL_S; assert [o.id for o in d.overcaps()] == [r.id]
    now[0] += 1
    assert d.overcaps() == []
    for by in ("pet", "cli", "telegram"):
        assert not d.decide_overcap(r.id, "accept", by)
    assert d.launched == [] and dispatch.OVERCAP_TTL_S == 3600

def test_cap_overcap_accept_skip_and_first_wins(roots):
    d = make(cap=lambda: 1); d.dispatch(req(roots))
    r = d.dispatch(req(roots))
    assert r.status == "overcap" and r.message == OVERCAP.format(running=1, cap=1, id=r.id) and len(d.launched) == 1
    assert d.alerts.calls[-1] == ("overcap", ANY, r.id) and [o.id for o in d.overcaps()] == [r.id]
    assert d.decide_overcap(r.id, "accept", "pet") and len(d.launched) == 2
    assert not d.decide_overcap(r.id, "skip", "pet") and d.overcaps() == []
    s = d.dispatch(req(roots)); assert d.decide_overcap(s.id, "skip", "pet") and len(d.launched) == 2

def test_overcap_accept_while_paused_keeps_card(roots):
    p = [False]; d = make(cap=lambda: 0, paused=lambda: p[0]); r = d.dispatch(req(roots)); p[0] = True
    assert not d.decide_overcap(r.id, "accept", "pet") and [o.id for o in d.overcaps()] == [r.id]

def test_overcap_bad_decision_unknown_id_and_failed_accept(roots, tmp_path):
    d = make(cap=lambda: 0, launch=lambda argv, cwd: 7); r = d.dispatch(req(roots))
    assert not d.decide_overcap(r.id, "maybe", "pet") and not d.decide_overcap("wnope", "accept", "pet")
    assert d.decide_overcap(r.id, "accept", "pet") and d.alerts.calls[-1] == ("failure", ANY, r.id)
    rows = [l for p in tmp_path.glob("history-*.jsonl") for l in p.read_text("utf-8").splitlines()]
    assert any('"status": "failed"' in l for l in rows) and any('"decided_by": "pet"' in l for l in rows)

def test_telegram_needs_alert(roots):
    d = make(cap=lambda: 0); d.alerts.alerted = False; r = d.dispatch(req(roots))
    assert not d.decide_overcap(r.id, "accept", "telegram", "123456") and d.decide_overcap(r.id, "accept", "pet")
    assert d.alerts.codes == [(r.id, {"overcap"}, "123456", now[0])]

def test_telegram_code_reaches_the_alert_check(roots):
    d = make(cap=lambda: 0); r = d.dispatch(req(roots))
    assert d.decide_overcap(r.id, "skip", "telegram", "654321") and d.alerts.codes == [(r.id, {"overcap"}, "654321", now[0])]
    d.cap = lambda: 20; s = d.dispatch(req(roots))
    assert d.cancel(s.id, "telegram", "111222") and d.alerts.codes[-1] == (s.id, {"dispatch"}, "111222", now[0])

def test_telegram_refused_without_alerts_object(roots):
    d = make(cap=lambda: 0); d.alerts = None; r = d.dispatch(req(roots))
    assert not d.decide_overcap(r.id, "skip", "telegram", "123456")

def test_cancel_window_and_pending_stop(roots):
    d = make(); r = d.dispatch(req(roots)); name = d.notices()[0].name
    now[0] += 5; assert d.cancel(r.id, "pet") and d.stopped == []
    d.reconcile([Session("s9", name, "x", "background", None, "bg9", "busy", 1.0)]); assert d.stopped == ["bg9"]
    assert not d.cancel(r.id, "pet") and d.notices() == []
    r2 = d.dispatch(req(roots)); now[0] += 10.5; assert not d.cancel(r2.id, "pet")
    r3 = d.dispatch(req(roots)); d.alerts.alerted = False; assert not d.cancel(r3.id, "telegram", "123456")

def test_cancel_after_seen_stops_at_once(roots):
    d = make(); r = d.dispatch(req(roots)); name = d.notices()[0].name
    d.reconcile([Session("s9", name, "x", "background", None, "bg9", "busy", 1.0)])
    assert d.cancel(r.id, "pet") and d.stopped == ["bg9"]

def test_launch_failure_refused(roots):
    d = make(launch=lambda argv, cwd: 1)
    assert d.dispatch(req(roots)) == DispatchResult("refused", LAUNCH_FAILED.format(code=1))

def test_launch_failure_frees_the_slot(roots):
    d = make(cap=lambda: 1, launch=lambda argv, cwd: 1); d.dispatch(req(roots))
    assert d.running() == 0 and d.notices() == []

def test_running_counts_active_dispatched_only(roots):
    t = SessionTable(); d = make(table=t); d.dispatch(req(roots)); name = d.notices()[0].name
    assert d.running() == 1
    t.apply_agents([{"sessionId": "s9", "id": "bg9", "kind": "background", "state": "done", "name": name}], now=now[0])
    d.reconcile(t.sessions()); assert d.running() == 0 and d.model_of("s9") == "haiku"
    now[0] += 61; d.dispatch(req(roots)); now[0] += 61; assert d.running() == 0

def _history(tmp_path):
    return "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))

def test_pause_during_toplevel_blocks_launch(roots):
    p = [False]
    def top(path): p[0] = True; return None
    d = make(paused=lambda: p[0], toplevel=top)
    assert d.dispatch(req(roots)) == DispatchResult("refused", PAUSED) and d.launched == [] and d.running() == 0

def test_pause_during_accept_keeps_card(roots):
    p = [False]
    def top(path): p[0] = True; return None
    d = make(cap=lambda: 0, paused=lambda: p[0], toplevel=top); r = d.dispatch(req(roots))
    assert not d.decide_overcap(r.id, "accept", "pet") and d.launched == [] and [o.id for o in d.overcaps()] == [r.id]

def test_toplevel_runs_outside_the_lock(roots):
    held = []
    d = make(toplevel=lambda p: held.append(d._lock.locked()))
    d.dispatch(req(roots)); assert held == [False]

@pytest.mark.parametrize("by", ["orchestrator", "", "Telegram", "owner"])
def test_decide_only_known_deciders(roots, by):
    d = make(cap=lambda: 0); r = d.dispatch(req(roots))
    assert not d.decide_overcap(r.id, "accept", by) and d.launched == [] and d.decide_overcap(r.id, "skip", "cli")

def test_reconcile_waits_for_bg_id_then_stops_pending(roots):
    d = make(); r = d.dispatch(req(roots)); name = d.notices()[0].name
    assert d.cancel(r.id, "pet")
    d.reconcile([Session("s9", name, "x", "background", None, None, "busy", 1.0)]); assert d.stopped == []
    d.reconcile([Session("s9", name, "x", "background", None, "bg9", "busy", 1.0)]); assert d.stopped == ["bg9"]

def test_ids_are_redrawn_until_unused(roots, monkeypatch):
    draws = iter(["aaaaaa", "aaaaaa", "bbbbbb", "aaaaaa", "bbbbbb", "cccccc"])
    monkeypatch.setattr(dispatch.secrets, "token_hex", lambda n: next(draws))
    d = make(cap=lambda: 1)
    assert [d.dispatch(req(roots)).id for _ in range(3)] == ["waaaaaa", "wbbbbbb", "wcccccc"]

def test_not_trusted_and_failures_logged_without_task(roots, tmp_path):
    def untrusted(argv, cwd): raise Refused(NOT_TRUSTED)
    d = make(launch=untrusted)
    assert d.dispatch(req(roots, task="secret plan")) == DispatchResult("refused", NOT_TRUSTED) and d.running() == 0
    make(launch=lambda argv, cwd: 2).dispatch(req(roots, task="secret plan"))
    text = _history(tmp_path)
    assert text.count('"status": "failed"') == 2 and "secret plan" not in text

def test_cancel_window_starts_when_launch_returns(roots):
    def slow(argv, cwd): now[0] += 8; return 0
    d = make(launch=slow); r = d.dispatch(req(roots, task="secret plan"))
    assert d.notices()[0].task == ""
    now[0] += 5; assert d.cancel(r.id, "pet")


def _fake_run(code=0, stdout="", exc=None, seen=None):
    def run(argv, **kw):
        if seen is not None:
            seen.append((argv, kw))
        if exc:
            raise exc
        return subprocess.CompletedProcess(argv, code, stdout, "")
    return run

def test_run_launch_needs_backgrounded_line(monkeypatch):
    argv = worker_argv("fix-w1", "haiku", "auto", "do it", False)
    seen = []
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(0, "backgrounded · 5e657966 · fix-w1\r\nhelp\r\n", seen=seen))
    assert run_launch(argv, "D:/x") == 0 and seen[0][1]["cwd"] == "D:/x" and seen[0][1]["timeout"] == 60
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(0, "Workspace not trusted. Run `claude` in D:/x once"))
    with pytest.raises(Refused, match=re.escape(NOT_TRUSTED)): run_launch(argv, "D:/x")
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(1, "", ))
    assert run_launch(argv, "D:/x") == 1
    monkeypatch.setattr(dispatch.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 1, "", "Error: Workspace not trusted. Run `claude` in D:/x once"))
    with pytest.raises(Refused, match=re.escape(NOT_TRUSTED)): run_launch(argv, "D:/x")
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(0, "backgrounded · 5e657966 · fix-w1\n"))
    assert run_launch(argv, "D:/x") == 0
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(0, "backgrounded · 5e657966 · other-w2\n"))
    assert run_launch(argv, "D:/x") == -1
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(3))
    assert run_launch(argv, "D:/x") == 3
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(exc=subprocess.TimeoutExpired("claude", 60)))
    assert run_launch(argv, "D:/x") == -1
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(exc=OSError("nope")))
    assert run_launch(argv, "D:/x") == -1

def test_run_launch_gives_workers_an_empty_petorch_token(monkeypatch):
    monkeypatch.setenv("PETORCH_TOKEN", "owner-secret"); monkeypatch.setenv("PETORCH_PROBE", "kept")
    seen = []
    monkeypatch.setattr(dispatch.subprocess, "run", _fake_run(0, "backgrounded · 5e657966 · fix-w1\n", seen=seen))
    assert run_launch(worker_argv("fix-w1", "haiku", "auto", "do it", False), "D:/x") == 0
    env = seen[0][1]["env"]
    assert env["PETORCH_TOKEN"] == "" and env["PETORCH_PROBE"] == "kept" and os.environ["PETORCH_TOKEN"] == "owner-secret"

def test_git_toplevel():
    seen = []
    assert git_toplevel("D:/w/p", run=_fake_run(0, "D:/w/p\n", seen=seen)) == os.path.normcase(os.path.normpath("D:/w/p"))
    assert seen[0][0] == ["git", "-C", "D:/w/p", "rev-parse", "--show-toplevel"] and seen[0][1]["timeout"] == 5
    assert git_toplevel("x", run=_fake_run(128)) is None and git_toplevel("x", run=_fake_run(0, "\n")) is None
    assert git_toplevel("x", run=_fake_run(exc=subprocess.TimeoutExpired("git", 5))) is None
    assert git_toplevel("x", run=_fake_run(exc=OSError())) is None
