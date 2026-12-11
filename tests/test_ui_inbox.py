from petorch.inbox import InboxItem
from petorch.sessions import Session
import time

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from petorch.ui.bubble import Bubble, ItemView, age_text
from petorch.ui.inbox_panel import InboxPanel


def _wait_for(pred, ms: int) -> bool:
    end = time.monotonic() + ms / 1000
    while not pred() and time.monotonic() < end:
        QTest.qWait(10)
    return pred()


def test_bubble_shows_top_and_count(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5), InboxItem("approval", "b", "wants: git push", "", 1, "r1")])
    assert b.title_text() == "wants: git push" and b.more_text() == "+1 more" and b.has_buttons()


def test_bubble_accept_emits(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d))); b.accept_button().click()
    assert seen == [("r1", "accept")]


def test_bubble_skip_emits(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d))); b.skip_button().click()
    assert seen == [("r1", "skip")]


def test_no_buttons_for_finished(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5)]); assert not b.has_buttons()


def test_bubble_detail_cut(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "x" * 300, 1)])
    assert len(b.detail_text().replace("\u200b", "")) == 121


def test_bubble_empty_hides(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "", 1)]); b.show()
    b.show_items([]); assert b.isHidden()


def test_double_click_emits_once(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d)))
    btn = b.accept_button(); btn.click(); btn.click(); b.skip_button().click()
    assert seen == [("r1", "accept")]


def test_approval_without_request_id_no_buttons(app):
    b = Bubble(); b.show_items([InboxItem("approval", "b", "t", "", 1, None)])
    assert not b.has_buttons()


def test_repeated_set_replaces_rows(app):
    p = InboxPanel()
    p.set_items([InboxItem("failed", "a", "one", "", 1), InboxItem("failed", "b", "two", "", 2)])
    p.set_items([InboxItem("failed", "c", "three", "", 3)])
    assert p.item_count() == 1 and p.row_text(0) == "three"
    p.set_sessions([Session("s1", "n1", "c", "background", None, "b", "idle", 0.0)] * 2)
    p.set_sessions([Session("s2", "n2", "c", "background", None, "b", "idle", 0.0)])
    assert p.session_count() == 1 and p.session_texts(0)[0] == "n2"


def test_panel_orders_approval_first(app):
    p = InboxPanel(); p.set_items([InboxItem("finished", "a", "fin", "", 9), InboxItem("approval", "b", "appr", "", 1, "r")])
    assert p.row_text(0) == "appr"


def test_age_text_with_clock(app):
    assert [age_text(x) for x in (0, 5, 59, 60, 180, 7200)] == ["<1m", "<1m", "<1m", "1m", "3m", "2h"]
    b = Bubble(clock=lambda: 100.0); b.show_items([InboxItem("failed", "a", "t", "", 40.0)])
    ages = [l.text() for l in b.findChildren(QLabel)]
    assert "1m" in ages


def test_resumed_mark_and_html_literal_in_sessions(app):
    p = InboxPanel(); p.set_sessions([Session("s1", "<i>n</i>", "<b>c</b>", "background", None, "b", "idle", 0.0, "", True)])
    name, cwd = p.session_texts(0)
    assert name.startswith("<i>n</i>") and "(resumed)" in name and cwd == "<b>c</b>"


def test_html_literal_in_bubble_title(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "<b>x</b>", "", 1)])
    assert b.title_text() == "<b>x</b>"


def test_bubble_click_emits_open(app):
    b = Bubble(); b.show_items([InboxItem("failed", "s9", "t", "", 1)])
    seen = []; b.open_session.connect(seen.append); b.click_body()
    assert seen == ["s9"]


def test_html_not_rendered(app):
    p = InboxPanel(); p.set_items([InboxItem("failed", "a", "<b>x</b>", "", 1)])
    assert p.row_text(0).startswith("<b>x</b>")


def test_inbox_row_click_and_buttons(app):
    p = InboxPanel(guard_ms=0); p.set_items([InboxItem("approval", "a", "t", "", 1, "r1")])
    seen = []; p.open_session.connect(seen.append); p.click_item_row(0)
    assert seen == ["a"]
    d = []; p.decided.connect(lambda r, x: d.append((r, x))); p.skip_button(0).click()
    assert d == [("r1", "skip")]


def test_click_session_row_emits(app):
    p = InboxPanel(); p.set_sessions([Session("s1", "n", "c", "background", None, "b1", "idle", 0.0)])
    seen = []; p.open_session.connect(seen.append); p.click_session_row(0)
    assert seen == ["s1"]


