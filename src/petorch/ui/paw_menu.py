from typing import Literal

from PySide6.QtCore import QEvent, QObject, QPoint, QTimer, Signal
from PySide6.QtWidgets import QMenu, QWidget

HOVER_MS = 300
LEFT_ITEMS = (("chat", "Chat"), ("dictate", "Dictate (Win+H)"))
RIGHT_ITEMS = (("inbox", "Inbox"), ("quiet", "Quiet mode"), ("cost", "Cost today"), ("pause", "Pause"))
_CHECKABLE = {"quiet", "pause"}


def paw_at(x: float, y: float, w: int, h: int) -> Literal["left", "right"] | None:
    if not 0.45 * h <= y <= 0.85 * h:
        return None
    if x < 0.3 * w:
        return "left"
    if x > 0.7 * w:
        return "right"
    return None


class PawWatcher(QObject):
    raised = Signal(str)

    def __init__(self, target: QWidget, hover_ms: int = HOVER_MS):
        super().__init__(target)
        self._target = target
        self._side = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(hover_ms)
        self._timer.timeout.connect(self._fire)
        target.setMouseTracking(True)
        target.installEventFilter(self)

    def _fire(self):
        if self._side:
            self.raised.emit(self._side)

    def _cancel(self):
        self._timer.stop()
        self._side = None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseMove and not event.buttons():
            pos = event.position()
            side = paw_at(pos.x(), pos.y(), self._target.width(), self._target.height())
            if side != self._side:
                self._cancel()
                if side:
                    self._side = side
                    self._timer.start()
        elif kind in (QEvent.Leave, QEvent.MouseButtonPress):
            self._cancel()
        return False


class PawMenus(QObject):
    chosen = Signal(str)

    def popup(self, side: str, at: QPoint, quiet: bool, paused: bool) -> QMenu:
        menu = QMenu()
        state = {"quiet": quiet, "pause": paused}
        for name, text in LEFT_ITEMS if side == "left" else RIGHT_ITEMS:
            action = menu.addAction(text)
            if name in _CHECKABLE:
                action.setCheckable(True)
                action.setChecked(state[name])
            action.triggered.connect(lambda _=False, n=name: self.chosen.emit(n))
        menu.popup(QPoint(at.x(), at.y() - menu.sizeHint().height()))
        return menu
