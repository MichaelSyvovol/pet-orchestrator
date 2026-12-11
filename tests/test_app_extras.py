import logging
import subprocess
import threading
import time
from dataclasses import replace
from datetime import date, datetime

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import popup_title, post, wait_until
from petorch import app as app_mod
from petorch.costs import CostMeter
from petorch.digest import DigestTrigger
from petorch.orchestrator import DIGEST_PLACEHOLDER
from petorch.reactions import Transient
from petorch.sessions import HookEvent
from petorch.stale import STATUS_QUESTION


def msg(pet_app):
    p = pet_app.popup
    return "\n".join(t for t in (popup_title(p), p.detail_text()) if t)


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
    assert pet_app.popup.isVisible() and r"refused: the folder must be inside D:\work" in msg(pet_app)
    assert pet_app.popup.remaining_ms() == -1


def test_autostart_toggle(pet_app, monkeypatch):
    assert not pet_app.tray.autostart_action.isChecked()
    monkeypatch.setattr(app_mod.autostart, "enable", lambda: (_ for _ in ()).throw(OSError("no powershell")))
    pet_app.tray.autostart_action.setChecked(True)
    assert pump(lambda: not pet_app.tray.autostart_action.isChecked() and "no powershell" in msg(pet_app))
    assert pet_app.tray.autostart_action.isEnabled()


def test_autostart_runs_off_ui_thread_and_hides_argv(pet_app, monkeypatch):
    gate, threads = threading.Event(), []

    def enable():
        threads.append(threading.current_thread())
        gate.wait(5)
        raise subprocess.TimeoutExpired(["powershell", "-EncodedCommand", "SECRETBLOB"], 30)

    monkeypatch.setattr(app_mod.autostart, "enable", enable)
    pet_app.tray.autostart_action.setChecked(True)
    assert pet_app.tray.autostart_action.isChecked() and not pet_app.tray.autostart_action.isEnabled()
    gate.set()
    assert pump(lambda: not pet_app.tray.autostart_action.isChecked() and pet_app.popup.isVisible())
    assert threads[0] is not threading.main_thread()
    assert "TimeoutExpired" in msg(pet_app) and "SECRETBLOB" not in msg(pet_app)
    monkeypatch.setattr(app_mod.autostart, "enable", lambda: None)
    pet_app.tray.autostart_action.setChecked(True)
    assert pump(lambda: pet_app.tray.autostart_action.isEnabled())
    assert pet_app.tray.autostart_action.isChecked()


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
    assert meter.busy and not pet_app.popup.isVisible() and sent == []
    gate.set()
    assert pump(lambda: pet_app.popup.isVisible())
    assert "Yesterday: $0.00 (estimate)" in msg(pet_app) and len(sent) == 1


def test_digest_survives_history_error(calm_app, monkeypatch):
    pet_app, sent = calm_app, []
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append(kind))
    monkeypatch.setattr(pet_app.history, "append", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    assert pet_app.popup.isVisible() and sent == ["digest"]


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


def test_quiet_popup_shows_only_approvals(pet_app):
    pet_app.table.apply_hook(HookEvent("StopFailure", "s1", "x", {}, time.time()))
    pet_app.set_quiet(True)
    assert not pet_app.popup.isVisible() and pet_app.pet.sprite._badge == 1
    pet_app.approvals.create("s2", "Bash", {"command": "ls"})
    pet_app.refresh()
    assert pet_app.popup.isVisible() and pet_app.popup.accept_button() is not None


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
    assert pet_app.popup.isVisible() is (not quiet)
    assert (pet_app.pet.sprite.state == "waving") is (not quiet)
    if not quiet:
        assert msg(pet_app).startswith("Good morning\nFinished:")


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
    assert pet_app.popup.isVisible() and avail.contains(pet_app.popup.frameGeometry())


def test_check_status_queues_once(pet_app, monkeypatch):
    calls = []
    monkeypatch.setattr(pet_app.messages, "enqueue", lambda sid, text, by: calls.append((sid, text, by)) or "m1")
    pet_app.table.apply_hook(HookEvent("UserPromptSubmit", "s1", r"D:\work\alpha", {}, 1.0))
    pet_app.table.apply_hook(HookEvent("UserPromptSubmit", "s2", r"D:\work\beta", {}, 1.0))
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "background", "id": "b1"},
                                {"sessionId": "s2", "kind": "interactive", "pid": 7}], 1.0)
    pet_app.refresh()
    pet_app.panel.check_status.emit("s2")
    pet_app.panel.check_status.emit("s1"); pet_app.panel.check_status.emit("s1")
    assert calls == [("s1", STATUS_QUESTION, "pet")] and "queued" in msg(pet_app)
    pet_app.popup.check_status.emit("s1")
    pet_app.table.apply_hook(HookEvent("UserPromptSubmit", "s1", r"D:\work\alpha", {}, 2.0))
    pet_app.refresh()
    pet_app.popup.check_status.emit("s1"); pet_app.panel.check_status.emit("gone")
    assert calls == [("s1", STATUS_QUESTION, "pet")] * 2


