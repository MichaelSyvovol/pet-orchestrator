import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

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
                                                  "pet_sheet": str(tmp_path / "none.png")}), "utf-8")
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
