import logging
import subprocess
import threading
import time
from datetime import date, datetime

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from conftest import post, wait_until
from petorch import app as app_mod
from petorch.costs import CostMeter
from petorch.digest import DigestTrigger
from petorch.reactions import Transient
from petorch.sessions import HookEvent


def pump(pred):
    return wait_until(lambda: (QApplication.processEvents(), pred())[1])


@pytest.fixture
def calm_app(pet_app):
    assert wait_until(lambda: not app_mod.costs.default.busy)
    QApplication.processEvents()
    pet_app.transient = Transient()
    pet_app.refresh()
    return pet_app


def test_cost_window_shows_reason(pet_app):
    pet_app.open_costs()
    assert pump(lambda: any("npx not found" in l for l in pet_app.cost_window.lines()))


def test_quiet_from_paw_syncs_tray(pet_app):
    pet_app._paw_choice("quiet")
    assert pet_app.quiet and pet_app.tray.quiet_action.isChecked()
    pet_app.tray.quiet_action.setChecked(False)
    assert pet_app.quiet is False


def test_paw_raises_and_opens_menu(pet_app):
    pet_app._paw("right")
    assert pet_app.pet.sprite.state == "raise-right-paw"
    assert [a.text() for a in pet_app.paw_menu.actions()][0] == "Inbox"
    pet_app.paw_menu.close()


def test_drop_outside_work_refused(pet_app, tmp_path):
    pet_app._dropped(tmp_path)
    assert pet_app.notice.isVisible() and r"refused: the folder must be inside D:\work" in pet_app.notice.text()


def test_autostart_toggle(pet_app, monkeypatch):
    assert not pet_app.tray.autostart_action.isChecked()
    monkeypatch.setattr(app_mod.autostart, "enable", lambda: (_ for _ in ()).throw(OSError("no powershell")))
    pet_app.tray.autostart_action.setChecked(True)
    assert not pet_app.tray.autostart_action.isChecked() and "no powershell" in pet_app.notice.text()


def test_history_window_opens(pet_app):
    pet_app.open_history()
    assert pet_app.history_window.isVisible()


def test_orchestrator_sessions_counted(pet_app):
    pet_app.table.apply_agents([{"sessionId": sid, "kind": "background", "id": sid, "name": name, "status": "idle"}
                                for sid, name in (("o1", "orchestrator"), ("o2", "orchestrator-tg"), ("w1", "w"))],
                               time.time())
    pet_app.refresh()
    pet_app.table.apply_agents([], time.time())
    pet_app.refresh()
    assert pet_app._orch_ids == {"o1", "o2"}


def test_digest_waits_for_cold_cost_refresh(calm_app, monkeypatch):
    pet_app, gate, sent = calm_app, threading.Event(), []

    def run(argv, **kw):
        gate.wait(5)
        return subprocess.CompletedProcess(argv, 0, stdout='{"session": []}')

    meter = CostMeter(run=run, which=lambda n: "npx")
    meter.on_done = pet_app.bridge.costs_done.emit
    monkeypatch.setattr(app_mod.costs, "default", meter)
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append(text))
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    QApplication.processEvents()
    assert meter.busy and not pet_app.notice.isVisible() and sent == []
    gate.set()
    assert pump(lambda: pet_app.notice.isVisible())
    assert "Yesterday: $0.00 (estimate)" in pet_app.notice.text() and len(sent) == 1


def test_digest_survives_history_error(calm_app, monkeypatch):
    pet_app, sent = calm_app, []
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append(kind))
    monkeypatch.setattr(pet_app.history, "append", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    assert pet_app.notice.isVisible() and sent == ["digest"]


def test_look_cleared_by_celebrate_and_drag(calm_app):
    pet_app = calm_app
    for start in (pet_app.celebrate, lambda: pet_app.pet.drag_to(QPoint(10, 0), QPoint(0, 0))):
        pet_app._angle = 90.0
        pet_app.pet.sprite.look_at(90.0)
        start()
        assert not pet_app.pet.sprite.current()[0].startswith("look-row")
    pet_app.pet.end_drag()


def test_window_rect_only_inside_look_window(calm_app, monkeypatch):
    pet_app, calls = calm_app, []
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "interactive", "pid": 42, "status": "idle"}], time.time())
    pet_app.table.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, time.time()))
    pet_app.approvals.create("s1", "Bash", {"command": "ls"})
    monkeypatch.setattr(app_mod.focus, "window_rect", lambda pid: calls.append(pid))
    pet_app.refresh(); pet_app._look()
    assert calls and set(calls) == {42}
    calls.clear()
    pet_app._look_since = time.monotonic() - 5
    pet_app._look()
    assert calls == []