def test_quiet_reaches_alerts(pet_app):
    pet_app.set_quiet(True)
    assert pet_app.alerts.send("digest", "x") is False and pet_app.sent_texts == []
    assert pet_app.alerts.send("approval", "y") is True
    pet_app.set_quiet(False); pet_app._alert("stale", "zz")
    assert wait_until(lambda: any(t.startswith("zz") for t in pet_app.sent_texts))


def test_paw_chat_dictate_pause(pet_app, monkeypatch):
    opened, dictated = [], []
    monkeypatch.setattr(pet_app.chat_panel, "open", lambda draft="", cwd=None: opened.append((draft, cwd)))
    monkeypatch.setattr(app_mod.voice, "dictate", lambda panel, **kw: dictated.append(panel))
    pet_app._paw_choice("chat"); pet_app._paw_choice("dictate"); pet_app._paw_choice("pause")
    assert opened == [("", None)] and dictated == [pet_app.chat_panel] and popup_title(pet_app.popup) == "Voice typing opened"
    assert pet_app.broker.paused is True
    pet_app._paw("right")
    assert {a.text(): a.isChecked() for a in pet_app.paw_menu.actions()}["Pause"] is True
    pet_app.paw_menu.close()


@pytest.mark.parametrize("ok", [True, False])
def test_dictate_reports_failed_send(pet_app, monkeypatch, ok):
    sent = []
    monkeypatch.setattr(app_mod, "dictate_send", lambda: sent.append(1) or ok)
    pet_app._paw_choice("dictate")
    assert popup_title(pet_app.popup) == "Voice typing opened" and pet_app.chat_panel.isVisible() and sent == []
    assert pump(lambda: sent == [1])
    QTest.qWait(50)
    assert popup_title(pet_app.popup) == ("Voice typing opened" if ok else "Could not start voice typing.")


def test_pause_without_broker(pet_app):
    broker, pet_app.broker = pet_app.broker, None
    try:
        pet_app._paw_choice("pause")
        assert msg(pet_app) == "Broker is not running\nPause is unavailable."
        pet_app._paw("right")
        assert {a.text(): a.isChecked() for a in pet_app.paw_menu.actions()}["Pause"] is False
        pet_app.paw_menu.close()
    finally:
        pet_app.broker = broker


def test_accepted_drop_opens_chat_with_cwd(pet_app, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(pet_app.chat_panel, "open", lambda draft="", cwd=None: opened.append((draft, cwd)))
    monkeypatch.setattr(app_mod, "drop_cwd", lambda p: tmp_path)
    pet_app._dropped(tmp_path / "f.txt")
    assert opened == [("", tmp_path)]


def test_dispatched_worker_stop_celebrates_once(calm_app, monkeypatch):
    pet_app, h = calm_app, f"/h/{calm_app.broker._token}"
    monkeypatch.setattr(pet_app.dispatcher, "model_of", lambda sid: "haiku" if sid == "w1" else None)
    post(pet_app.broker, f"{h}/Stop", {"session_id": "w1", "cwd": "x"})
    assert pump(lambda: pet_app.pet.sprite.state == "celebrate")
    pet_app.transient = Transient()
    post(pet_app.broker, f"{h}/Stop", {"session_id": "w1", "cwd": "x"})
    post(pet_app.broker, f"{h}/Stop", {"session_id": "other", "cwd": "x"})
    QTest.qWait(100); pet_app.refresh()
    assert pet_app.pet.sprite.state != "celebrate"


def test_dispatched_stop_marked_even_when_detector_celebrates(pet_app, monkeypatch):
    got, hits = [], iter([True, False])
    pet_app.bridge.celebrate.connect(lambda: got.append(1))
    monkeypatch.setattr(pet_app.dispatcher, "model_of", lambda sid: "haiku")
    monkeypatch.setattr(pet_app.detector, "observe", lambda ev: next(hits))
    ev = HookEvent("Stop", "w1", "x", {}, 1.0)
    pet_app._on_hook(ev); pet_app._on_hook(ev)
    assert got == [1]


def test_cost_meter_counts_turn_orchestrator(pet_app, monkeypatch):
    monkeypatch.setattr(pet_app.chat, "session_ids", lambda: {"orc-1"})
    pet_app.open_costs()
    assert "orc-1" in pet_app._orch_ids


def test_digest_falls_back_when_costs_never_finish(calm_app, monkeypatch):
    pet_app, gate, sent = calm_app, threading.Event(), []

    def run(argv, **kw):
        gate.wait(5)
        return subprocess.CompletedProcess(argv, 0, stdout='{"session": []}')

    meter = CostMeter(run=run, which=lambda n: "npx")
    monkeypatch.setattr(app_mod.costs, "default", meter)
    monkeypatch.setattr(app_mod, "DIGEST_FALLBACK_MS", 20)
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: sent.append(kind))
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    try:
        pet_app._digest_tick()
        assert meter.busy and sent == []
        assert pump(lambda: pet_app.popup.isVisible())
        assert sent == ["digest"] and meter.busy
    finally:
        gate.set()


