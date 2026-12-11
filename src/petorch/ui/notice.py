from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class Notice(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("Notice { background: #fffbe8; border: 1px solid #c8b878; border-radius: 6px; }"
                           "QLabel { color: #222222; padding: 2px; }")
        self._label = QLabel()
        self._label.setTextFormat(Qt.PlainText)
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(320)
        lay = QVBoxLayout(self)
        lay.addWidget(self._label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_lines(self, lines: list[str], anchor: QRect, ms: int = 15000) -> None:
        self._label.setText("\n".join(lines))
        self.adjustSize()
        self.move(anchor.left(), anchor.bottom() + 1)
        self.show()
        self._timer.start(ms)

    def text(self) -> str:
        return self._label.text()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.hide()
