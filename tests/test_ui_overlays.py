from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest

from petorch.ui.confetti import COLORS, Confetti, pieces
from petorch.ui.notice import Notice


def test_pieces_deterministic_and_falling():
    a = pieces(0.5, 7, 200, 300)
    assert a == pieces(0.5, 7, 200, 300) and len(a) == 24 and pieces(1.0, 7, 200, 300) == []
    early, late = pieces(0.2, 7, 200, 300), pieces(0.6, 7, 200, 300)
    assert all(l[1] > e[1] for e, l in zip(early, late)) and {c for _, _, c in a} <= set(COLORS)


def test_confetti_click_through_and_hides(app):
    c = Confetti(duration_ms=100)
    c.burst(QRect(100, 100, 96, 104))
    assert c.isVisible() and c.windowFlags() & Qt.WindowTransparentForInput
    assert c.testAttribute(Qt.WA_TransparentForMouseEvents)
    QTest.qWait(300)
    assert not c.isVisible()


def test_notice_lines_and_timeout(app):
    n = Notice()
    n.show_lines(["Good morning", "Stuck: nothing"], QRect(0, 0, 96, 104), ms=100)
    assert n.isVisible() and n.text() == "Good morning\nStuck: nothing" and n.y() >= 104
    QTest.qWait(300)
    assert not n.isVisible()


def test_notice_click_hides(app):
    n = Notice()
    n.show_lines(["x"], QRect(0, 0, 10, 10))
    QTest.mouseClick(n, Qt.LeftButton)
    assert not n.isVisible()
