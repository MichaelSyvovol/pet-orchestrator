from datetime import date
from pathlib import Path

from petorch.ui import chat_panel
from petorch.ui.chat_panel import ChatPanel


def test_open_with_draft_and_good_cwd(app, monkeypatch):
    monkeypatch.setattr(chat_panel, "resolve_cwd", lambda p: Path(r"D:\work\proj"))
    p = ChatPanel(); got = []; p.submitted.connect(got.append)
    p.open("fix the gate", Path(r"D:\work\proj"))
    assert p.input.text() == "fix the gate" and p.status.text() == r"Folder: D:\work\proj"
    p.send.click()
    assert got == [r"[folder: D:\work\proj] fix the gate"] and p.input.text() == "" and p.cwd is None
    assert "You: fix the gate" in p.log.toPlainText()


def test_open_with_blocked_cwd_refuses(app):
    p = ChatPanel(); p.open(cwd=Path(r"C:\work\old"))
    assert p.cwd is None and p.status.text() == r"refused: C:\work is off limits"


def test_empty_and_disabled_send_nothing(app):
    p = ChatPanel(); got = []; p.submitted.connect(got.append)
    p.input.setText("   "); p.send.click()
    p.set_enabled(False, "Set a daily cost warning first"); p.input.setText("hi"); p.send.click()
    assert got == [] and p.status.text() == "Set a daily cost warning first" and not p.send.isEnabled()


def test_streamed_reply_plain_text_and_roll_day(app):
    p = ChatPanel(); p.roll_day(date(2026, 12, 11))
    for c in ("<b>Hel", "lo</b>"): p.append_reply(c)
    p.end_reply(); assert p.log.toPlainText().endswith("Pet: <b>Hello</b>")
    p.append_reply("x"); p.end_reply("turn timed out after 900 s"); assert "(error: turn timed out after 900 s)" in p.log.toPlainText()
    p.roll_day(date(2026, 12, 11)); assert p.log.toPlainText()
    p.roll_day(date(2026, 12, 12)); assert p.log.toPlainText() == ""


def test_state_and_badge(app):
    p = ChatPanel(); p.set_state(True, 2); assert p.status.text() == "Thinking… (2 queued)"
    p.set_state(False, 0); assert p.status.text() == ""
    p.set_badge("fable", True); assert p.badge.text() == "Opus (fallback)"
    p.set_badge("fable", False); assert p.badge.text() == "Orchestrator · fable"


def test_roll_day_waits_for_reply_end(app):
    p = ChatPanel(); p.roll_day(date(2026, 12, 11))
    p.set_state(True, 0); p.append_reply("Hel")
    p.roll_day(date(2026, 12, 12)); p.append_reply("lo"); p.end_reply()
    p.roll_day(date(2026, 12, 12)); assert "Pet: Hello" in p.log.toPlainText()
    p.set_state(False, 0); p.roll_day(date(2026, 12, 12)); assert p.log.toPlainText() == ""
