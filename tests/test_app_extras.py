import time
from datetime import date, datetime

import pytest
from PySide6.QtWidgets import QApplication

from conftest import post, wait_until
from petorch import app as app_mod
from petorch.digest import DigestTrigger
from petorch.reactions import Transient
from petorch.sessions import HookEvent


def pump(pred):
    return wait_until(lambda: (QApplication.processEvents(), pred())[1])


@pytest.fixture
def calm_app(pet_app):
    pet_app.transient = Transient()
    pet_app.refresh()
    return pet_app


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
