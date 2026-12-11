import time

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

from petorch.inbox import InboxItem
from petorch.sessions import Session
from petorch.ui.bubble import Bubble, ItemView, age_text
from petorch.ui.inbox_panel import InboxPanel


def _wait_for(pred, ms: int) -> bool:
    end = time.monotonic() + ms / 1000
    while not pred() and time.monotonic() < end:
        QTest.qWait(10)
    return pred()


def _bg(sid="s1", name="n1", cwd=r"D:\work\apps\pet", bg="b1", status="busy", at=0.0, resumed=False):
    return Session(sid, name, cwd, "background", None, bg, status, at, "", resumed)


# --- Inbox: groups, ordering, cards ---

def test_groups_needs_you_and_updates(app):
    p = InboxPanel(clock=lambda: 100.0, guard_ms=0)
    p.set_items([InboxItem("finished", "a", "fin", "", 9), InboxItem("cost", "", "cost", "", 8),
                 InboxItem("failed", "b", "boom", "", 7), InboxItem("approval", "c", "appr", "", 1, "r")])
    assert p.group_titles() == ["Needs you", "Updates"]
    assert [p.row_text(i) for i in range(p.item_count())] == ["appr", "boom", "cost", "fin"]
    p.set_items([InboxItem("finished", "a", "fin", "", 9)])
    assert p.group_titles() == ["Updates"]
    p.set_items([InboxItem("blocked", "a", "stuck", "", 99)])
    assert p.group_titles() == ["Needs you"]


def test_old_blocked_not_listed(app):
    p = InboxPanel(guard_ms=0)
    old, fresh = InboxItem("blocked", "a", "old", "", 0.0), InboxItem("blocked", "b", "fresh", "", 3 * 3600 - 60)
    p.set_items([old, fresh], now=3 * 3600, blocked_quiet_hours=2)
    assert p.item_count() == 1 and p.row_text(0) == "fresh"
    p.set_items([old, fresh], now=3 * 3600, blocked_quiet_hours=4)
    assert p.item_count() == 2


def test_set_items_keeps_one_argument_callers(app):
    p = InboxPanel(clock=lambda: 3 * 3600, guard_ms=0)
    p.set_items([InboxItem("blocked", "a", "old", "", 0.0), InboxItem("blocked", "b", "fresh", "", 3 * 3600)])
    assert [p.row_text(i) for i in range(p.item_count())] == ["fresh"]


def test_dismiss_emits_item(app):
    item = InboxItem("failed", "s1", "boom", "", 1.0)
    p = InboxPanel(guard_ms=0)
    got = []
    p.dismissed.connect(got.append)
    p.set_items([item])
    btn = p.dismiss_button(0)
    assert btn.accessibleName() == "Dismiss: boom" and btn.focusPolicy() != Qt.NoFocus
    btn.click()
    assert got == [item]


def test_secondary_line_uses_relative_path(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("failed", "s1", "a", "boom", 2.0, folder=r"D:\work\apps\pet-orchestrator"),
                 InboxItem("failed", "s2", "b", "boom", 1.0, folder=r"D:\work"),
                 InboxItem("failed", "s3", "c", "", 0.5, folder=r"C:\elsewhere")])
    assert [p.secondary_text(i) for i in range(3)] == [r"apps\pet-orchestrator · boom", "boom", r"C:\elsewhere"]


def test_empty_state_text(app):
    p = InboxPanel(guard_ms=0)
    assert p.empty.text() == "Nothing needs you right now" and not p.empty.isHidden()
    assert p.group_titles() == []
    p.set_items([InboxItem("failed", "s1", "n", "", 1.0)])
    assert p.empty.isHidden() and p.item_count() == 1
    p.set_items([])
    assert not p.empty.isHidden() and p.item_count() == 0


def test_tab_counts_in_header(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("failed", "s1", "n", "", 1.0), InboxItem("finished", "s2", "m", "", 2.0)])
    p.set_sessions([_bg()])
    assert p.tab_texts() == ("Inbox · 2", "Sessions · 1")
    assert p.current_tab() == "inbox"
    p.show_tab("sessions")
    assert p.current_tab() == "sessions"
    p.show_tab("inbox")
    assert p.current_tab() == "inbox"


