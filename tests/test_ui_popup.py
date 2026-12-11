from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from petorch.inbox import InboxItem
from petorch.ui.popup import SpeechBubble

AREA = QRect(0, 0, 1920, 1080)
PET = QRect(900, 800, 96, 104)


def _item(kind="approval", title="Run tests?", session="s1", rid="r1"):
    return InboxItem(kind, session, title, "pytest -q", 1000.0, request_id=rid)


def _bubble(**kw):
    b = SpeechBubble(**kw)
    b.setWindowOpacity(1.0)
    return b


def test_popup_shows_approval_with_guarded_buttons(app):
    b = _bubble(guard_ms=60)
    got = []
    b.decided.connect(lambda rid, d: got.append((rid, d)))
    b.show_item(_item(), 0, 15, PET, AREA)
    assert b.isVisible() and b.current() == _item()
    assert not b.accept_button().isEnabled() and not b.skip_button().isEnabled()
    assert b.accept_button().accessibleName() == "Accept: Run tests?"
    assert b.skip_button().accessibleName() == "Skip: Run tests?"
    QTest.qWait(150)
    assert b.accept_button().isEnabled() and b.skip_button().isEnabled()
    QTest.mouseClick(b.accept_button(), Qt.LeftButton)
    assert got == [("r1", "accept")] and not b.accept_button().isEnabled()


def test_popup_info_item_has_no_decision_buttons_and_body_opens_session(app):
    b = _bubble()
    opened = []
    b.open_session.connect(opened.append)
    b.show_item(_item("finished", "Done", rid=None), 0, 5, PET, AREA)
    assert b.accept_button() is None and b.skip_button() is None
    QTest.mouseClick(b, Qt.LeftButton, pos=b.body_rect().center())
    assert opened == ["s1"]


def test_popup_elides_long_ukrainian_title(app):
    title = "Перевірити зміни у файлі налаштувань " * 8
    title = title[:300]
    b = _bubble()
    b.show_item(_item(title=title), 0, 15, PET, AREA)
    assert b.title_text().endswith("…") and len(b.title_text()) < len(title)
    assert title.strip() in b.title_label().toolTip()
    assert b.detail_text() == "pytest -q"


