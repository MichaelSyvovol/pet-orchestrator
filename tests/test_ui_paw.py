import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from petorch.ui.paw_menu import HOVER_MS, PawMenus, PawWatcher, paw_at


@pytest.mark.parametrize("x,y,want", [(5, 60, "left"), (95, 60, "right"), (50, 60, None), (5, 20, None), (5, 90, None)])
def test_paw_at(x, y, want):
    assert paw_at(x, y, 100, 100) == want


def _move(w, x, y):
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseMove, QPointF(x, y), QPointF(x, y), Qt.NoButton, Qt.NoButton, Qt.NoModifier))


def test_hover_raises_once(app):
    w = QWidget(); w.resize(100, 100); got = []
    PawWatcher(w, hover_ms=50).raised.connect(got.append)
    _move(w, 5, 60); QTest.qWait(120); _move(w, 6, 61); QTest.qWait(120)
    assert got == ["left"] and w.hasMouseTracking() and HOVER_MS == 300


def test_leaving_or_press_cancels(app):
    w = QWidget(); w.resize(100, 100); got = []
    pw = PawWatcher(w, hover_ms=50); pw.raised.connect(got.append)
    _move(w, 5, 60); _move(w, 50, 60); QTest.qWait(120)
    _move(w, 95, 60)
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseButtonPress, QPointF(95, 60), QPointF(95, 60), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    QTest.qWait(120)
    assert got == []


def test_menus(app):
    m, got = PawMenus(), []
    m.chosen.connect(got.append)
    menu = m.popup("right", QPoint(200, 200), quiet=True, paused=False)
    acts = {a.text(): a for a in menu.actions()}
    assert list(acts) == ["Inbox", "Quiet mode", "Cost today", "Pause"]
    assert acts["Quiet mode"].isChecked() and not acts["Pause"].isChecked()
    acts["Cost today"].trigger(); menu.close()
    assert got == ["cost"]
    left = m.popup("left", QPoint(200, 200), False, False)
    assert [a.text() for a in left.actions()] == ["Chat", "Dictate (Win+H)"]
    left.close()
