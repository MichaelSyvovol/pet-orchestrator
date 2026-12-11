import json
import logging
from dataclasses import replace
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMessageBox

from conftest import post, wait_until
from fakes import delta, init, result
from petorch import app as app_mod, costs
from petorch.approvals import ApprovalQueue
from petorch.dispatch import DispatchRequest
from petorch.orchestrator import TurnResult
from petorch.sessions import HookEvent, SessionTable


def test_badge_counts_inbox_items(pet_app):
    pet_app.table.apply_hook(HookEvent("StopFailure", "s1", "x", {}, 1.0))
    pet_app.refresh()
    assert pet_app.approvals.pending() == [] and pet_app.pet.sprite._badge == 1


def test_token_mismatch_shown_in_tray(pet_app):
    pet_app.refresh()
    assert app_mod.TOKEN_MISMATCH not in pet_app.tray.toolTip()
    assert post(pet_app.broker, "/h/wrong/Stop", {"session_id": "s1"}).status == 403
    pet_app.refresh()
    assert app_mod.TOKEN_MISMATCH in pet_app.tray.toolTip()
    assert post(pet_app.broker, f"/h/{pet_app.broker._token}/Stop", {"session_id": "s1", "cwd": "x"}).status == 200
    pet_app.refresh()
    assert app_mod.TOKEN_MISMATCH not in pet_app.tray.toolTip()


def test_poll_apply_passes_held_sessions():
    fake = SimpleNamespace(table=SessionTable(), approvals=ApprovalQueue(), _polling=True, _tg_auto=False, _down=False,
                           refresh=lambda: None)
    fake.table.apply_hook(HookEvent("PermissionRequest", "s1", "x", {}, 1.0))
    fake.approvals.create("s1", "Bash", {"command": "ls"})
    blocked = [{"sessionId": "s1", "kind": "interactive", "pid": 1, "state": "blocked"},
               {"sessionId": "s2", "kind": "interactive", "pid": 2, "state": "blocked"}]
    app_mod.PetApp._apply_poll(fake, blocked, None)
    assert fake.table.get("s1").status == "waiting-approval" and fake.table.get("s2").status == "blocked"
    assert fake._polling is False


def test_settings_and_window_pos_errors_reach_tray(pet_app, monkeypatch):
    pet_app.refresh()
    assert "scale" in pet_app.tray.toolTip()
    monkeypatch.setattr(app_mod, "save_window_pos", lambda path, pos: False)
    pet_app._moved(QPoint(5, 6))
    assert "window position" in pet_app.tray.toolTip()


def test_window_pos_saved_on_move(pet_app):
    pet_app._moved(QPoint(5, 6))
    assert json.loads(pet_app.config_path.read_text("utf-8"))["window_pos"] == [5, 6]


def test_log_file_rotates_in_data_dir(tmp_path):
    handler = app_mod.setup_logging(tmp_path / "data")
    try:
        logging.getLogger("petorch.test").warning("hello log")
        handler.flush()
        assert "hello log" in (tmp_path / "data" / "pet.log").read_text("utf-8")
        assert handler.maxBytes == 1024 * 1024 and handler.backupCount == 3
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


def test_first_launch_asks_threshold_and_saves(pet_app, app):
    app.processEvents()
    assert pet_app.settings.daily_cost_warn_usd == 7.5 and pet_app.chat_panel.send.isEnabled()
    assert json.loads(pet_app.config_path.read_text("utf-8"))["daily_cost_warn_usd"] == 7.5


def test_declined_threshold_disables_chat_until_set(pet_app, app, monkeypatch):
    monkeypatch.setattr(app_mod, "ask_threshold", lambda parent=None: None)
    app.processEvents()
    assert not pet_app.chat_panel.send.isEnabled() and pet_app.chat_panel.status.text() == "Set a daily cost warning first"
    pet_app.chat_panel.set_state(True, 0); pet_app._sync_chat(force=True)
    assert pet_app.chat_panel.status.text() == "Set a daily cost warning first"
    monkeypatch.setattr(app_mod, "ask_threshold", lambda parent=None: 3.0)
    pet_app.open_chat()
    assert pet_app.chat_panel.send.isEnabled() and pet_app.settings.daily_cost_warn_usd == 3.0