def test_window_size_tool_flag_scrolls_and_esc_hides(app):
    p = InboxPanel(guard_ms=0)
    assert (p.width(), p.height()) == (380, 520) and p.windowFlags() & Qt.Tool
    assert len(p.findChildren(QScrollArea)) == 2
    p.show()
    QTest.keyClick(p, Qt.Key_Escape)
    assert not p.isVisible()


def test_repeated_set_replaces_rows(app):
    p = InboxPanel()
    p.set_items([InboxItem("failed", "a", "one", "", 1), InboxItem("failed", "b", "two", "", 2)])
    p.set_items([InboxItem("failed", "c", "three", "", 3)])
    assert p.item_count() == 1 and p.row_text(0) == "three"
    p.set_sessions([_bg("s1", "n1")] * 2)
    p.set_sessions([_bg("s2", "n2")])
    assert p.session_count() == 1 and p.session_texts(0)[0] == "n2"


def test_panel_orders_approvals_oldest_first(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "a", "second", "", 2.0, "r2"), InboxItem("approval", "b", "first", "", 1.0, "r1"),
                 InboxItem("approval", "c", "third", "", 3.0, "r3")])
    assert [p.row_text(i) for i in range(3)] == ["first", "second", "third"]


def test_html_not_rendered(app):
    p = InboxPanel()
    p.set_items([InboxItem("failed", "a", "<b>x</b>", "", 1)])
    assert p.row_text(0) == "<b>x</b>" and p._item_rows[0].title.textFormat() == Qt.PlainText


def test_long_title_elided_with_plain_tooltip(app):
    title = "<b>boom</b> " + " ".join(f"arg{i}" for i in range(60))
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("failed", "s1", title, "", 1.0)])
    p.show()
    QApplication.processEvents()
    try:
        label = p._item_rows[0].title
        assert p.row_text(0) == title and label.text().endswith("…") and "\n" not in label.text()
        doc = QTextDocument()
        doc.setHtml(label.toolTip())
        assert doc.toPlainText() == title
    finally:
        p.hide()


def test_long_command_fully_visible_on_approval_card(app):
    cmd = " ".join(f"arg{i}" for i in range(60))
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "s1", cmd, "", 1.0, "r1"), InboxItem("overcap", "", cmd, "", 2.0, "w1")])
    p.show()
    QApplication.processEvents()
    try:
        for i in range(2):
            lines = p._item_rows[i].title.text().split("\n")
            assert len(lines) == 4 and lines[-1].endswith("…")
            assert cmd.replace(" ", "").startswith("".join(lines).replace(" ", "").rstrip("…"))
            assert len("".join(lines[:3])) > 2 * len(lines[3])
            assert p._item_rows[i].title.toolTip()
    finally:
        p.hide()


def test_inbox_row_click_and_buttons(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "a", "t", "", 1, "r1")])
    seen = []
    p.open_session.connect(seen.append)
    p.click_item_row(0)
    assert seen == ["a"]
    d = []
    p.decided.connect(lambda r, x: d.append((r, x)))
    assert p.accept_button(0).accessibleName() == "Accept: t"
    p.skip_button(0).click()
    p.accept_button(0).click()
    assert d == [("r1", "skip")] and not p.accept_button(0).isEnabled()


def test_buttons_held_after_rows_change(app):
    a = InboxItem("approval", "s1", "t", "", 1.0, "r1")
    p = InboxPanel(clock=lambda: 100.0)
    p.set_items([a])
    assert not p.accept_button(0).isEnabled() and not p.skip_button(0).isEnabled()
    assert _wait_for(lambda: p.accept_button(0).isEnabled(), 5000)
    p.set_items([a])
    assert p.accept_button(0).isEnabled()
    p.set_items([a, InboxItem("failed", "s2", "f", "", 2.0)])
    assert not p.accept_button(0).isEnabled()