def test_new_approval_does_not_replace_pinned_bubble(app):
    a = InboxItem("approval", "s1", "rm -rf build", "", 10.0, "r1")
    b = Bubble(clock=lambda: 100.0, guard_ms=0); b.show_items([a]); v = b._view
    b.show_items([a, InboxItem("approval", "s2", "git push", "", 5.0, "r2")])
    assert b._view is v and b.title_text() == "rm -rf build" and b.more_text() == "+1 more"
    b.show_items([InboxItem("approval", "s2", "git push", "", 5.0, "r2")])
    assert b.title_text() == "git push"


def test_panel_orders_approvals_oldest_first(app):
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "a", "second", "", 2.0, "r2"), InboxItem("approval", "b", "first", "", 1.0, "r1"),
                 InboxItem("approval", "c", "third", "", 3.0, "r3")])
    assert [p.row_text(i) for i in range(3)] == ["first", "second", "third"]


def test_buttons_held_after_rows_change(app):
    a = InboxItem("approval", "s1", "t", "", 1.0, "r1")
    p = InboxPanel(clock=lambda: 100.0); p.set_items([a])
    assert not p.accept_button(0).isEnabled() and not p.skip_button(0).isEnabled()
    assert _wait_for(lambda: p.accept_button(0).isEnabled(), 5000)
    p.set_items([a]); assert p.accept_button(0).isEnabled()
    p.set_items([a, InboxItem("failed", "s2", "f", "", 2.0)])
    assert not p.accept_button(0).isEnabled()
    b = Bubble(clock=lambda: 100.0); b.show_items([a])
    assert not b.accept_button().isEnabled()
    assert _wait_for(lambda: b.accept_button().isEnabled(), 5000)


def test_decided_row_stays_disabled_after_hold(app):
    p = InboxPanel(clock=lambda: 100.0, guard_ms=0)
    p.set_items([InboxItem("approval", "s1", "t", "", 1.0, "r1")])
    p.skip_button(0).click()
    p._item_rows[0]._release()
    assert not p.accept_button(0).isEnabled()


def test_long_command_fully_visible(app):
    from PySide6.QtGui import Qt
    cmd = " ".join(f"arg{i}" for i in range(60))
    assert len(cmd) > 300
    item = InboxItem("approval", "s1", cmd, "", 1.0, "r1")
    p = InboxPanel(guard_ms=0); p.set_items([item])
    assert p.row_text(0) == cmd and p._item_rows[0].title.wordWrap()
    b = Bubble(guard_ms=0); b.show_items([item])
    assert b.title_text() == cmd[:120] + "…" and b._view.title.toolTip() == Qt.convertFromPlainText(cmd)


def test_open_button_for_non_approval_items(app):
    b = Bubble(guard_ms=0); b.show_items([InboxItem("blocked", "s7", "n", "Needs input in terminal", 1.0)])
    seen = []; b.open_session.connect(seen.append); b.open_button().click()
    assert seen == ["s7"] and not b.has_buttons()
    b.show_items([InboxItem("approval", "s8", "t", "", 1.0, "r1")])
    assert b.open_button() is None


def test_rows_show_folder(app):
    p = InboxPanel(guard_ms=0); p.set_items([InboxItem("failed", "s1", "n", "", 1.0, folder="proj")])
    assert p._item_rows[0].folder.text() == "proj"


