from petorch.inbox import InboxItem
from petorch.sessions import Session
from petorch.ui.bubble import Bubble
from petorch.ui.inbox_panel import InboxPanel


def test_bubble_shows_top_and_count(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5), InboxItem("approval", "b", "wants: git push", "", 1, "r1")])
    assert b.title_text() == "wants: git push" and b.more_text() == "+1 more" and b.has_buttons()


def test_bubble_accept_emits(app):
    b = Bubble(); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d))); b.accept_button().click()
    assert seen == [("r1", "accept")]


def test_bubble_skip_emits(app):
    b = Bubble(); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
    seen = []; b.decided.connect(lambda rid, d: seen.append((rid, d))); b.skip_button().click()
    assert seen == [("r1", "skip")]


def test_no_buttons_for_finished(app):
    b = Bubble(); b.show_items([InboxItem("finished", "a", "done", "", 5)]); assert not b.has_buttons()


def test_bubble_empty_hides_and_detail_cut(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "x" * 300, 1)])
    assert len(b.detail_text()) <= 121
    b.show_items([]); assert not b.isVisibleTo(None) or not b.isVisible()


def test_bubble_click_emits_open(app):
    b = Bubble(); b.show_items([InboxItem("failed", "s9", "t", "", 1)])
    seen = []; b.open_session.connect(seen.append); b.click_body()
    assert seen == ["s9"]


def test_html_not_rendered(app):
    p = InboxPanel(); p.set_items([InboxItem("failed", "a", "<b>x</b>", "", 1)])
    assert p.row_text(0).startswith("<b>x</b>")


def test_inbox_row_click_and_buttons(app):
    p = InboxPanel(); p.set_items([InboxItem("approval", "a", "t", "", 1, "r1")])
    seen = []; p.open_session.connect(seen.append); p.click_item_row(0)
    assert seen == ["a"]
    d = []; p.decided.connect(lambda r, x: d.append((r, x))); p.skip_button(0).click()
    assert d == [("r1", "skip")]


def test_click_session_row_emits(app):
    p = InboxPanel(); p.set_sessions([Session("s1", "n", "c", "background", None, "b1", "idle", 0.0)])
    seen = []; p.open_session.connect(seen.append); p.click_session_row(0)
    assert seen == ["s1"]