def test_decided_row_stays_disabled_after_hold(app):
    p = InboxPanel(clock=lambda: 100.0, guard_ms=0)
    p.set_items([InboxItem("approval", "s1", "t", "", 1.0, "r1")])
    p.skip_button(0).click()
    p._item_rows[0]._release()
    assert not p.accept_button(0).isEnabled()


def test_actions_per_kind_forward_signals(app):
    p = InboxPanel(guard_ms=0)
    got = []
    p.cancelled.connect(lambda x: got.append(("cancel", x)))
    p.check_status.connect(lambda x: got.append(("check", x)))
    p.open_session.connect(lambda x: got.append(("open", x)))
    p.set_items([InboxItem("dispatched", "", "w", "", 1.0, "w1"),
                 InboxItem("stale", "s1", "alpha", "busy", 2.0, background=True),
                 InboxItem("stale", "s2", "beta", "busy", 3.0),
                 InboxItem("cost", "", "Cost", "", 4.0)])
    rows = {p.row_text(i): p._item_rows[i] for i in range(4)}
    assert rows["w"].accept is None and rows["Cost"].open is None and rows["beta"].check is None
    rows["w"].cancel.click()
    rows["w"].cancel.click()
    rows["alpha"].check.click()
    rows["alpha"].open.click()
    assert got == [("cancel", "w1"), ("check", "s1"), ("open", "s1")] and not rows["alpha"].check.isEnabled()


def test_unbroken_text_keeps_buttons_inside_the_viewport(app):
    cmd = "x" * 600
    path = "D:\\projects\\pet-orchestrator\\src\\petorch\\ui\\inbox_x.py"
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "s1", cmd, "", 1.0, "r1"), InboxItem("approval", "s2", path, path, 2.0, "r2")])
    p.show()
    QApplication.processEvents()
    try:
        viewport = p._inbox.parentWidget()
        for i in range(2):
            for btn in (p.accept_button(i), p.dismiss_button(i)):
                assert 0 < btn.mapTo(viewport, QPoint(btn.width(), 0)).x() <= viewport.width()
    finally:
        p.hide()


def test_panel_buttons_take_tab_focus(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "s1", "t", "", 1.0, "r1"), InboxItem("failed", "s2", "f", "", 2.0)])
    p.set_sessions([_bg()])
    buttons = [p.accept_button(0), p.skip_button(0), p._item_rows[1].open, p.dismiss_button(1), p.stop_button(0)]
    assert all(b.focusPolicy() & Qt.TabFocus for b in buttons)


# --- Sessions ---

def test_resumed_mark_html_literal_and_relative_path(app):
    p = InboxPanel()
    p.set_sessions([_bg(name="<i>n</i>", cwd="<b>c</b>", resumed=True),
                    _bg("s2", "m", r"D:\work\apps\pet", status="waiting-approval")])
    name, cwd = p.session_texts(0)
    assert name.startswith("<i>n</i>") and "(resumed)" in name and cwd == "<b>c</b>"
    assert p.session_texts(1) == ("m", r"apps\pet") and p.session_status(1) == "waiting"


def test_click_session_row_emits(app):
    p = InboxPanel()
    p.set_sessions([_bg()])
    seen = []
    p.open_session.connect(seen.append)
    p.click_session_row(0)
    p._session_rows[0].open.click()
    assert seen == ["s1", "s1"]


def test_two_press_stop_emits_once_and_reverts(app):
    p = InboxPanel(arm_ms=80)
    got = []
    p.stop_session.connect(got.append)
    p.set_sessions([_bg(), Session("s2", "fg", "c", "interactive", 5, None, "busy", 0.0)])
    assert p.stop_button(1) is None
    stop = p.stop_button(0)
    assert stop.text() == "Stop" and stop.accessibleName() == "Stop: n1"
    stop.click()
    assert p.stop_button(0).text() == "Press again to stop" and got == []
    assert _wait_for(lambda: p.stop_button(0).text() == "Stop", 2000) and got == []
    p.stop_button(0).click()
    p.set_sessions([_bg(at=1.0), Session("s2", "fg", "c", "interactive", 5, None, "busy", 0.0)])
    assert p.stop_button(0).text() == "Press again to stop"
    assert ":focus" in p.stop_button(0).styleSheet()
    p.stop_button(0).click()
    p.stop_button(0).click()
    assert got == ["b1"] and not p.stop_button(0).isEnabled()


