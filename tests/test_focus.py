from petorch import focus
from petorch.focus import find_window_owner, go_to, open_attach
from petorch.sessions import Session


def test_walks_up_to_terminal():
    parents = {300: 200, 200: 100, 100: 4}
    assert find_window_owner(300, parents, {100}) == 100


def test_cycle_and_missing():
    assert find_window_owner(1, {1: 2, 2: 1}, {99}) is None
    assert find_window_owner(5, {}, {99}) is None


def test_go_to_falls_back_to_attach(monkeypatch):
    calls = []
    monkeypatch.setattr(focus, "focus_pid", lambda pid: False)
    monkeypatch.setattr(focus, "open_attach", lambda bg_id, run=None: calls.append(bg_id))
    s = Session("s", "n", "c", "interactive", 10, "abc", "idle", 0.0)
    assert go_to(s) == "attached" and calls == ["abc"]


def test_go_to_focused(monkeypatch):
    monkeypatch.setattr(focus, "focus_pid", lambda pid: True)
    assert go_to(Session("s", "n", "c", "interactive", 10, None, "idle", 0.0)) == "focused"


def test_go_to_failed_without_pid_or_bg():
    assert go_to(Session("s", "n", "c", "interactive", None, None, "idle", 0.0)) == "failed"


def test_open_attach_uses_wt():
    seen = []
    open_attach("abc", run=lambda args, **k: seen.append(args))
    assert seen[0] == ["wt.exe", "-w", "0", "new-tab", "claude", "attach", "abc"]


def test_open_attach_falls_back_to_cmd():
    seen = []

    def run(args, **k):
        seen.append(args)
        if args[0] == "wt.exe":
            raise FileNotFoundError

    open_attach("abc", run=run)
    assert seen[1] == ["cmd", "/c", "start", "", "claude", "attach", "abc"]


def test_open_attach_rejects_metacharacters():
    seen = []
    open_attach("x&calc", run=lambda args, **k: seen.append(args))
    assert seen == []


def test_go_to_failed_on_bad_id(monkeypatch):
    monkeypatch.setattr(focus, "focus_pid", lambda pid: False)
    assert go_to(Session("s", "n", "c", "background", None, "x&calc", "idle", 0.0)) == "failed"


def test_go_to_failed_when_launch_raises(monkeypatch):
    def boom(bg_id, run=None):
        raise PermissionError

    monkeypatch.setattr(focus, "open_attach", boom)
    assert go_to(Session("s", "n", "c", "background", None, "abc", "idle", 0.0)) == "failed"


def test_focus_pid_failure_is_logged(monkeypatch, caplog):
    def boom():
        raise OSError("no snapshot")
    monkeypatch.setattr(focus, "_windows", boom)
    assert focus.focus_pid(1) is False
    assert any(rec.levelname == "WARNING" and rec.name == "petorch.focus" for rec in caplog.records)


def test_window_rect(monkeypatch):
    monkeypatch.setattr(focus, "_windows", lambda: {100: 0xABC})
    monkeypatch.setattr(focus, "_parents", lambda: {300: 100})
    monkeypatch.setattr(focus, "_rect", lambda hwnd: (1, 2, 3, 4) if hwnd == 0xABC else None)
    assert focus.window_rect(300) == (1, 2, 3, 4)
    assert focus.window_rect(999) is None
    monkeypatch.setattr(focus, "_windows", lambda: 1 / 0)
    assert focus.window_rect(300) is None
