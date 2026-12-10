from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from petorch.config import Settings
from petorch.ui.sprite import SpriteView


class PetWindow(QWidget):
    moved = Signal(QPoint)
    clicked = Signal()

    def __init__(self, sprite: SpriteView, settings: Settings):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.sprite = sprite
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sprite)
        self._badge = 0
        self._drag_from: QPoint | None = None
        self._prev_state: str | None = None
        self._dragged = False
        if settings.window_pos:
            self.move(*settings.window_pos)
        sprite.frame_changed.connect(self._sync_mask)

    def _sync_mask(self) -> None:
        if not self.sprite.mask().isEmpty():
            self.setMask(self.sprite.mask())

    def set_badge(self, count: int) -> None:
        self._badge = count
        self.update()

    def drag_to(self, pos: QPoint, last: QPoint) -> None:
        dx = pos.x() - last.x()
        if self._prev_state is None:
            self._prev_state = self.sprite._state
        if dx:
            self.sprite.set_state("running-right" if dx > 0 else "running-left")
        self.move(self.pos() + (pos - last))
        self._dragged = True

    def end_drag(self) -> None:
        if self._prev_state is not None:
            self.sprite.set_state(self._prev_state)
            self._prev_state = None
        self._drag_from = None

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._drag_from, self._dragged = e.globalPosition().toPoint(), False

    def mouseMoveEvent(self, e) -> None:
        if self._drag_from is not None:
            now = e.globalPosition().toPoint()
            self.drag_to(now, self._drag_from)
            self._drag_from = now

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        was_drag = self._dragged
        self.end_drag()
        if was_drag:
            self.moved.emit(self.pos())
        else:
            self.clicked.emit()

    def paintEvent(self, _event) -> None:
        if self._badge > 0:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = 9
            p.setBrush(QColor(220, 40, 40))
            p.setPen(Qt.NoPen)
            p.drawEllipse(self.width() - 2 * r, 0, 2 * r, 2 * r)
            p.setPen(Qt.white)
            p.drawText(self.width() - 2 * r, 0, 2 * r, 2 * r, Qt.AlignCenter, str(min(self._badge, 99)))