def test_panel_scrolls_has_empty_state_and_is_tool_window(app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea
    p = InboxPanel(guard_ms=0)
    assert p.windowFlags() & Qt.Tool and len(p.findChildren(QScrollArea)) == 2
    assert not p.empty.isHidden() and p.empty.text()
    p.set_items([InboxItem("failed", "s1", "n", "", 1.0)])
    assert p.empty.isHidden() and p.item_count() == 1
    p.set_items([])
    assert not p.empty.isHidden() and p.item_count() == 0


def test_unbroken_text_keeps_buttons_inside_the_viewport(app):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication
    cmd = "x" * 600
    path = "D:\\projects\\pet-orchestrator\\src\\petorch\\ui\\inbox_x.py"
    assert len(path) == 54 and " " not in path
    p = InboxPanel(guard_ms=0)
    p.set_items([InboxItem("approval", "s1", cmd, "", 1.0, "r1"), InboxItem("approval", "s2", path, "", 2.0, "r2")])
    p.show(); QApplication.processEvents()
    try:
        viewport = p._inbox.parentWidget()
        for i in range(2):
            btn = p.accept_button(i)
            assert 0 < btn.mapTo(viewport, QPoint(btn.width(), 0)).x() <= viewport.width()
        assert p.row_text(0).replace("\u200b", "") == cmd and p.row_text(1).replace("\u200b", "") == path
    finally:
        p.hide()


def test_item_buttons_never_take_focus(app):
    from PySide6.QtCore import Qt
    b = Bubble(guard_ms=0); b.show_items([InboxItem("approval", "s1", "t", "", 1.0, "r1")])
    p = InboxPanel(guard_ms=0); p.set_items([InboxItem("approval", "s1", "t", "", 1.0, "r1"),
                                             InboxItem("failed", "s2", "f", "", 2.0)])
    buttons = [b.accept_button(), b.skip_button(), p.accept_button(0), p.skip_button(0), p._item_rows[1].open]
    assert all(x.focusPolicy() == Qt.NoFocus for x in buttons)


def test_item_buttons_per_kind(app):
    from petorch.ui.bubble import ItemView
    assert ItemView(InboxItem("overcap", "", "t", "d", 0, "w1")).accept is not None
    v = ItemView(InboxItem("dispatched", "", "t", "d", 0, "w1")); got = []; v.cancelled.connect(got.append)
    v.cancel.click(); assert got == ["w1"] and v.accept is None
    assert ItemView(InboxItem("cost", "", "t", "d", 0)).open is None


def test_bubble_and_panel_forward_cancel_and_pin_overcap(app):
    b, p, got = Bubble(guard_ms=0), InboxPanel(guard_ms=0), []
    b.cancelled.connect(got.append); p.cancelled.connect(got.append)
    b.show_items([InboxItem("dispatched", "", "t", "", 1.0, "w1")]); b._view.cancel.click()
    p.set_items([InboxItem("dispatched", "", "t", "", 1.0, "w2")]); p._item_rows[0].cancel.click()
    b.show_items([InboxItem("overcap", "", "late", "", 9.0, "w3")])
    b.show_items([InboxItem("overcap", "", "early", "", 1.0, "w4"), InboxItem("overcap", "", "late", "", 9.0, "w3")])
    assert got == ["w1", "w2"] and b.title_text() == "late"


def test_cancel_is_held_and_one_shot(app):
    from petorch.ui.bubble import ItemView
    v = ItemView(InboxItem("dispatched", "", "t", "d", 0, "w1")); got = []; v.cancelled.connect(got.append)
    v.hold_buttons(10_000); v.cancel.click(); assert got == [] and not v.cancel.isEnabled()
    v._release(); v.cancel.click(); v.cancel.click(); assert got == ["w1"] and not v.cancel.isEnabled()
    b = Bubble(); b.show_items([InboxItem("dispatched", "", "t", "", 1.0, "w2")]); assert not b._view.cancel.isEnabled()


def test_stale_item_check_status(app):
    got = []
    v = ItemView(InboxItem("stale", "s1", "alpha", "busy for over 15 min", 1.0, background=True))
    v.check_status.connect(got.append)
    v.check.click()
    assert got == ["s1"] and not v.check.isEnabled()
    assert ItemView(InboxItem("approval", "s2", "ls", "d", 1.0, "r1")).check is None


def test_bubble_and_panel_forward_check_status(app):
    from PySide6.QtCore import Qt
    stale = InboxItem("stale", "s1", "alpha", "busy for over 15 min", 1.0, background=True)
    b, p, got = Bubble(guard_ms=0), InboxPanel(guard_ms=0), []
    b.check_status.connect(got.append); p.check_status.connect(got.append)
    b.show_items([stale]); b._view.check.click()
    p.set_items([stale]); p._item_rows[0].check.click()
    assert got == ["s1", "s1"] and b._view.open is not None and b._view.check.focusPolicy() == Qt.NoFocus
    assert b._view.check.text() == "Check status"


def test_long_title_tooltip_is_plain_text(app):
    from PySide6.QtGui import QTextDocument
    title = "<b>git push</b> <i>--force</i> " + "x" * 130
    v = ItemView(InboxItem("approval", "s", title, "", 1.0, "r1"))
    doc = QTextDocument(); doc.setHtml(v.title.toolTip())
    assert doc.toPlainText() == title


def test_check_status_only_for_background_stale(app):
    assert ItemView(InboxItem("stale", "s1", "alpha", "busy", 1.0)).check is None
    assert ItemView(InboxItem("stale", "s1", "alpha", "busy", 1.0, background=True)).check is not None