def test_stopping_reverts_when_session_is_still_listed(app):
    p = InboxPanel(arm_ms=5000, stopping_ms=80)
    got = []
    p.stop_session.connect(got.append)
    p.set_sessions([_bg()])
    p.stop_button(0).click()
    p.stop_button(0).click()
    assert p.stop_button(0).text() == "Stopping…" and not p.stop_button(0).isEnabled()
    assert _wait_for(lambda: p.stop_button(0).isEnabled(), 2000) and p.stop_button(0).text() == "Stop"
    p.stop_button(0).click()
    p.stop_button(0).click()
    assert got == ["b1", "b1"]


def _active(p):
    p.show()
    p.activateWindow()
    QTest.qWaitForWindowActive(p)
    QApplication.processEvents()


def _bar(p, page):
    return page.parentWidget().parentWidget().verticalScrollBar()


def test_focus_and_scroll_survive_session_refresh(app):
    p = InboxPanel()
    p.resize(380, 300)
    p.show_tab("sessions")
    p.set_sessions([_bg(f"s{i}", f"n{i}", bg=f"b{i}") for i in range(12)])
    _active(p)
    try:
        bar = _bar(p, p._sessions)
        bar.setValue(bar.maximum() // 2)
        p.stop_button(6).setFocus(Qt.TabFocusReason)
        value = bar.value()
        assert value > 0 and p.focusWidget() is p.stop_button(6)
        p.set_sessions([_bg(f"s{i}", f"n{i}", bg=f"b{i}", at=5.0 if i == 6 else 0.0) for i in range(12)])
        QApplication.processEvents()
        assert p.focusWidget() is p.stop_button(6) and bar.value() == value
    finally:
        p.hide()


def test_focus_and_scroll_survive_inbox_refresh(app):
    items = [InboxItem("finished", f"s{i}", f"t{i}", "", 100.0 - i) for i in range(12)]
    p = InboxPanel(guard_ms=60)
    p.resize(380, 300)
    p.set_items(items, now=100.0)
    _active(p)
    try:
        bar = _bar(p, p._inbox)
        bar.setValue(bar.maximum() // 2)
        p._item_rows[6].open.setFocus(Qt.TabFocusReason)
        value = bar.value()
        p.set_items(items + [InboxItem("finished", "s99", "old", "", 1.0)], now=100.0)
        QApplication.processEvents()
        assert p.focusWidget() is p._item_rows[6].open and bar.value() == value
        approval = InboxItem("approval", "a", "cmd", "", 1.0, "r1")
        p.set_items([approval] + items, now=100.0)
        assert _wait_for(lambda: p.accept_button(0).isEnabled(), 2000)
        p.accept_button(0).setFocus(Qt.TabFocusReason)
        p.set_items([approval] + items[:5], now=100.0)
        assert not p.accept_button(0).isEnabled()
        assert _wait_for(lambda: p.focusWidget() is p.accept_button(0), 2000)
    finally:
        p.hide()


# --- Bubble (ui/bubble.py goes away in task 6; its tests go with it) ---

def test_bubble_shows_top_and_count(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5), InboxItem("approval", "b", "wants: git push", "", 1, "r1")])
    assert b.title_text() == "wants: git push" and b.more_text() == "+1 more" and b.has_buttons()


def test_bubble_accept_and_skip_emit_once(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d)))
    btn = b.accept_button(); btn.click(); btn.click(); b.skip_button().click()
    assert seen == [("r1", "accept")]


def test_no_buttons_for_finished_or_missing_request_id(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5)]); assert not b.has_buttons()
    b.show_items([InboxItem("approval", "b", "t", "", 1, None)]); assert not b.has_buttons()


def test_bubble_detail_cut(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "x" * 300, 1)])
    assert len(b.detail_text().replace("\u200b", "")) == 121


def test_bubble_empty_hides(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "", 1)]); b.show()
    b.show_items([]); assert b.isHidden()


