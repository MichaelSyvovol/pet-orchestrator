import random

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

COLORS = ("#e84545", "#f5c518", "#3fa7d6", "#59cd90", "#ee6c4d", "#9b5de5")
FRAME_MS = 30


def pieces(t: float, seed: int, w: int, h: int, count: int = 24) -> list[tuple[float, float, str]]:
    if t >= 1:
        return []
    rng = random.Random(seed)
    out = []
    for i in range(count):
        x0, speed, drift = rng.random() * w, 0.7 + rng.random() * 0.6, (rng.random() - 0.5) * w * 0.3
        out.append((x0 + drift * t, speed * t * h, COLORS[i % len(COLORS)]))
    return out


class Confetti(QWidget):
    def __init__(self, duration_ms: int = 2500):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._duration = duration_ms
        self._elapsed = 0
        self._seed = 0
        self._tick = QTimer(self)
        self._tick.setInterval(FRAME_MS)
        self._tick.timeout.connect(self._advance)
        self._end = QTimer(self)
        self._end.setSingleShot(True)
        self._end.timeout.connect(self._finish)

    def burst(self, area: QRect) -> None:
        w, h = area.width(), area.height()
        self.setGeometry(area.adjusted(-(w // 2), -(h // 2), w // 2, 0))
        self._seed += 1
        self._elapsed = 0
        self.show()
        self._tick.start()
        self._end.start(self._duration)

    def _advance(self) -> None:
        self._elapsed += FRAME_MS
        self.update()

    def _finish(self) -> None:
        self._tick.stop()
        self.hide()

    def paintEvent(self, event) -> None:
        t = min(self._elapsed / self._duration, 0.999)
        p = QPainter(self)
        for x, y, colour in pieces(t, self._seed, self.width(), self.height()):
            p.fillRect(int(x), int(y), 6, 4, QColor(colour))
