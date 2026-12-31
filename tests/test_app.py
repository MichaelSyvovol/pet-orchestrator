import json
import logging
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMessageBox

from conftest import popup_title, post, wait_until
from fakes import delta, init, result
from petorch import app as app_mod, costs, pets
from petorch.approvals import ApprovalQueue
from petorch.dispatch import DispatchRequest
from petorch.digest import DigestTrigger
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


def test_chat_enabled_without_cost_setting(pet_app, app):
    pet_app.settings = replace(pet_app.settings, daily_cost_warn_usd=None)
    assert not hasattr(app_mod, "NEED_COST") and not hasattr(pet_app, "ask_cost")
    pet_app.open_chat(); pet_app._sync_chat(force=True); app.processEvents()
    assert pet_app.chat_panel.send.isEnabled() and "cost" not in pet_app.chat_panel.status.text()


def test_dispatch_notice_cancel_and_overcap_flow(pet_app, tmp_path):
    (tmp_path / "work" / "p").mkdir(parents=True)
    r = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh(); assert pet_app.panel.item_count() == 1 and pet_app.popup.title_text().startswith("Started ")
    pet_app._cancel(r.id); pet_app.refresh(); assert pet_app.dispatcher.notices() == []
    pet_app.settings = replace(pet_app.settings, worker_cap=0)
    o = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh(); assert pet_app.popup.accept_button() is not None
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
    pet_app.settings = replace(pet_app.settings, telegram_inbound=True, daily_cost_warn_usd=None)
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
    assert pet_app.tray.tg_action.isEnabled() and "Could not start the Telegram chat" in popup_title(pet_app.popup)


def test_failed_overcap_decision_notifies_and_reenables(pet_app, app, tmp_path):
    (tmp_path / "work" / "p").mkdir(parents=True)
    pet_app.settings = replace(pet_app.settings, worker_cap=0)
    o = pet_app.dispatcher.dispatch(DispatchRequest("t", "haiku", str(tmp_path / "work" / "p"), "r"))
    pet_app.refresh()
    assert wait_until(lambda: (app.processEvents(), pet_app.popup.accept_button().isEnabled())[1])
    pet_app.broker.set_paused(True, "cli")
    pet_app.popup.accept_button().click(); assert not pet_app.popup.accept_button().isEnabled()
    assert wait_until(lambda: (app.processEvents(), f"Could not accept #{o.id}" in popup_title(pet_app.popup))[1])
    assert pet_app.popup.isVisible() and pet_app.popup.remaining_ms() == -1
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
    assert pet_app.popup.current() is None


# --- focus-aware popups ---

def _approval(pet_app, sid="s2", command="git push"):
    pet_app.approvals.create(sid, "Bash", {"command": command})
    pet_app.refresh()


def test_no_popup_while_vscode_focused(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
    _approval(pet_app)
    assert pet_app.popup.current() is None and pet_app.pet.sprite._badge == 1


def test_popup_after_leaving_quiet_app(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
    _approval(pet_app)
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
    pet_app._focus_tick()
    assert pet_app.popup.current() is not None and pet_app.popup.current().kind == "approval"


def test_focus_switch_hides_popup(pet_app, monkeypatch):
    _approval(pet_app)
    assert pet_app.popup.current() is not None
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "WindowsTerminal.exe")
    pet_app._focus_tick()
    assert not pet_app.popup.isVisible()


def test_hidden_approval_returns_after_leaving_quiet_app(pet_app, monkeypatch):
    _approval(pet_app)
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "WindowsTerminal.exe")
    pet_app._focus_tick()
    assert not pet_app.popup.isVisible()
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
    pet_app._focus_tick()
    assert pet_app.popup.current() is not None and pet_app.popup.current().kind == "approval"


def _digest(pet_app, monkeypatch):
    monkeypatch.setattr(pet_app, "_alert", lambda kind, text: None)
    pet_app.digest = DigestTrigger(lambda: 0.0, clock=lambda: datetime(2026, 12, 10, 8, 0))
    pet_app._digest_tick()