def test_age_text_with_clock(app):
    assert [age_text(x) for x in (0, 5, 59, 60, 180, 7200)] == ["<1m", "<1m", "<1m", "1m", "3m", "2h"]
    b = Bubble(clock=lambda: 100.0); b.show_items([InboxItem("failed", "a", "t", "", 40.0)])
    assert "1m" in [l.text() for l in b.findChildren(QLabel)]


def test_html_literal_in_bubble_title_and_click_opens(app):
    b = Bubble(); b.show_items([InboxItem("failed", "s9", "<b>x</b>", "", 1)])
    seen = []; b.open_session.connect(seen.append); b.click_body()
    assert b.title_text() == "<b>x</b>" and seen == ["s9"]


def test_new_approval_does_not_replace_pinned_bubble(app):
    a = InboxItem("approval", "s1", "rm -rf build", "", 10.0, "r1")
    b = Bubble(clock=lambda: 100.0, guard_ms=0); b.show_items([a]); v = b._view
    b.show_items([a, InboxItem("approval", "s2", "git push", "", 5.0, "r2")])
    assert b._view is v and b.title_text() == "rm -rf build" and b.more_text() == "+1 more"
    b.show_items([InboxItem("approval", "s2", "git push", "", 5.0, "r2")])
    assert b.title_text() == "git push"


def test_bubble_buttons_held_and_never_take_focus(app):
    b = Bubble(clock=lambda: 100.0); b.show_items([InboxItem("approval", "s1", "t", "", 1.0, "r1")])
    assert not b.accept_button().isEnabled() and b.accept_button().focusPolicy() == Qt.NoFocus
    assert _wait_for(lambda: b.accept_button().isEnabled(), 5000)


def test_open_button_for_non_approval_items(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("blocked", "s7", "n", "Needs input in terminal", 1.0)])
    seen = []; b.open_session.connect(seen.append); b.open_button().click()
    assert seen == ["s7"] and not b.has_buttons()
    b.show_items([InboxItem("approval", "s8", "t", "", 1.0, "r1")])
    assert b.open_button() is None


def test_item_view_buttons_per_kind_and_cancel_held(app):
    assert ItemView(InboxItem("overcap", "", "t", "d", 0, "w1")).accept is not None
    assert ItemView(InboxItem("cost", "", "t", "d", 0)).open is None
    v = ItemView(InboxItem("dispatched", "", "t", "d", 0, "w1")); got = []; v.cancelled.connect(got.append)
    v.hold_buttons(10_000); v.cancel.click(); assert got == [] and not v.cancel.isEnabled()
    v._release(); v.cancel.click(); v.cancel.click(); assert got == ["w1"] and not v.cancel.isEnabled()
    b = Bubble(); b.show_items([InboxItem("dispatched", "", "t", "", 1.0, "w2")]); assert not b._view.cancel.isEnabled()


def test_bubble_pins_overcap_and_forwards_cancel_and_check(app):
    b, got = Bubble(guard_ms=0), []
    b.cancelled.connect(got.append); b.check_status.connect(got.append)
    b.show_items([InboxItem("dispatched", "", "t", "", 1.0, "w1")]); b._view.cancel.click()
    b.show_items([InboxItem("stale", "s1", "alpha", "busy", 1.0, background=True)]); b._view.check.click()
    b.show_items([InboxItem("overcap", "", "late", "", 9.0, "w3")])
    b.show_items([InboxItem("overcap", "", "early", "", 1.0, "w4"), InboxItem("overcap", "", "late", "", 9.0, "w3")])
    assert got == ["w1", "s1"] and b.title_text() == "late"
    assert ItemView(InboxItem("stale", "s1", "alpha", "busy", 1.0)).check is None


def test_bubble_long_title_tooltip_is_plain_text(app):
    title = "<b>git push</b> <i>--force</i> " + "x" * 130
    v = ItemView(InboxItem("approval", "s", title, "", 1.0, "r1"))
    doc = QTextDocument(); doc.setHtml(v.title.toolTip())
    assert doc.toPlainText() == title
