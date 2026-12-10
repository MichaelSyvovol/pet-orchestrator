import json
import logging
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt

from conftest import post
from petorch import app as app_mod
from petorch.approvals import ApprovalQueue
from petorch.sessions import HookEvent, SessionTable


@pytest.fixture
def pet_app(app, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    cfg = tmp_path / "roaming" / "pet-orchestrator"
    cfg.mkdir(parents=True)
    (cfg / "config.json").write_text(json.dumps({"port": 0, "pet_meta": str(tmp_path / "none.json"),
                                                  "pet_sheet": str(tmp_path / "none.png"), "scale": 99}), "utf-8")
    monkeypatch.setattr(app_mod, "register_hotkey", lambda spec, cb: True)
    monkeypatch.setattr(app_mod, "read_agents", lambda: [])
    a = app_mod.PetApp(app)
    yield a
    a.timer.stop()
    a.shutdown()
    for w in (a.pet, a.bubble, a.panel):
        w.hide()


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
    fake = SimpleNamespace(table=SessionTable(), approvals=ApprovalQueue(), _polling=True, refresh=lambda: None)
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