def test_shutdown_releases_cost_callback(pet_app):
    assert app_mod.costs.default.on_done is not None
    pet_app.shutdown()
    assert app_mod.costs.default.on_done is None
    pet_app.celebrate()
    assert not pet_app.confetti.isVisible() and pet_app.transient.current() != "celebrate"


@pytest.mark.parametrize("quiet", [False, True])
def test_digest_feeds_chat_handoff_and_quiet_inbox(calm_app, monkeypatch, quiet):
    pet_app = calm_app
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: None)
    assert pet_app.chat.digest_provider() == DIGEST_PLACEHOLDER
    pet_app.set_quiet(quiet)
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()
    text = pet_app.chat.digest_provider()
    assert text.startswith("Good morning\nFinished:")
    digests = [i for i in pet_app.current_items() if i.kind == "digest"]
    assert len(digests) == 1 and digests[0].title == "Good morning" and digests[0].detail == text.split("\n", 1)[1]
    assert pet_app.panel.row_text(pet_app.panel.item_count() - 1) == "Good morning"
    if not quiet:  # shown once as the morning message, never popped again as an item
        assert popup_title(pet_app.popup) == "Good morning"
        pet_app.popup.hide_now(); pet_app._popup_closed()
        assert not pet_app.popup.isVisible()
    pet_app._digest_day = date(2000, 1, 1); pet_app.refresh()
    assert not any(i.kind == "digest" for i in pet_app.current_items())


def test_telegram_autostart_does_not_wait_for_cost(pet_app):
    pet_app.settings = replace(pet_app.settings, daily_cost_warn_usd=None, telegram_inbound=True)
    pet_app._launch_telegram()
    assert len(pet_app.tg_launched) == 1
    pet_app._tg_auto = True
    pet_app._apply_poll([], None)
    assert len(pet_app.tg_launched) == 2 and not pet_app._tg_auto


def test_telegram_tray_never_asks_cost(pet_app, monkeypatch):
    pet_app.settings = replace(pet_app.settings, daily_cost_warn_usd=None)
    monkeypatch.setattr(app_mod.QMessageBox, "question", lambda *a, **k: app_mod.QMessageBox.Yes)
    pet_app.tray.tg_action.trigger()
    assert len(pet_app.tg_launched) == 1


def test_shutdown_stops_poll_and_hides_windows(pet_app):
    pet_app.refresh()
    pet_app.shutdown()
    assert not pet_app.timer.isActive()
    assert not any(w.isVisible() for w in (pet_app.pet, pet_app.popup, pet_app.panel))
    pet_app._apply_poll([{"sessionId": "late", "kind": "background", "id": "b9"}], None)
    assert pet_app.table.get("late") is None


def test_history_pruned_once_a_day_on_digest_tick(pet_app, monkeypatch):
    pruned = []
    monkeypatch.setattr(pet_app.history, "prune", lambda: pruned.append(1) or 0)
    pet_app.digest = DigestTrigger(lambda: 99_999.0)
    pet_app._digest_tick()
    assert not wait_until(lambda: pruned, timeout=0.2)
    pet_app._pruned_on = date(2000, 1, 1)
    pet_app._digest_tick(); pet_app._digest_tick()
    assert wait_until(lambda: pruned) and not wait_until(lambda: len(pruned) > 1, timeout=0.2)


def test_cost_check_unavailable_shown_once_a_day(pet_app, monkeypatch):
    def fail():
        raise RuntimeError("npx not found: install Node.js to see costs")

    monkeypatch.setattr(app_mod.costs, "today_total_usd", fail)
    pet_app.settings = replace(pet_app.settings, daily_cost_warn_usd=5.0)

    def check():
        pet_app.check_cost()
        assert wait_until(lambda: not pet_app._cost_checking)
        QApplication.processEvents()
        return [i for i in pet_app.current_items() if i.kind == "cost"]

    [item] = check()
    assert item.title == "Cost check unavailable" and item.detail == "npx not found: install Node.js to see costs"
    pet_app.refresh(); assert check() == [item]
    pet_app._cost_day = date(2000, 1, 1)
    assert [i.title for i in check()] == ["Cost check unavailable"]


def test_panel_stop_session_stops_and_says_so(pet_app, monkeypatch):
    stopped = []
    monkeypatch.setattr(pet_app, "_stop_async", stopped.append)
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "background", "id": "b1", "name": "alpha",
                                 "status": "busy"}], time.time())
    pet_app.panel.stop_session.emit("b1")
    assert stopped == ["b1"] and popup_title(pet_app.popup) == "Stopping alpha…" and pet_app.popup.remaining_ms() > 0


def test_more_chip_opens_inbox(pet_app):
    pet_app.popup.more_clicked.emit()
    assert pet_app.panel.isVisible()
