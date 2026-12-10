from petorch.inbox import InboxItem
from petorch.sessions import Session
from PySide6.QtWidgets import QLabel

from petorch.ui.bubble import Bubble, age_text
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


def test_bubble_detail_cut(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "x" * 300, 1)])
    assert len(b.detail_text()) == 121


def test_bubble_empty_hides(app):
    b = Bubble(); b.show_items([InboxItem("failed", "a", "t", "", 1)]); b.show()
    b.show_items([]); assert b.isHidden()


def test_double_click_emits_once(app):
    b = Bubble(); b.show_items([InboxItem("approval", "b", "t", "", 1, "r1")])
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
    assert [age_text(x) for x in (5, 180, 7200)] == ["5s", "3m", "2h"]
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
    p = InboxPanel(); p.set_items([InboxItem("approval", "a", "t", "", 1, "r1")])
    seen = []; p.open_session.connect(seen.append); p.click_item_row(0)
    assert seen == ["a"]
    d = []; p.decided.connect(lambda r, x: d.append((r, x))); p.skip_button(0).click()
    assert d == [("r1", "skip")]


def test_click_session_row_emits(app):
    p = InboxPanel(); p.set_sessions([Session("s1", "n", "c", "background", None, "b1", "idle", 0.0)])
    seen = []; p.open_session.connect(seen.append); p.click_session_row(0)
    assert seen == ["s1"]