def test_window_rect_warning_once_a_minute():
    now = [0.0]
    f = app_mod.OncePerMinute("window_rect(", clock=lambda: now[0])
    rec = lambda msg: logging.LogRecord("petorch.focus", logging.WARNING, "", 0, msg, (), None)
    got = [f.filter(rec("window_rect(1) failed")), f.filter(rec("other")), f.filter(rec("window_rect(2) failed"))]
    now[0] = 61.0
    assert got + [f.filter(rec("window_rect(3) failed"))] == [True, True, False, True]


def test_celebrate_after_fixed_test_run(pet_app):
    h = f"/h/{pet_app.broker._token}"
    post(pet_app.broker, f"{h}/PostToolUseFailure", {"session_id": "s1", "cwd": "x", "tool_name": "Bash",
         "tool_input": {"command": "pytest -q"}, "error": "Exit code 1\nfailed"})
    post(pet_app.broker, f"{h}/PostToolUse", {"session_id": "s1", "cwd": "x", "tool_name": "Bash",
         "tool_input": {"command": "pytest -q"}})
    assert pump(lambda: pet_app.pet.sprite.state == "celebrate") and pet_app.confetti.isVisible()


def test_greeting_waves(pet_app):
    assert pet_app.pet.sprite.state == "waving"


def test_celebrate_never_hides_approval(calm_app):
    pet_app = calm_app
    pet_app.approvals.create("s2", "Bash", {"command": "ls"})
    pet_app.celebrate()
    assert pet_app.pet.sprite.state == "waiting"


def test_quiet_bubble_shows_only_approvals(pet_app):
    pet_app.table.apply_hook(HookEvent("StopFailure", "s1", "x", {}, time.time()))
    pet_app.set_quiet(True)
    assert not pet_app.bubble.isVisible() and pet_app.pet.sprite._badge == 1
    pet_app.approvals.create("s2", "Bash", {"command": "ls"})
    pet_app.refresh()
    assert pet_app.bubble.isVisible() and pet_app.bubble.has_buttons()


def test_stale_alerted_once(pet_app, monkeypatch):
    sent = []
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append((kind, text)))
    pet_app.table.apply_hook(HookEvent("UserPromptSubmit", "s1", r"D:\work\alpha", {}, 1.0))
    pet_app.refresh(); pet_app.refresh()
    assert [k for k, _ in sent] == ["stale"] and "alpha" in sent[0][1]


@pytest.mark.parametrize("quiet", [False, True])
def test_digest_tick(calm_app, monkeypatch, quiet):
    pet_app = calm_app
    sent = []
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append(kind))
    pet_app.set_quiet(quiet)
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    assert any(r["kind"] == "digest" for r in pet_app.history.read(date.today())) and sent == ["digest"]
    assert pet_app.notice.isVisible() is (not quiet)
    assert (pet_app.pet.sprite.state == "waving") is (not quiet)
    if not quiet:
        assert pet_app.notice.text().startswith("Good morning\nFinished:")


def test_eyes_look_at_waiting_window(calm_app, monkeypatch):
    pet_app = calm_app
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "interactive", "pid": 42, "status": "idle"}], time.time())
    pet_app.table.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, time.time()))
    pet_app.approvals.create("s1", "Bash", {"command": "ls"})
    c = pet_app.pet.frameGeometry().center()
    monkeypatch.setattr(app_mod.focus, "window_rect",
                        lambda pid: (c.x() + 300, c.y() - 10, c.x() + 340, c.y() + 10) if pid == 42 else None)
    pet_app.refresh(); pet_app._look()
    assert pet_app.pet.sprite.current() == ("look-row-9", 4)
    pet_app.transient.show("waving", 5); pet_app._look()
    assert not pet_app.pet.sprite.current()[0].startswith("look-row")


def test_eyes_skip_minimized_window(calm_app, monkeypatch):
    pet_app = calm_app
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "interactive", "pid": 42, "status": "idle"}], time.time())
    pet_app.table.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, time.time()))
    pet_app.approvals.create("s1", "Bash", {"command": "ls"})
    monkeypatch.setattr(app_mod.focus, "window_rect", lambda pid: (-32000, -32000, -31840, -31972))
    pet_app.refresh(); pet_app._look()
    assert not pet_app.pet.sprite.current()[0].startswith("look-row")


def test_digest_notice_stays_on_screen(calm_app, monkeypatch):
    pet_app = calm_app
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: None)
    avail = pet_app.pet.screen().availableGeometry()
    pet_app.pet.move(avail.right() - pet_app.pet.width() // 2, avail.bottom() - pet_app.pet.height() // 2)
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    assert pet_app.notice.isVisible() and avail.contains(pet_app.notice.frameGeometry())
