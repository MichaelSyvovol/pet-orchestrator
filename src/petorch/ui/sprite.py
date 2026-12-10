from PySide6.QtCore import QRect, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from petorch.atlas import AnimationSet, AtlasError, frame_rect, look_frame

FPS = 8
CELL_W, CELL_H = 192, 208


class SpriteView(QWidget):
    frame_changed = Signal()

    def __init__(self, animations: AnimationSet | None, scale: float, parent=None):
        super().__init__(parent)
        self._anim, self._scale = animations, scale
        self._state, self._frame, self._look = "idle", 0, None
        self._sheets: dict = {}
        cw, ch = (animations.base.cell_w, animations.base.cell_h) if animations else (CELL_W, CELL_H)
        self.setFixedSize(round(cw * scale), round(ch * scale))
        self._timer = QTimer(self, interval=1000 // FPS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state, self._frame = state, 0
            self._refresh()

    def look_at(self, angle_deg: float | None) -> None:
        self._look = None if angle_deg is None else look_frame(angle_deg)
        self._refresh()

    def current(self) -> tuple[str, int]:
        if self._look:
            return self._look
        if self._anim is None:
            return self._state, self._frame
        _, row = self._anim.resolve(self._state)
        return row.state, self._frame % row.frames

    def _tick(self) -> None:
        self._frame += 1
        self._refresh()

    def _pixmap(self) -> QPixmap | None:
        """Current frame scaled to widget size, or None without a usable atlas."""
        if self._anim is None:
            return None
        try:
            state, index = self.current()
            atlas, row = self._anim.resolve(state)
        except AtlasError:
            return None
        sheet = self._sheets.setdefault(atlas.sheet, QPixmap(str(atlas.sheet)))
        if sheet.isNull():
            return None
        x, y, w, h = frame_rect(atlas, row, index % row.frames)
        return sheet.copy(QRect(x, y, w, h)).scaled(self.size())

    def _refresh(self) -> None:
        pm = self._pixmap()
        if pm is not None and not pm.mask().isNull():
            mask = pm.mask()
            self.setMask(mask)
        self.update()
        self.frame_changed.emit()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        pm = self._pixmap()
        if pm is None:
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QBrush(QColor(128, 128, 128)))
            p.drawEllipse(self.rect().adjusted(4, 4, -4, -4))
        else:
            p.drawPixmap(0, 0, pm)