def test_dispatch_notice_cancel_and_overcap_flow(pet_app, tmp_path):
    (tmp_path / "work" / "p").mkdir(parents=True)
    r = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh(); assert pet_app.panel.item_count() == 1 and pet_app.bubble.title_text().startswith("Started ")
    pet_app._cancel(r.id); pet_app.refresh(); assert pet_app.dispatcher.notices() == []
    pet_app.settings = replace(pet_app.settings, worker_cap=0)
    o = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh(); assert pet_app.bubble.has_buttons()
    pet_app._decide(o.id, "accept"); assert wait_until(lambda: len(pet_app.launched) == 2)


def test_pause_tray_and_tag(pet_app):
    pet_app.tray.pause_action.setChecked(True); pet_app.refresh()
    assert pet_app.broker.paused and pet_app.pet.sprite._tag == "Paused" and "Paused" in pet_app.tray.toolTip()
    pet_app.broker.set_paused(False, "cli"); pet_app.refresh(); assert not pet_app.tray.pause_action.isChecked()


def test_chat_turn_streams_and_hides_orchestrator(pet_app, app):
    pet_app.runner.script = [[init("orch-1", "m"), delta("Hi"), result(True, "Hi", "orch-1")]]
    pet_app.chat_panel.input.setText("hello"); pet_app.chat_panel.send.click()
    assert wait_until(lambda: (app.processEvents(), "Pet: Hi" in pet_app.chat_panel.log.toPlainText())[1])
    post(pet_app.broker, f"/h/{pet_app.broker._token}/UserPromptSubmit", {"session_id": "orch-1", "cwd": "x"})
    assert pet_app.table.get("orch-1") is None


def test_chat_gets_orchestrator_token_only_in_child_env(pet_app, app):
    pet_app.runner.script = [[init("orch-1", "m"), result(True, "", "orch-1")]]
    pet_app.chat.submit("hi")
    assert wait_until(lambda: (app.processEvents(), not pet_app.chat.busy)[1])
    env_ok = pet_app.runner.envs[0]["PETORCH_TOKEN"] == pet_app.broker.orchestrator_token
    assert env_ok and "PETORCH_TOKEN" not in __import__("os").environ


def test_hotkey_opens_chat_and_tg_not_started_by_default(pet_app):
    assert pet_app.hotkeys == [pet_app.open_chat]
    pet_app.open_chat(); assert pet_app.chat_panel.isVisible() and pet_app.tg_launched == []


def test_telegram_needs_confirmation_and_gets_telegram_token(pet_app, monkeypatch):
    answers = [QMessageBox.No, QMessageBox.Yes]
    monkeypatch.setattr(app_mod.QMessageBox, "question", lambda *a, **k: answers.pop(0))
    pet_app.tray.tg_action.trigger(); assert pet_app.tg_launched == []
    pet_app.tray.tg_action.trigger()
    [(model, kw)] = pet_app.tg_launched
    tok_ok = kw["token"] == pet_app.broker.telegram_token
    assert model == pet_app.settings.orchestrator_model and tok_ok


def test_telegram_inbound_starts_without_asking_after_first_poll(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod.QMessageBox, "question", lambda *a, **k: 1 / 0)
    pet_app.settings = replace(pet_app.settings, telegram_inbound=True, daily_cost_warn_usd=5.0)
    pet_app._tg_auto = True
    pet_app._apply_poll([{"sessionId": "t1", "kind": "background", "id": "b1", "name": "orchestrator-tg",
                          "status": "idle"}], None)
    assert pet_app.tg_launched == []
    pet_app._tg_auto = True
    pet_app._apply_poll([], None); pet_app._apply_poll([], None)
    assert len(pet_app.tg_launched) == 1