def test_digest_after_leaving_quiet_app(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
    _digest(pet_app, monkeypatch)
    assert not pet_app.popup.isVisible()
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
    pet_app._focus_tick()
    assert pet_app.popup.isVisible() and popup_title(pet_app.popup) == "Good morning"


def test_no_popup_while_owner_idle(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "idle_seconds", lambda: 60.0)
    _approval(pet_app)
    pet_app._show_message(["Stopping w1…"])
    assert not pet_app.popup.isVisible() and pet_app.pet.sprite._badge == 1


def test_approval_from_idle_pops_when_owner_returns(pet_app, monkeypatch):
    idle = [600.0]
    monkeypatch.setattr(app_mod, "idle_seconds", lambda: idle[0])
    _approval(pet_app)
    assert not pet_app.popup.isVisible()
    idle[0] = 1.0
    pet_app._focus_tick()
    assert pet_app.popup.current() is not None and pet_app.popup.current().kind == "approval"


def test_idle_hides_popup_and_only_the_approval_returns(pet_app, monkeypatch):
    idle = [0.0]
    monkeypatch.setattr(app_mod, "idle_seconds", lambda: idle[0])
    pet_app.table.apply_hook(HookEvent("StopFailure", "s1", "x", {}, time.time()))
    pet_app.refresh()
    assert pet_app.popup.current().kind == "failed"
    idle[0] = 90.0
    pet_app._focus_tick()
    idle[0] = 0.0
    pet_app._focus_tick()
    assert not pet_app.popup.isVisible()
    _approval(pet_app)
    idle[0] = 90.0
    pet_app._focus_tick()
    assert not pet_app.popup.isVisible()
    idle[0] = 0.0
    pet_app._focus_tick()
    assert pet_app.popup.current().kind == "approval"


def test_message_cap_evicts_transient_before_sticky(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
    pet_app._show_message(["Could not start voice typing."], sticky=True)
    for text in ("one", "two", "three"):
        pet_app._show_message([text])
    assert [m[0][0] for m in pet_app._pending_msgs] == ["Could not start voice typing.", "two", "three"]
    for text in ("e2", "e3", "e4"):
        pet_app._show_message([text], sticky=True)
    assert [m[0][0] for m in pet_app._pending_msgs] == ["e2", "e3", "e4"]


def test_gate_brings_back_only_sticky_messages(pet_app, monkeypatch):
    for sticky, text in ((False, "Stopping w1…"), (True, "Could not start voice typing.")):
        pet_app._show_message([text], sticky=sticky)
        assert popup_title(pet_app.popup) == text
        monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
        pet_app._focus_tick()
        assert not pet_app.popup.isVisible()
        monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
        pet_app._focus_tick()
        assert pet_app.popup.isVisible() == sticky


def test_tg_autostart_error_survives_quiet_app(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "Code.exe")
    monkeypatch.setattr(app_mod, "tg_launch", lambda model, **kw: False)
    pet_app._launch_telegram()
    assert not pet_app.popup.isVisible()
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
    pet_app._focus_tick()
    assert "Could not start the Telegram chat" in popup_title(pet_app.popup) and pet_app.popup.remaining_ms() == -1


def test_message_waits_for_approval_then_shows(pet_app, monkeypatch):
    _approval(pet_app)
    _digest(pet_app, monkeypatch)
    assert pet_app.popup.current() is not None and pet_app.popup.current().kind == "approval"
    [a] = pet_app.approvals.pending()
    pet_app.approvals.decide(a.request_id, "accept", by="cli")
    pet_app.refresh()
    assert pet_app.popup.isVisible() and popup_title(pet_app.popup) == "Good morning"


def test_approval_replaces_sticky_error_then_error_returns(pet_app):
    pet_app._show_message(["Could not start voice typing."], sticky=True)
    assert "Could not start voice" in popup_title(pet_app.popup)
    _approval(pet_app)
    assert pet_app.popup.current() is not None and pet_app.popup.current().kind == "approval"
    [a] = pet_app.approvals.pending()
    pet_app.approvals.decide(a.request_id, "accept", by="cli")
    pet_app.refresh()
    assert pet_app.popup.current() is None and "Could not start voice" in popup_title(pet_app.popup)
    assert pet_app.popup.remaining_ms() == -1


def test_failed_pet_save_is_reported_and_not_applied(pet_app, monkeypatch, tmp_path, fixtures):
    root, before = tmp_path / "pets", pet_app.settings
    (root / "fox").mkdir(parents=True)
    (root / "fox" / "pet_request.json").write_text((fixtures / "pet_request.json").read_text("utf-8"), "utf-8")
    (root / "fox" / "spritesheet-extended.png").write_bytes(b"")
    monkeypatch.setattr(pets, "PETS_DIR", root)
    monkeypatch.setattr(app_mod, "save_setting", lambda *a: False)
    pet_app._choose_pet("fox")
    assert "Could not save the pet choice" in popup_title(pet_app.popup) and pet_app.popup.remaining_ms() == -1
    assert pet_app.settings == before


def test_resolved_approval_closes_popup(pet_app):
    _approval(pet_app)
    [a] = pet_app.approvals.pending()
    assert pet_app.popup.current() is not None
    pet_app.approvals.decide(a.request_id, "accept", by="cli")
    pet_app.refresh()
    assert not pet_app.popup.isVisible()


def test_badge_counts_needs_you_only(pet_app):
    for status in ("busy", "idle"):
        pet_app.table.apply_agents([{"sessionId": "s9", "kind": "interactive", "pid": 9, "status": status}],
                                   time.time())
        pet_app.refresh()
    assert any(i.kind == "finished" for i in pet_app.current_items()) and pet_app.pet.sprite._badge == 0
    _approval(pet_app)
    assert pet_app.pet.sprite._badge == 1


def test_old_blocked_session_does_not_pop(pet_app):
    pet_app.table.apply_agents([{"sessionId": "s1", "kind": "interactive", "pid": 1, "state": "blocked"}], 1.0)
    pet_app.refresh()
    assert any(i.kind == "blocked" for i in pet_app.current_items())
    assert pet_app.popup.current() is None and pet_app.pet.sprite._badge == 0 and pet_app.panel.item_count() == 0


def test_blocked_times_are_kept_in_the_data_dir(pet_app, tmp_path):
    pet_app._apply_poll([{"sessionId": "s1", "kind": "interactive", "pid": 1, "state": "blocked"}], None)
    stored = json.loads((tmp_path / "local" / "pet-orchestrator" / "blocked.json").read_text("utf-8"))
    assert list(stored) == ["s1"]


def test_dismiss_from_panel_hides_item(pet_app):
    pet_app.table.apply_hook(HookEvent("StopFailure", "s1", "x", {}, time.time()))
    pet_app.refresh()
    [item] = [i for i in pet_app.current_items() if i.kind == "failed"]
    assert pet_app.panel.item_count() == 1 and pet_app.pet.sprite._badge == 1
    pet_app.panel.dismissed.emit(item)
    assert pet_app.panel.item_count() == 0 and pet_app.pet.sprite._badge == 0
    assert pet_app.popup.current() is None


def test_cost_warning_is_one_update_popup_not_tray_message(pet_app, monkeypatch):
    shown = []
    monkeypatch.setattr(pet_app.tray, "showMessage", lambda *a: shown.append(a))
    pet_app._cost_warned(12.0, 7.5)
    assert shown == [] and pet_app.popup.current().kind == "cost"
    pet_app.popup.hide_now(); pet_app.refresh()
    assert pet_app.popup.current() is None and pet_app.pet.sprite._badge == 0


def test_error_messages_are_sticky(pet_app, monkeypatch):
    monkeypatch.setattr(app_mod.QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(app_mod, "tg_launch", lambda model, **kw: False)
    pet_app._paw_choice("dictate")
    assert popup_title(pet_app.popup) == "Voice typing opened" and pet_app.popup.remaining_ms() > 0
    pet_app.tray.tg_action.trigger()
    assert "Could not start the Telegram chat" in popup_title(pet_app.popup) and pet_app.popup.remaining_ms() == -1
    pet_app._paw_choice("dictate")  # a transient message waits behind a sticky error
    assert "Could not start the Telegram chat" in popup_title(pet_app.popup)


def test_pet_menu_names_come_from_pet_request(pet_app, monkeypatch, tmp_path, fixtures):
    root, meta = tmp_path / "pets", json.loads((fixtures / "pet_request.json").read_text("utf-8"))
    for pid, name in (("robot", "Robot Buddy"), ("fox", None)):
        (root / pid).mkdir(parents=True)
        (root / pid / "pet_request.json").write_text(json.dumps({**meta, **({"display_name": name} if name else {})}), "utf-8")
        (root / pid / "spritesheet-extended.png").write_bytes(b"")
    monkeypatch.setattr(pets, "PETS_DIR", root)
    pet_app._refresh_pet_menu()
    assert [a.text() for a in pet_app.tray.pet_menu.actions()] == ["fox", "Robot Buddy", "Custom (from config)"]


CUSTOM = "Custom (from config)"


def _raw(pet_app) -> dict:
    return json.loads(pet_app.config_path.read_text("utf-8"))


def _pet_actions(pet_app) -> dict:
    pet_app._refresh_pet_menu()
    return {a.text(): a for a in pet_app.tray.pet_menu.actions()}


def _custom_pet(pet_app, tmp_path) -> Path:
    mine = tmp_path / "mine"
    mine.mkdir()
    for f in ("pet_request.json", "spritesheet-extended.png"):
        (mine / f).write_bytes((pets.PETS_DIR / "robot" / f).read_bytes())
    pet_app.config_path.write_text(json.dumps({**_raw(pet_app), "pet_meta": str(mine / "pet_request.json"),
                                               "pet_sheet": str(mine / "spritesheet-extended.png")}), "utf-8")
    return mine


def test_choosing_a_bundled_pet_saves_only_the_pet_key(pet_app, tmp_path):
    _custom_pet(pet_app, tmp_path)
    before = _raw(pet_app)
    acts = _pet_actions(pet_app)
    assert list(acts) == ["Whisk", "Rotor", "Sir Bit", "Pip", "Rivet", "Runa", "Skadi", CUSTOM] and acts[CUSTOM].isChecked() and acts[CUSTOM].isEnabled()
    acts["Pip"].trigger()
    assert _raw(pet_app) == {**before, "pet": "pineapple"}
    assert pet_app.settings.pet == "pineapple" and pet_app.settings.pet_meta == pets.paths("pineapple")[0]
    acts = _pet_actions(pet_app)
    assert acts["Pip"].isChecked() and not acts[CUSTOM].isChecked()


def test_custom_entry_restores_config_paths(pet_app, tmp_path):
    mine = _custom_pet(pet_app, tmp_path)
    _pet_actions(pet_app)["Rivet"].trigger()
    assert pet_app.settings.pet_meta == pets.paths("robot")[0] and pet_app.settings.extra_meta is not None
    _pet_actions(pet_app)[CUSTOM].trigger()
    s = pet_app.settings
    assert _raw(pet_app)["pet"] is None and s.pet is None
    assert (s.pet_meta, s.pet_sheet, s.extra_meta, s.extra_sheet) == (
        mine / "pet_request.json", mine / "spritesheet-extended.png", None, None)
    assert _pet_actions(pet_app)[CUSTOM].isChecked()


def test_size_menu_saves_scale_and_keeps_bottom_centre(pet_app):
    acts = {a.text(): a for a in pet_app.tray.size_menu.actions()}
    assert list(acts) == ["100%", "125%", "150%", "175%", "200%"] and acts["100%"].isChecked()
    pet_app.pet.move(300, 400)
    old = pet_app.pet.geometry()
    acts["200%"].trigger()
    new = pet_app.pet.geometry()
    assert pet_app.settings.scale == 1.0 and _raw(pet_app)["scale"] == 1.0
    assert pet_app.pet.sprite.size().toTuple() == (192, 208)
    assert new.y() + new.height() == old.y() + old.height() and abs(new.center().x() - old.center().x()) <= 1
    assert _raw(pet_app)["window_pos"] == [new.x(), new.y()]
    assert [a.text() for a in pet_app.tray.size_menu.actions() if a.isChecked()] == ["200%"]


def test_custom_entry_hidden_without_custom_paths(pet_app):
    pet_app.config_path.write_text(json.dumps({"port": 0}), "utf-8")
    assert list(_pet_actions(pet_app)) == ["Whisk", "Rotor", "Sir Bit", "Pip", "Rivet", "Runa", "Skadi"]
    robot = pets.paths("robot")
    pet_app.config_path.write_text(json.dumps({"pet_meta": str(robot[0]), "pet_sheet": str(robot[1])}), "utf-8")
    assert CUSTOM not in _pet_actions(pet_app)
