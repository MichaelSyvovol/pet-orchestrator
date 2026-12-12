from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap, QRegion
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
        self._badge, self._pm, self._tag = 0, None, None
        self._resize()
        self._refresh()
        self._timer = QTimer(self, interval=1000 // FPS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _resize(self) -> None:
        cw, ch = (self._anim.base.cell_w, self._anim.base.cell_h) if self._anim else (CELL_W, CELL_H)
        self.setFixedSize(round(cw * self._scale), round(ch * self._scale))

    def set_animations(self, animations: AnimationSet | None) -> None:
        self._anim, self._sheets, self._look = animations, {}, None
        self._resize()
        self._refresh()

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self._resize()
        self._refresh()

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state, self._frame = state, 0
            self._refresh()

    def look_at(self, angle_deg: float | None) -> None:
        self._look = None if angle_deg is None else look_frame(angle_deg)
        self._refresh()

    @property
    def state(self) -> str:
        return self._state

    def set_badge(self, count: int) -> None:
        self._badge = count
        self._refresh()

    def set_tag(self, text: str | None) -> None:
        if text != self._tag:
            self._tag = text
            self._refresh()

    def _tag_rect(self) -> QRect:
        return QRect(0, 0, min(self.width(), self.fontMetrics().horizontalAdvance(self._tag) + 10), 16)

    def _badge_rect(self) -> QRect:
        return QRect(self.width() - 18, 0, 18, 18)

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
        if atlas.sheet not in self._sheets:
            self._sheets[atlas.sheet] = QPixmap(str(atlas.sheet))
        sheet = self._sheets[atlas.sheet]
        if sheet.isNull():
            return None
        x, y, w, h = frame_rect(atlas, row, index % row.frames)
        return sheet.copy(QRect(x, y, w, h)).scaled(self.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def _refresh(self) -> None:
        self._pm = self._pixmap()
        mask = QRegion()
        if self._pm is not None:
            mask = QRegion(self._pm.mask()) if not self._pm.mask().isNull() else QRegion(self._pm.rect())
        if self._badge > 0:
            mask = mask.united(QRegion(self._badge_rect(), QRegion.Ellipse))
        if self._tag:
            mask = mask.united(QRegion(self._tag_rect()))
        if mask.isEmpty():
            self.clearMask()
        else:
            self.setMask(mask)
        self.update()
        self.frame_changed.emit()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._pm is None:
            p.setBrush(QBrush(QColor(128, 128, 128)))
            p.drawEllipse(self.rect().adjusted(4, 4, -4, -4))
        else:
            p.drawPixmap(0, 0, self._pm)
        if self._badge > 0:
            r = self._badge_rect()
            p.setBrush(QColor(220, 40, 40))
            p.setPen(Qt.NoPen)
            p.drawEllipse(r)
            p.setPen(Qt.white)
            p.drawText(r, Qt.AlignCenter, str(min(self._badge, 99)))
        if self._tag:
            r = self._tag_rect()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(40, 40, 40, 220))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(Qt.white)
            p.drawText(r, Qt.AlignCenter, self._tag)