def test_alerts_respect_setting_and_quiet(pet_app):
    pet_app.alerts.send("stale", "x")
    pet_app.set_quiet(True); pet_app.alerts.send("stale", "y")
    assert pet_app.alerts.send("approval", "z", "r1")
    pet_app.set_quiet(False); pet_app.settings = replace(pet_app.settings, telegram_alerts=False)
    assert not pet_app.alerts.send("approval", "q", "r2")
    assert [t.split("\n")[0] for t in pet_app.sent_texts] == ["x", "z"]


def test_shutdown_closes_chat(pet_app, monkeypatch):
    closed = []
    monkeypatch.setattr(pet_app.chat, "close", lambda: closed.append(True))
    pet_app.shutdown(); assert closed == [True]


def test_chat_result_after_shutdown_does_not_reshow_panel(pet_app, app):
    pet_app.shutdown()
    pet_app.bridge.chat_done.emit(TurnResult(False, "", "", False, "chat closed", None)); app.processEvents()
    assert not pet_app.chat_panel.isVisible() and "chat closed" not in pet_app.chat_panel.log.toPlainText()


def test_telegram_confirm_cannot_start_twice(pet_app, monkeypatch):
    asked = []

    def question(*a, **k):
        asked.append(1); pet_app.refresh(); pet_app.tray.tg_action.trigger()
        return QMessageBox.Yes

    monkeypatch.setattr(app_mod.QMessageBox, "question", question)
    pet_app.tray.tg_action.trigger(); pet_app.tray.tg_action.trigger(); pet_app.refresh()
    assert asked == [1] and len(pet_app.tg_launched) == 1
    assert not pet_app.tray.tg_action.isEnabled() and pet_app.tray.tg_action.text() == "Telegram chat: starting…"
    pet_app._apply_poll([{"sessionId": "t1", "kind": "background", "id": "b1", "name": "orchestrator-tg",
                          "status": "idle"}], None)
    assert pet_app.tray.tg_action.text() == "Telegram chat: running" and pet_app._tg_since is None


def test_telegram_launch_failure_reenables(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod.QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(app_mod, "tg_launch", lambda model, **kw: False)
    pet_app.tray.tg_action.trigger()
    assert pet_app.tray.tg_action.isEnabled() and "Could not start the Telegram chat" in pet_app.notice.text()


def test_failed_overcap_decision_notifies_and_reenables(pet_app, app, tmp_path):
    (tmp_path / "work" / "p").mkdir(parents=True)
    pet_app.settings = replace(pet_app.settings, worker_cap=0)
    o = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh()
    assert wait_until(lambda: (app.processEvents(), pet_app.bubble.accept_button().isEnabled())[1])
    pet_app.broker.set_paused(True, "cli")
    pet_app.bubble.accept_button().click(); assert not pet_app.bubble.accept_button().isEnabled()
    assert wait_until(lambda: (app.processEvents(), pet_app.notice.isVisible())[1])
    assert f"Could not accept #{o.id}" in pet_app.notice.text() and pet_app.bubble.accept_button().isEnabled()
    assert pet_app.launched == [] and pet_app.dispatcher.overcaps()


def test_cost_warning_reaches_inbox_and_telegram(pet_app, monkeypatch, app):
    monkeypatch.setattr(costs, "today_total_usd", lambda: 12.0)
    app.processEvents()
    pet_app.check_cost()
    assert wait_until(lambda: (app.processEvents(), any(i.kind == "cost" for i in pet_app.current_items()))[1])
    assert wait_until(lambda: any("Today's estimated cost $12.00 passed your $7.50 warning" in t for t in pet_app.sent_texts))


def test_cost_warning_in_quiet_mode_only_sets_inbox_item(pet_app, monkeypatch, app):
    shown = []
    monkeypatch.setattr(pet_app.tray, "showMessage", lambda *a: shown.append(a))
    monkeypatch.setattr(costs, "today_total_usd", lambda: 12.0)
    app.processEvents()
    pet_app.set_quiet(True)
    pet_app.check_cost()
    assert wait_until(lambda: (app.processEvents(), pet_app.cost_item is not None)[1])
    assert wait_until(lambda: not pet_app._cost_checking)
    app.processEvents()
    assert any(i.kind == "cost" for i in pet_app.current_items())
    assert shown == [] and not any("estimated cost" in t for t in pet_app.sent_texts)