def test_popup_timeout_and_hover_pause(app):
    b = _bubble()
    b.show_item(_item(), 0, 15, PET, AREA)
    assert 14500 <= b.remaining_ms() <= 15000
    b.show_item(_item("finished", rid=None), 0, 5, PET, AREA)
    assert 4500 <= b.remaining_ms() <= 5000
    QApplication.sendEvent(b, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    assert b.remaining_ms() == -1
    QTest.qWait(30)
    b.leaveEvent(None)
    assert 4900 <= b.remaining_ms() <= 5000


def test_popup_expires_and_emits_closed(app):
    b = _bubble()
    closed = []
    b.closed.connect(lambda: closed.append(1))
    b.show_item(_item("finished", rid=None), 0, 0.05, PET, AREA)
    QTest.qWait(400)
    assert closed == [1] and not b.isVisible() and b.current() is None


def test_popup_stays_inside_area_at_screen_edges(app):
    b = _bubble()
    for anchor in (QRect(0, 500, 96, 104), QRect(1824, 500, 96, 104), QRect(900, 0, 96, 104),
                   QRect(0, 0, 96, 104), QRect(1824, 976, 96, 104)):
        b.show_item(_item(), 2, 15, anchor, AREA)
        assert AREA.contains(b.frameGeometry()), (anchor, b.frameGeometry())
        assert not b.frameGeometry().intersects(anchor) or anchor.top() == 0
    b.show_item(_item(), 0, 15, PET, AREA)
    g = b.frameGeometry()
    assert g.bottom() < PET.top() and abs(g.left() + b.tail_x() - PET.center().x()) <= 1
    b.show_item(_item(), 0, 15, QRect(900, 0, 96, 104), AREA)
    assert b.frameGeometry().top() > 104 and b.tail_up()


def test_sticky_message_has_no_timer(app):
    b = _bubble()
    b.show_message(["Chat failed", "npx not found"], True, PET, AREA)
    assert b.isVisible() and b.remaining_ms() == -1 and b.current() is None
    assert b.title_text() == "Chat failed" and b.detail_text() == "npx not found"
    QTest.mouseClick(b, Qt.LeftButton, pos=b.body_rect().center())
    assert b.isVisible()
    b.show_message(["Good morning"], False, PET, AREA, timeout_s=3)
    assert 2500 <= b.remaining_ms() <= 3000


def test_more_chip_and_close_emit(app):
    b = _bubble()
    more, closed = [], []
    b.more_clicked.connect(lambda: more.append(1))
    b.closed.connect(lambda: closed.append(1))
    b.show_item(_item(), 3, 15, PET, AREA)
    assert b.more_text() == "+3"
    QTest.mouseClick(b.more_button(), Qt.LeftButton)
    assert more == [1]
    assert b.close_button().accessibleName() == "Close"
    QTest.mouseClick(b.close_button(), Qt.LeftButton)
    QTest.qWait(250)
    assert closed == [1] and not b.isVisible()
    b.show_item(_item(), 0, 15, PET, AREA)
    assert b.more_text() == "" and not b.more_button().isVisibleTo(b)
    b.hide_now()
    assert not b.isVisible() and closed == [1]


def test_popup_shown_from_a_handler_stays(app):
    b = _bubble(guard_ms=0)
    closed = []
    b.closed.connect(lambda: closed.append(1))
    nxt = _item("approval", "Next", "s2", "r2")
    b.open_session.connect(lambda sid: b.show_item(nxt, 0, 15, PET, AREA))
    b.decided.connect(lambda rid, d: b.show_item(nxt, 0, 15, PET, AREA))
    b.cancelled.connect(lambda rid: b.show_item(nxt, 0, 15, PET, AREA))
    shows = (lambda: QTest.mouseClick(b, Qt.LeftButton, pos=b.body_rect().center()),
             lambda: b.accept_button().click(),
             lambda: b._cancel.click())
    for first, act in zip((_item("finished", rid=None), _item(), _item("dispatched", rid="w1")), shows):
        b.hide_now()
        b.show_item(first, 0, 5, PET, AREA)
        QTest.qWait(30)
        act()
        QTest.qWait(250)
        assert b.isVisible() and b.current() == nxt and b.remaining_ms() > 0 and closed == []


def test_hide_while_hovered_does_not_leave_the_next_popup_without_timer(app):
    b = _bubble()
    b.show_item(_item(), 0, 15, PET, AREA)
    QApplication.sendEvent(b, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    b.hide_now()
    b.show_item(_item("finished", rid=None), 0, 5, PET, AREA)
    assert 4500 <= b.remaining_ms() <= 5000


def test_show_message_resets_done(app):
    b = _bubble(guard_ms=0)
    b.show_item(_item(), 0, 15, PET, AREA)
    QTest.qWait(10)
    b.accept_button().click()
    assert b._done
    b.show_message(["Good morning"], False, PET, AREA)
    assert not b._done


def test_popup_shows_long_command_on_three_lines_inside_area(app):
    cmd = " ".join(f"arg{i}" for i in range(60))
    b = _bubble()
    b.show_item(_item("finished", "short", rid=None), 0, 5, PET, AREA)
    one_line = b.height()
    for anchor in (PET, QRect(900, 0, 96, 104), QRect(1824, 976, 96, 104)):
        fresh = _bubble()
        fresh.show_item(_item(title=cmd), 2, 15, anchor, AREA)
        assert fresh.title_label().height() >= fresh.title_label().sizeHint().height()
        fresh.hide_now()
        b.show_item(_item(title=cmd), 2, 15, anchor, AREA)
        lines = b.title_text().split("\n")
        assert len(lines) == 3 and lines[-1].endswith("…") and b.title_label().toolTip()
        assert cmd.replace(" ", "").startswith("".join(lines).replace(" ", "").rstrip("…"))
        assert b.height() > one_line and AREA.contains(b.frameGeometry())
    b.show_item(_item("failed", cmd, rid=None), 0, 5, PET, AREA)
    assert "\n" not in b.title_text()


def test_cut_decision_offers_review_not_accept(app):
    cmd = " ".join(f"arg{i}" for i in range(60))
    b = _bubble(guard_ms=0)
    more, opened = [], []
    b.more_clicked.connect(lambda: more.append(1))
    b.open_session.connect(opened.append)
    for item in (_item(title=cmd), InboxItem("overcap", "", "Over cap: w (opus)", cmd, 1000.0, "w1")):
        b.show_item(item, 0, 15, PET, AREA)
        assert b.accept_button() is None and b.skip_button() is not None
        review = b.review_button()
        assert review is not None and review.accessibleName() == f"Review in Inbox: {item.title}"
        QTest.mouseClick(review, Qt.LeftButton)
        QTest.mouseClick(b, Qt.LeftButton, pos=b.body_rect().center())
        assert opened == []
    assert more == [1, 1]
    for item in (_item(), InboxItem("overcap", "", "Over cap: w (opus)", "short task", 1000.0, "w1")):
        b.show_item(item, 0, 15, PET, AREA)
        assert b.accept_button() is not None and b.review_button() is None
